"""P1 acceptance: hard-kill after a non-idempotent external write.

The real model runs a PowerShell command that appends a marker and then keeps
running. The parent kills the process after the marker exists but before the
command returns. On restart the effect must be `uncertain` and a duplicate
attempt under the same idempotency key must be blocked, not replayed. A human
accept then turns the known external result into a reusable `accepted` record.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / ".acceptance" / "p1_idem_kill"
STATE = DATA / "state"
WORKSPACE = DATA / "workspace"
OUT = ROOT / "artifacts" / "acceptance" / "p1_idempotency_kill.json"
PROVIDERS = ROOT / ".p0tmp" / "providers.json"
MARKER = "EXTERNAL-WRITE-ONCE"
COMMAND = (
    f"Add-Content -LiteralPath 'nonidem.log' -Value '{MARKER}'; "
    "Start-Sleep -Seconds 180"
)


def _db_path() -> Path:
    return STATE / "data" / "workbench.db"


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(str(_db_path()), timeout=30.0)
    conn.row_factory = sqlite3.Row
    return conn


def _one(sql: str, params=()):
    conn = _connect()
    try:
        return conn.execute(sql, params).fetchone()
    finally:
        conn.close()


def _all(sql: str, params=()):
    conn = _connect()
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


async def child() -> int:
    os.environ["AGENT_WORKBENCH_DATA_DIR"] = str(STATE)
    WORKSPACE.mkdir(parents=True, exist_ok=True)
    from agent_workbench.application.service import AppService
    from agent_workbench.domain.entities import Collaboration, ModelConfig

    service = AppService.create()
    await service.start()
    provider = json.loads(PROVIDERS.read_text(encoding="utf-8"))["DeepSeek"]
    model = service.save_model(ModelConfig(
        id="", display_name="DeepSeek P1 Idem Kill", provider="deepseek",
        base_url=provider["base"], model_id=provider["model"],
        context_limit=128_000, max_output=256, timeout_s=240,
        params={"temperature": 0.0},
    ), api_key=provider["key"])
    initiator = service.create_session(
        name="P1-Idem-Init", model_config_id=model.id,
        workspace_path=str(WORKSPACE), permissions={"terminal": False, "write": False},
    )
    worker = service.create_session(
        name="P1-Idem-Worker", model_config_id=model.id,
        workspace_path=str(WORKSPACE), permissions={"terminal": True, "write": True},
    )
    task = service.create_task(
        title="P1 非幂等命令强杀任务",
        goal="证明外部写入已发生但本地未记录时不会自动重放",
        status="running", owner_session_id=initiator.id,
        session_ids=[initiator.id, worker.id],
        budget={"max_deliveries": 5},
    )
    collab = Collaboration(
        id="collab_p1_idem_kill", mode="relay",
        initiator_session_id=initiator.id, partner_session_id=worker.id,
        direction="two_way", status="running", max_deliveries=5,
        initial_task="P1 non-idempotent kill", task_id=task.id,
    )
    service.repo.collaborations.create(collab)
    service.repo.collaborations.add_member(collab.id, initiator.id, "initiator")
    service.repo.collaborations.add_member(collab.id, worker.id, "partner")
    delivery, reason = service.repo.deliveries.enqueue_checked(
        delivery_id="dlv_p1_idem_kill", collaboration_id=collab.id,
        sender_session_id=initiator.id, recipient_session_id=worker.id,
        source_turn_id=None, causation_id=None,
        body=(
            f'Call run_command exactly once with command "{COMMAND}" and timeout 240. '
            "Do not call any other tool."
        ),
        task_id=task.id,
    )
    assert delivery is not None and reason == "ok"
    (DATA / "child_meta.json").write_text(json.dumps({
        "task_id": task.id,
        "session_id": worker.id,
        "delivery_id": delivery.id,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    await service.runtime.bus.notify_pending(worker.id)
    await asyncio.Event().wait()
    return 0


def _wait_for_side_effect(timeout: float = 180.0) -> dict | None:
    marker = WORKSPACE / "nonidem.log"
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not _db_path().exists():
            time.sleep(0.3)
            continue
        try:
            tool = _one(
                "SELECT * FROM tool_calls WHERE tool_name='run_command' "
                "ORDER BY created_at DESC LIMIT 1"
            )
            effect = _one(
                "SELECT * FROM external_effects WHERE tool_name='run_command' "
                "ORDER BY created_at DESC LIMIT 1"
            )
            if (
                tool is not None and tool["status"] == "running"
                and effect is not None and effect["status"] == "started"
                and marker.exists()
                and MARKER in marker.read_text(encoding="utf-8", errors="replace")
            ):
                return {"tool": dict(tool), "effect": dict(effect)}
        except (sqlite3.OperationalError, OSError):
            pass
        time.sleep(0.3)
    return None


async def verify() -> int:
    os.environ["AGENT_WORKBENCH_DATA_DIR"] = str(STATE)
    from agent_workbench.application.service import AppService
    from agent_workbench.runtime.side_effects import SideEffectManager

    meta = json.loads((DATA / "child_meta.json").read_text(encoding="utf-8"))
    service = AppService.create()
    await service.start()
    await asyncio.sleep(1.0)

    turn = _one(
        "SELECT * FROM turns WHERE session_id=? ORDER BY created_at DESC LIMIT 1",
        (meta["session_id"],),
    )
    tool = _one(
        "SELECT * FROM tool_calls WHERE tool_name='run_command' ORDER BY created_at DESC LIMIT 1"
    )
    effect = _one(
        "SELECT * FROM external_effects WHERE tool_name='run_command' ORDER BY created_at DESC LIMIT 1"
    )
    delivery = _one("SELECT * FROM deliveries WHERE id=?", (meta["delivery_id"],))
    marker = WORKSPACE / "nonidem.log"
    marker_before = marker.read_text(encoding="utf-8", errors="replace") if marker.exists() else ""
    tool_count_before = _one("SELECT COUNT(*) AS n FROM tool_calls WHERE session_id=?", (meta["session_id"],))["n"]

    # A pending wake-up must not claim an uncertain delivery.
    await service.runtime.bus.notify_pending(meta["session_id"])
    await asyncio.sleep(2.0)
    delivery_after_notify = _one("SELECT * FROM deliveries WHERE id=?", (meta["delivery_id"],))
    tool_count_after_notify = _one("SELECT COUNT(*) AS n FROM tool_calls WHERE session_id=?", (meta["session_id"],))["n"]

    args = json.loads(tool["args_json"]) if tool and tool["args_json"] else {}
    manager = SideEffectManager(
        service.repo, service.runtime.event_bus,
        session_id=meta["session_id"], turn_id=turn["id"] if turn else "",
        task_id=meta["task_id"], delivery_id=meta["delivery_id"],
    )
    blocked = await manager.begin("run_command", args)
    tool_count_after_block = _one("SELECT COUNT(*) AS n FROM tool_calls WHERE session_id=?", (meta["session_id"],))["n"]

    resolved, reason = service.repo.recovery.resolve(
        meta["delivery_id"], "accept",
        note="P1 强杀验收：日志已出现 EXTERNAL-WRITE-ONCE，人工确认外部写入已完成，不重放",
    )
    effect_after = _one(
        "SELECT * FROM external_effects WHERE tool_name='run_command' ORDER BY created_at DESC LIMIT 1"
    )
    manager2 = SideEffectManager(
        service.repo, service.runtime.event_bus,
        session_id=meta["session_id"], turn_id=turn["id"] if turn else "",
        task_id=meta["task_id"], delivery_id=meta["delivery_id"],
    )
    reused = await manager2.begin("run_command", args)
    tool_count_final = _one("SELECT COUNT(*) AS n FROM tool_calls WHERE session_id=?", (meta["session_id"],))["n"]
    marker_final = marker.read_text(encoding="utf-8", errors="replace") if marker.exists() else ""

    ok = (
        turn is not None and turn["status"] == "interrupted"
        and tool is not None and tool["status"] == "uncertain"
        and effect is not None and effect["status"] == "uncertain"
        and effect["policy"] == "uncertain_only"
        and effect["attempt_count"] == 1
        and delivery is not None and delivery["status"] == "uncertain"
        and delivery_after_notify is not None and delivery_after_notify["status"] == "uncertain"
        and tool_count_before == tool_count_after_notify == tool_count_after_block == tool_count_final
        and blocked.action == "block"
        and blocked.reason and "不自动重放" in blocked.reason
        and resolved is not None and reason == "ok" and resolved.status == "completed"
        and effect_after is not None and effect_after["status"] == "accepted"
        and reused.action == "reuse"
        and marker_before.count(MARKER) == 1
        and marker_final.count(MARKER) == 1
    )
    result = {
        "ok": bool(ok),
        "hard_kill": True,
        "turn": dict(turn) if turn else None,
        "tool": dict(tool) if tool else None,
        "external_effect": dict(effect) if effect else None,
        "delivery_before": dict(delivery) if delivery else None,
        "delivery_after_notify": dict(delivery_after_notify) if delivery_after_notify else None,
        "tool_counts": {
            "before": tool_count_before,
            "after_notify": tool_count_after_notify,
            "after_block": tool_count_after_block,
            "final": tool_count_final,
        },
        "duplicate_decision": {"action": blocked.action, "reason": blocked.reason},
        "resolve_reason": reason,
        "resolved_delivery": {"id": resolved.id, "status": resolved.status} if resolved else None,
        "external_effect_after_accept": dict(effect_after) if effect_after else None,
        "accepted_reuse_decision": {"action": reused.action, "reason": reused.reason},
        "marker_before": marker_before,
        "marker_final": marker_final,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    await service.shutdown()
    return 0 if ok else 1


def parent() -> int:
    if DATA.exists():
        shutil.rmtree(DATA)
    WORKSPACE.mkdir(parents=True)
    STATE.mkdir(parents=True)
    proc = subprocess.Popen(
        [sys.executable, str(Path(__file__).resolve()), "--child"],
        cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    try:
        running = _wait_for_side_effect(180.0)
        if running is None:
            proc.kill()
            output = proc.stdout.read() if proc.stdout else ""
            print(json.dumps({
                "ok": False, "error": "external marker never appeared while tool was running",
                "child_output": output[-4000:],
            }, ensure_ascii=False, indent=2))
            return 1
        time.sleep(1.0)
        subprocess.run(
            ["taskkill", "/PID", str(proc.pid), "/F", "/T"],
            check=False, capture_output=True, text=True,
        )
        proc.wait(timeout=20)
        time.sleep(1.0)
    finally:
        if proc.poll() is None:
            proc.kill()
    return asyncio.run(verify())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--child", action="store_true")
    args = parser.parse_args()
    raise SystemExit(asyncio.run(child()) if args.child else parent())
