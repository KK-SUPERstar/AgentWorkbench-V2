"""P1 acceptance: token, tool-call and wall-time budget triggers.

The token case uses one real DeepSeek turn. Tool-call and wall-time cases are
pre-turn checks and must pause without creating a turn or calling a model.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / ".acceptance" / "p1_budget_limits"
STATE = DATA / "state"
WORKSPACE = DATA / "workspace"
OUT = ROOT / "artifacts" / "acceptance" / "p1_budget_limits.json"
PROVIDERS = ROOT / ".p0tmp" / "providers.json"


async def _wait_status(service, task_id: str, status: str, timeout: float = 180.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        task = service.get_task(task_id)
        if task is not None and task.status == status:
            return task
        await asyncio.sleep(0.5)
    raise TimeoutError(f"{task_id} did not reach {status}")


def _seed_delivery(service, task_id: str, owner_id: str, worker_id: str, name: str, body: str):
    from agent_workbench.domain.entities import Collaboration
    collab = Collaboration(
        id=f"collab_{name}", mode="active", initiator_session_id=owner_id,
        partner_session_id=worker_id, direction="two_way", status="running",
        max_deliveries=5, initial_task=name, task_id=task_id,
    )
    service.repo.collaborations.create(collab)
    service.repo.collaborations.add_member(collab.id, owner_id, "initiator")
    service.repo.collaborations.add_member(collab.id, worker_id, "partner")
    delivery, reason = service.repo.deliveries.enqueue_checked(
        delivery_id=f"dlv_{name}", collaboration_id=collab.id,
        sender_session_id=owner_id, recipient_session_id=worker_id,
        source_turn_id=None, causation_id=None, body=body, task_id=task_id,
    )
    assert delivery is not None and reason == "ok"
    return collab, delivery


async def run() -> int:
    if DATA.exists():
        shutil.rmtree(DATA)
    WORKSPACE.mkdir(parents=True, exist_ok=True)
    os.environ["AGENT_WORKBENCH_DATA_DIR"] = str(STATE)

    from agent_workbench.application.service import AppService
    from agent_workbench.domain.entities import ModelConfig

    service = AppService.create()
    await service.start()
    provider = json.loads(PROVIDERS.read_text(encoding="utf-8"))["DeepSeek"]
    model = service.save_model(ModelConfig(
        id="", display_name="DeepSeek P1 limits", provider="deepseek",
        base_url=provider["base"], model_id=provider["model"],
        context_limit=128_000, max_output=256, timeout_s=180,
        params={"temperature": 0.0},
    ), api_key=provider["key"])
    owner = service.create_session(name="Limits-Owner", model_config_id=model.id)
    cases = [
        ("tokens", {"max_tokens": 1}, "Reply with exactly TOKEN-CASE and no tool calls.", True),
        ("tools", {"max_tool_calls": 0}, "Reply with exactly TOOL-CASE and no tool calls.", False),
        ("wall", {"max_wall_seconds": 0}, "Reply with exactly WALL-CASE and no tool calls.", False),
    ]
    results = []
    for name, budget, body, should_call_model in cases:
        worker = service.create_session(
            name=f"Limits-{name}", model_config_id=model.id,
            workspace_path=str(WORKSPACE), permissions={"terminal": False, "write": False},
        )
        task = service.create_task(
            title=f"P1 预算-{name}", status="running", owner_session_id=owner.id,
            session_ids=[owner.id, worker.id], budget=budget,
        )
        _, delivery = _seed_delivery(service, task.id, owner.id, worker.id, name, body)
        await service.runtime.bus.notify_pending(worker.id)
        paused = await _wait_status(service, task.id, "paused")
        turns = service.task_turns(task.id)
        current_delivery = service.repo.deliveries.get(delivery.id)
        report = service.task_budget(task.id)
        events = service.task_budget_events(task.id)
        results.append({
            "case": name,
            "task_id": task.id,
            "worker_session_id": worker.id,
            "budget": budget,
            "task_status": paused.status,
            "turn_count": len(turns),
            "delivery_status": current_delivery.status if current_delivery else None,
            "usage": report.usage if report else None,
            "exceeded": [item.kind for item in report.exceeded] if report else [],
            "budget_events": [
                {"kind": e.kind, "limit": e.limit_value, "observed": e.observed_value, "action": e.action}
                for e in events
            ],
            "recovery_required": bool(paused.progress.get("recovery_required")),
            "budget_block_reason": paused.progress.get("budget_block_reason"),
            "expected_model_turn": should_call_model,
        })
    ok = all(
        row["task_status"] == "paused"
        and row["recovery_required"]
        and row["delivery_status"] in ("queued", "completed")
        and row["exceeded"]
        and row["budget_events"]
        and (row["turn_count"] == 1 if row["expected_model_turn"] else row["turn_count"] == 0)
        for row in results
    )
    result = {"ok": bool(ok), "cases": results}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    await service.runtime.shutdown()
    return 0 if ok else 1


if __name__ == "__main__":
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    raise SystemExit(asyncio.run(run()))
