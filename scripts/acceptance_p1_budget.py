"""P1 acceptance: Task budget enforcement and multi-agent Task aggregation.

This uses two real DeepSeek turns. The first turn exhausts the Task budget and
must pause the Task/collaborations; an unforced resume must fail. A human
override then resumes and the second Agent turn runs, leaving two turns and two
deliveries under one Task.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import sqlite3
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / ".acceptance" / "p1_budget"
STATE = DATA / "state"
WORKSPACE = DATA / "workspace"
OUT = ROOT / "artifacts" / "acceptance" / "p1_budget.json"
PROVIDERS = ROOT / ".p0tmp" / "providers.json"


def _provider() -> dict:
    return json.loads(PROVIDERS.read_text(encoding="utf-8"))["DeepSeek"]


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(str(STATE / "data" / "workbench.db"), timeout=30.0)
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


async def _wait_task_status(service, task_id: str, statuses: set[str], timeout: float = 180.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        task = service.get_task(task_id)
        if task is not None and task.status in statuses:
            return task
        await asyncio.sleep(0.5)
    raise TimeoutError(f"task {task_id} did not reach {statuses}")


async def _wait_turn_count(service, task_id: str, count: int, timeout: float = 180.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if len(service.task_turns(task_id)) >= count:
            return
        await asyncio.sleep(0.5)
    raise TimeoutError(f"task {task_id} did not reach {count} turns")


async def _wait_delivery_count(service, task_id: str, count: int, timeout: float = 180.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        deliveries = service.task_deliveries(task_id)
        if len(deliveries) >= count and all(
            d.status in ("completed", "failed", "cancelled") for d in deliveries
        ):
            return
        await asyncio.sleep(0.5)
    raise TimeoutError(f"task {task_id} deliveries did not settle")


async def run() -> int:
    if DATA.exists():
        shutil.rmtree(DATA)
    WORKSPACE.mkdir(parents=True, exist_ok=True)
    os.environ["AGENT_WORKBENCH_DATA_DIR"] = str(STATE)

    from agent_workbench.application.service import AppService
    from agent_workbench.domain.entities import Collaboration, ModelConfig

    service = AppService.create()
    await service.start()
    p = _provider()
    model = service.save_model(ModelConfig(
        id="", display_name="DeepSeek budget", provider="deepseek",
        base_url=p["base"], model_id=p["model"], context_limit=128_000,
        max_output=256, timeout_s=180, params={"temperature": 0.0},
    ), api_key=p["key"])

    owner = service.create_session(
        name="Budget-Owner", model_config_id=model.id, workspace_path=str(WORKSPACE),
        permissions={"terminal": False, "write": False},
    )
    agent1 = service.create_session(
        name="Budget-Agent-1", model_config_id=model.id, workspace_path=str(WORKSPACE),
        permissions={"terminal": False, "write": False},
    )
    agent2 = service.create_session(
        name="Budget-Agent-2", model_config_id=model.id, workspace_path=str(WORKSPACE),
        permissions={"terminal": False, "write": False},
    )

    task = service.create_task(
        title="P1 预算强制任务",
        goal="验证预算暂停、人工超预算恢复与多 Agent 聚合",
        owner_session_id=owner.id,
        session_ids=[owner.id, agent1.id, agent2.id],
        budget={
            "max_model_calls": 1,
            "max_tool_calls": 10,
            "max_tokens": 20_000,
            "max_wall_seconds": 900,
        },
        status="running",
    )
    task_id = task.id
    collabs = []
    for name, session in (("one", agent1), ("two", agent2)):
        collab = Collaboration(
            id=f"collab_budget_{name}",
            mode="active",
            initiator_session_id=owner.id,
            partner_session_id=session.id,
            direction="two_way",
            status="running",
            max_deliveries=10,
            initial_task=f"budget {name}",
            task_id=task_id,
        )
        service.repo.collaborations.create(collab)
        service.repo.collaborations.add_member(collab.id, owner.id, "initiator")
        service.repo.collaborations.add_member(collab.id, session.id, "partner")
        delivery, reason = service.repo.deliveries.enqueue_checked(
            delivery_id=f"dlv_budget_{name}",
            collaboration_id=collab.id,
            sender_session_id=owner.id,
            recipient_session_id=session.id,
            source_turn_id=None,
            causation_id=None,
            body=f"Reply with exactly BUDGET-{name.upper()} and no tool calls.",
            task_id=task_id,
        )
        assert delivery is not None and reason == "ok"
        collabs.append(collab)

    await service.runtime.bus.notify_pending(agent1.id)
    paused = await _wait_task_status(service, task_id, {"paused"})
    first_turns = service.task_turns(task_id)
    delivery_after_pause = service.repo.deliveries.get("dlv_budget_one")
    events_after_pause = service.task_budget_events(task_id)

    unforced_error = None
    try:
        await service.resume_task(task_id)
    except ValueError as exc:
        unforced_error = str(exc)

    resumed = await service.resume_task(task_id, force_budget=True)
    await service.runtime.bus.notify_pending(agent2.id)
    await _wait_turn_count(service, task_id, 2)
    await _wait_delivery_count(service, task_id, 2)
    # Let the second turn finish and persist usage.
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        turns = service.task_turns(task_id)
        if turns and all(t.status not in ("running", "queued") for t in turns):
            break
        await asyncio.sleep(0.5)
    turns = service.task_turns(task_id)
    deliveries = service.task_deliveries(task_id)
    report = service.task_budget(task_id)
    final_events = service.task_budget_events(task_id)
    collab_rows = _all(
        "SELECT id, status, task_id FROM collaborations WHERE task_id=? ORDER BY id", (task_id,)
    )
    task_row = _one("SELECT * FROM tasks WHERE id=?", (task_id,))

    result = {
        "ok": bool(
            paused.status == "paused"
            and unforced_error
            and resumed.progress.get("budget_override")
            and len(turns) == 2
            and len(deliveries) == 2
            and report is not None
        ),
        "task_id": task_id,
        "task_after_pause": {
            "status": paused.status,
            "progress": paused.progress,
        },
        "first_turn_status": first_turns[0].status if first_turns else None,
        "delivery_after_pause": delivery_after_pause.status if delivery_after_pause else None,
        "budget_events_after_pause": [
            {"kind": e.kind, "limit": e.limit_value, "observed": e.observed_value, "action": e.action}
            for e in events_after_pause
        ],
        "unforced_resume_error": unforced_error,
        "resumed_status": resumed.status,
        "resumed_override": bool(resumed.progress.get("budget_override")),
        "turns": [
            {"id": t.id, "status": t.status, "task_id": t.task_id, "usage": t.usage}
            for t in turns
        ],
        "deliveries": [
            {"id": d.id, "status": d.status, "task_id": d.task_id}
            for d in deliveries
        ],
        "task_usage": report.usage if report else None,
        "budget_report": report.to_dict() if report else None,
        "budget_events_final": [
            {"kind": e.kind, "limit": e.limit_value, "observed": e.observed_value, "action": e.action}
            for e in final_events
        ],
        "collaborations": [dict(r) for r in collab_rows],
        "task_row_status": task_row["status"] if task_row else None,
        "task_sessions": service.task_sessions(task_id),
    }
    result["ok"] = bool(
        result["ok"]
        and result["task_after_pause"]["status"] == "paused"
        and result["delivery_after_pause"] == "completed"
        and result["resumed_override"]
        and len(result["turns"]) == 2
        and len(result["deliveries"]) == 2
        and all(d["status"] == "completed" for d in result["deliveries"])
        and len(result["task_sessions"]) == 3
        and result["task_usage"]["model_calls"] >= 2
    )
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    await service.runtime.shutdown()
    return 0 if result["ok"] else 2


if __name__ == "__main__":
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    raise SystemExit(asyncio.run(run()))
