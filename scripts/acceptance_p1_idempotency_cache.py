"""P1 acceptance: real-model local-cache reuse for write_file under a Task.

The Task/delivery scope is deliberate: the idempotency key must be
`task:<task_id>` so a re-issued write in the same Task can be recognized.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / ".acceptance" / "p1_idem_cache"
STATE = DATA / "state"
WORKSPACE = DATA / "workspace"
OUT = ROOT / "artifacts" / "acceptance" / "p1_idempotency.json"
PROVIDERS = ROOT / ".p0tmp" / "providers.json"


async def run() -> int:
    if DATA.exists():
        shutil.rmtree(DATA)
    WORKSPACE.mkdir(parents=True, exist_ok=True)
    os.environ["AGENT_WORKBENCH_DATA_DIR"] = str(STATE)

    from agent_workbench.application.service import AppService
    from agent_workbench.domain.entities import Collaboration, ModelConfig

    service = AppService.create()
    await service.start()
    provider = json.loads(PROVIDERS.read_text(encoding="utf-8"))["DeepSeek"]
    model = service.save_model(ModelConfig(
        id="", display_name="DeepSeek P1 cache", provider="deepseek",
        base_url=provider["base"], model_id=provider["model"],
        context_limit=128_000, max_output=512, timeout_s=180,
        params={"temperature": 0.0},
    ), api_key=provider["key"])
    initiator = service.create_session(
        name="P1-Cache-Init", model_config_id=model.id,
        workspace_path=str(WORKSPACE), permissions={"terminal": False, "write": False},
    )
    worker = service.create_session(
        name="P1-Cache-Worker", model_config_id=model.id,
        workspace_path=str(WORKSPACE), permissions={"terminal": False, "write": True},
    )
    task = service.create_task(
        title="P1 文件幂等缓存任务",
        goal="证明同一 Task 内相同 write_file 不重复产生外部副作用",
        status="running", owner_session_id=initiator.id,
        session_ids=[initiator.id, worker.id], budget={"max_deliveries": 5},
    )
    collab = Collaboration(
        id="collab_p1_idem_cache", mode="active",
        initiator_session_id=initiator.id, partner_session_id=worker.id,
        direction="two_way", status="running", max_deliveries=5,
        initial_task="P1 write cache", task_id=task.id,
    )
    service.repo.collaborations.create(collab)
    service.repo.collaborations.add_member(collab.id, initiator.id, "initiator")
    service.repo.collaborations.add_member(collab.id, worker.id, "partner")
    delivery, reason = service.repo.deliveries.enqueue_checked(
        delivery_id="dlv_p1_idem_cache", collaboration_id=collab.id,
        sender_session_id=initiator.id, recipient_session_id=worker.id,
        source_turn_id=None, causation_id=None,
        body=(
            "Call write_file exactly twice with path 'idem_cache.txt' and content "
            "'IDEM-CACHE-TASK-1'. Do not call any other tool. After both calls reply DONE."
        ),
        task_id=task.id,
    )
    assert delivery is not None and reason == "ok"
    await service.runtime.bus.notify_pending(worker.id)

    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        current = service.repo.deliveries.get(delivery.id)
        if current is not None and current.status in ("completed", "failed", "cancelled"):
            break
        await asyncio.sleep(0.5)
    else:
        raise TimeoutError("delivery did not finish")

    tools = service.repo.db.query(
        "SELECT call_id, tool_name, status, result_text FROM tool_calls "
        "WHERE session_id=? ORDER BY created_at", (worker.id,),
    )
    effects = service.repo.db.query(
        "SELECT idempotency_key, tool_name, status, policy, idempotency_scope, result_json "
        "FROM external_effects WHERE task_id=? ORDER BY created_at", (task.id,),
    )
    file_path = WORKSPACE / "idem_cache.txt"
    file_text = file_path.read_text(encoding="utf-8") if file_path.exists() else None
    reused = any("reused" in (row["result_text"] or "") for row in tools)
    ok = (
        len(tools) == 2
        and all(row["status"] == "success" for row in tools)
        and len(effects) == 1
        and effects[0]["status"] == "succeeded"
        and effects[0]["policy"] == "local_cache"
        and effects[0]["idempotency_scope"] == f"task:{task.id}"
        and reused
        and file_text == "IDEM-CACHE-TASK-1"
    )
    result = {
        "ok": bool(ok),
        "task_id": task.id,
        "turn_ids": [t.id for t in service.task_turns(task.id)],
        "delivery": {
            "id": delivery.id, "status": service.repo.deliveries.get(delivery.id).status,
        },
        "tool_calls": [dict(row) for row in tools],
        "external_effects": [dict(row) for row in effects],
        "reused_result_seen": reused,
        "file_text": file_text,
        "scope_expected": f"task:{task.id}",
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    await service.runtime.shutdown()
    return 0 if ok else 1


if __name__ == "__main__":
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    raise SystemExit(asyncio.run(run()))
