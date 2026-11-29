"""P0 acceptance: hard-kill a real running process, then verify recovery.

The child process starts a real DeepSeek turn whose tool is a 180-second
PowerShell loop. It also seeds one running delivery and one queued delivery in
separate collaborations. The parent kills the child with taskkill /F /T while
the tool is running, then starts a fresh AppService and verifies:

- the in-flight turn is `interrupted`, not silently failed or retried;
- the in-flight tool and external effect are `uncertain`;
- the running delivery becomes `uncertain` and is not auto-claimed;
- the queued delivery remains queued, not lost;
- a human recovery action is recorded and moves the delivery explicitly;
- Task/Turn/Delivery keep separate IDs and task lifecycle transitions work.

This is a real process kill and a real model/tool run. The seeded deliveries are
real SQLite rows; they are not fake model output.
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
DATA = ROOT / ".acceptance" / "p0_kill"
STATE = DATA / "state"
WORKSPACE = DATA / "workspace"
OUT = ROOT / "artifacts" / "acceptance" / "p0_kill.json"
PROVIDERS = ROOT / ".p0tmp" / "providers.json"


def _provider() -> dict:
    data = json.loads(PROVIDERS.read_text(encoding="utf-8"))
    return data["DeepSeek"]


def _db_path() -> Path:
    return STATE / "data" / "workbench.db"


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(str(_db_path()), timeout=30.0)
    conn.row_factory = sqlite3.Row
    return conn


async def child() -> int:
    os.environ["AGENT_WORKBENCH_DATA_DIR"] = str(STATE)
    WORKSPACE.mkdir(parents=True, exist_ok=True)
    from agent_workbench.application.service import AppService
    from agent_workbench.domain.entities import Collaboration, ModelConfig

    service = AppService.create()
    await service.start()
    provider = _provider()
    model = service.save_model(ModelConfig(
        id="", display_name="DeepSeek P0 Kill", provider="deepseek",
        base_url=provider["base"], model_id=provider["model"],
        context_limit=128_000, max_output=256, timeout_s=240,
        params={"temperature": 0.0},
    ), api_key=provider["key"])

    seed_initiator = service.create_session(
        name="P0-Kill-Seed", model_config_id=model.id, workspace_path=str(WORKSPACE),
        permissions={"terminal": False, "write": False},
    )
    running_session = service.create_session(
        name="P0-Kill-Running-Delivery", model_config_id=model.id,
        workspace_path=str(WORKSPACE), permissions={"terminal": True, "write": True},
    )
    queued_session = service.create_session(
        name="P0-Kill-Queued-Delivery", model_config_id=model.id,
        workspace_path=str(WORKSPACE), permissions={"terminal": False, "write": False},
    )

    command = (
        "$i=0; while ($i -lt 180) { Add-Content -LiteralPath 'kill_probe.log' "
        "-Value $i; Start-Sleep -Seconds 1; $i++ }"
    )
    task = service.create_task(
        title="P0 强杀恢复任务",
        goal="验证强杀后 uncertain 人工处置与 Task/Turn/Delivery 分离",
        status="running",
        owner_session_id=seed_initiator.id,
        session_ids=[seed_initiator.id, running_session.id, queued_session.id],
        budget={"max_deliveries": 10},
    )
    task_id = task.id

    # The real model turn is triggered by a delivery, so the external effect
    # is linked to this delivery and the human accept action can resolve it.
    running_collab = Collaboration(
        id="collab_p0_running", mode="relay",
        initiator_session_id=seed_initiator.id, partner_session_id=running_session.id,
        direction="two_way", status="running", max_deliveries=10,
        initial_task="P0 running delivery", task_id=task_id,
    )
    service.repo.collaborations.create(running_collab)
    service.repo.collaborations.add_member(running_collab.id, seed_initiator.id, "initiator")
    service.repo.collaborations.add_member(running_collab.id, running_session.id, "partner")
    running_delivery, reason = service.repo.deliveries.enqueue_checked(
        delivery_id="dlv_p0_running", collaboration_id=running_collab.id,
        sender_session_id=seed_initiator.id, recipient_session_id=running_session.id,
        source_turn_id=None, causation_id=None,
        body=(
            f"Call run_command exactly once with command \"{command}\" and timeout 240. "
            "Do not call any other tool."
        ),
        task_id=task_id,
    )
    assert running_delivery is not None and reason == "ok"

    queued_collab = Collaboration(
        id="collab_p0_queued", mode="relay",
        initiator_session_id=seed_initiator.id, partner_session_id=queued_session.id,
        direction="two_way", status="running", max_deliveries=10,
        initial_task="P0 queued delivery", task_id=task_id,
    )
    service.repo.collaborations.create(queued_collab)
    service.repo.collaborations.add_member(queued_collab.id, seed_initiator.id, "initiator")
    service.repo.collaborations.add_member(queued_collab.id, queued_session.id, "partner")
    queued, queued_reason = service.repo.deliveries.enqueue_checked(
        delivery_id="dlv_p0_queued", collaboration_id=queued_collab.id,
        sender_session_id=seed_initiator.id, recipient_session_id=queued_session.id,
        source_turn_id=None, causation_id=None, body="queued delivery probe",
        task_id=task_id,
    )
    assert queued is not None and queued_reason == "ok"
    service.repo.collaborations.update_status(queued_collab.id, "paused")

    (DATA / "child_meta.json").write_text(json.dumps({
        "task_id": task_id,
        "running_collaboration_id": running_collab.id,
        "running_delivery_session_id": running_session.id,
        "queued_delivery_session_id": queued_session.id,
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    # Wake the real model turn only after all three states exist.
    await service.runtime.bus.notify_pending(running_session.id)

    # Keep the process alive until the parent kills it. The model/tool keep
    # running in the background; this await only prevents a clean shutdown.
    await asyncio.Event().wait()
    return 0


def _query_one(sql: str, params=()):
    conn = _connect()
    try:
        return conn.execute(sql, params).fetchone()
    finally:
        conn.close()


def _query_all(sql: str, params=()):
    conn = _connect()
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


def _wait_for_running(timeout: float = 150.0) -> dict | None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not _db_path().exists():
            time.sleep(0.3)
            continue
        try:
            tool = _query_one(
                "SELECT * FROM tool_calls WHERE tool_name='run_command' "
                "ORDER BY created_at DESC LIMIT 1"
            )
            turn = _query_one(
                "SELECT * FROM turns WHERE status='running' ORDER BY created_at DESC LIMIT 1"
            )
            if tool is not None and tool["status"] == "running" and turn is not None:
                return {"tool": dict(tool), "turn": dict(turn)}
        except sqlite3.OperationalError:
            pass
        time.sleep(0.3)
    return None


async def verify() -> int:
    os.environ["AGENT_WORKBENCH_DATA_DIR"] = str(STATE)
    from agent_workbench.application.service import AppService

    meta = json.loads((DATA / "child_meta.json").read_text(encoding="utf-8"))
    service = AppService.create()
    await service.start()
    service.runtime.idle_scan_interval = 0.3
    await asyncio.sleep(1.0)

    session_id = meta["running_delivery_session_id"]
    tool = _query_one(
        "SELECT * FROM tool_calls WHERE tool_name='run_command' ORDER BY created_at DESC LIMIT 1"
    )
    turn = _query_one(
        "SELECT * FROM turns WHERE session_id=? ORDER BY created_at DESC LIMIT 1",
        (session_id,),
    )
    effect = _query_one(
        "SELECT * FROM external_effects WHERE tool_name='run_command' ORDER BY created_at DESC LIMIT 1"
    )
    running_delivery = _query_one(
        "SELECT * FROM deliveries WHERE id='dlv_p0_running'"
    )
    queued_delivery = _query_one(
        "SELECT * FROM deliveries WHERE id='dlv_p0_queued'"
    )
    task = _query_one("SELECT * FROM tasks WHERE id=?", (meta["task_id"],))
    task_sessions = _query_all(
        "SELECT session_id, role FROM task_sessions WHERE task_id=? ORDER BY created_at",
        (meta["task_id"],),
    )

    # Do not auto-claim an uncertain delivery.
    claimed_after_recovery = service.repo.deliveries.claim_next(meta["running_delivery_session_id"])
    actions_before = _query_all(
        "SELECT * FROM recovery_actions WHERE delivery_id='dlv_p0_running'"
    )
    resolved, resolve_reason = service.repo.recovery.resolve(
        "dlv_p0_running", "accept", note="P0 强杀验收：人工核验外部操作未确认，接受为已完成"
    )
    actions_after = _query_all(
        "SELECT * FROM recovery_actions WHERE delivery_id='dlv_p0_running'"
    )
    effect_after = _query_one(
        "SELECT * FROM external_effects WHERE tool_name='run_command' ORDER BY created_at DESC LIMIT 1"
    )

    # Task lifecycle on the same real task. Pause/resume is idempotent and must
    # not invent work; cancel finishes it.
    paused = service.pause_task(meta["task_id"])
    resumed = await service.resume_task(meta["task_id"])
    cancelled = service.cancel_task(meta["task_id"], "P0 验收结束")
    final_task = _query_one("SELECT * FROM tasks WHERE id=?", (meta["task_id"],))

    task_ids = {
        "turn_task_id": turn["task_id"] if turn else None,
        "tool_task_id": tool["task_id"] if tool else None,
        "delivery_task_id": running_delivery["task_id"] if running_delivery else None,
        "collab_task_id": meta["task_id"],
    }
    ok = (
        turn is not None and turn["status"] == "interrupted"
        and tool is not None and tool["status"] == "uncertain"
        and effect is not None and effect["status"] == "uncertain"
        and running_delivery is not None and running_delivery["status"] == "uncertain"
        and queued_delivery is not None and queued_delivery["status"] == "queued"
        and claimed_after_recovery is None
        and resolved is not None and resolve_reason == "ok"
        and resolved.status == "completed"
        and len(actions_before) == 0 and len(actions_after) == 1
        and actions_after[0]["action"] == "accept"
        and effect_after is not None and effect_after["status"] == "accepted"
        and paused.status == "paused" and resumed.status == "running"
        and cancelled.status == "cancelled" and final_task["finished_at"] is not None
        and len(task_ids) == 4
        and all(value == meta["task_id"] for value in task_ids.values())
    )
    result = {
        "ok": bool(ok),
        "hard_kill": True,
        "turn": dict(turn) if turn else None,
        "tool": dict(tool) if tool else None,
        "external_effect": dict(effect) if effect else None,
        "external_effect_after_resolve": dict(effect_after) if effect_after else None,
        "running_delivery_before_resolve": dict(running_delivery) if running_delivery else None,
        "queued_delivery": dict(queued_delivery) if queued_delivery else None,
        "uncertain_auto_claimed": dict(claimed_after_recovery) if claimed_after_recovery else None,
        "recovery_actions_before": [dict(r) for r in actions_before],
        "recovery_actions_after": [dict(r) for r in actions_after],
        "resolve_reason": resolve_reason,
        "resolved_delivery": {
            "id": resolved.id, "status": resolved.status,
        } if resolved else None,
        "task": dict(task) if task else None,
        "task_sessions": [dict(r) for r in task_sessions],
        "task_ids": task_ids,
        "task_lifecycle": {
            "paused": paused.status,
            "resumed": resumed.status,
            "cancelled": cancelled.status,
            "finished_at": final_task["finished_at"] if final_task else None,
        },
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
    child_proc = subprocess.Popen(
        [sys.executable, str(Path(__file__).resolve()), "--child"],
        cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    try:
        running = _wait_for_running(150.0)
        if running is None:
            child_proc.kill()
            output = child_proc.stdout.read() if child_proc.stdout else ""
            print(json.dumps({"ok": False, "error": "long run_command never reached running", "child_output": output[-4000:]}, ensure_ascii=False, indent=2))
            return 1
        time.sleep(2.0)
        subprocess.run(
            ["taskkill", "/PID", str(child_proc.pid), "/F", "/T"],
            check=False, capture_output=True, text=True,
        )
        child_proc.wait(timeout=20)
        time.sleep(1.0)
    finally:
        if child_proc.poll() is None:
            child_proc.kill()

    return asyncio.run(verify())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--child", action="store_true")
    args = parser.parse_args()
    raise SystemExit(asyncio.run(child()) if args.child else parent())
