"""P4 acceptance: a real model calls send_message twice in one turn; the
durable bus must accept exactly one delivery for the same source turn/target."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / ".acceptance" / "p4_duplicate"
OUT = ROOT / "artifacts" / "acceptance" / "p4_duplicate.json"
PROVIDERS = ROOT / ".p0tmp" / "providers.json"


async def main() -> int:
    if DATA.exists():
        shutil.rmtree(DATA)
    os.environ["AGENT_WORKBENCH_DATA_DIR"] = str(DATA)
    provider = json.loads(PROVIDERS.read_text(encoding="utf-8"))["DeepSeek"]
    from agent_workbench.application.service import AppService
    from agent_workbench.domain.entities import ModelConfig

    service = AppService.create()
    await service.start()
    model = service.save_model(ModelConfig(
        id="", display_name="DeepSeek P4 Duplicate", provider="deepseek",
        base_url=provider["base"], model_id=provider["model"],
        context_limit=128_000, max_output=256, timeout_s=90,
        params={"temperature": 0.0},
    ), api_key=provider["key"])
    a = service.create_session(name="P4-Duplicate-A", model_config_id=model.id)
    b = service.create_session(name="P4-Duplicate-B", model_config_id=model.id)
    collab = await service.start_collaboration(
        initiator_session_id=a.id, partner_session_id=b.id,
        mode="active", direction="two_way",
        initial_task=(
            f"Call the send_message tool exactly twice, back-to-back. Both calls must use "
            f"target_session_id='{b.id}' and content='DUPLICATE-TEST'. Do not use any other tool. "
            "After the second call, reply DUP-DONE."
        ),
        max_deliveries=5,
    )
    deadline = asyncio.get_running_loop().time() + 180
    while asyncio.get_running_loop().time() < deadline:
        turns = service.repo.db.query(
            "SELECT session_id,status FROM turns WHERE collaboration_id=?", (collab.id,)
        )
        a_done = any(t["session_id"] == a.id and t["status"] == "completed" for t in turns)
        b_done = any(t["session_id"] == b.id and t["status"] == "completed" for t in turns)
        deliveries = service.repo.db.query(
            "SELECT status FROM deliveries WHERE collaboration_id=?", (collab.id,)
        )
        if a_done and b_done and deliveries and all(d["status"] == "completed" for d in deliveries):
            break
        await asyncio.sleep(0.5)
    calls = [dict(r) for r in service.repo.db.query(
        "SELECT tool_name,status,result_text FROM tool_calls WHERE session_id=? AND tool_name='send_message' "
        "ORDER BY created_at", (a.id,)
    )]
    deliveries = [dict(r) for r in service.repo.db.query(
        "SELECT status,body FROM deliveries WHERE collaboration_id=?", (collab.id,)
    )]
    turns = [dict(r) for r in service.repo.db.query(
        "SELECT session_id,status FROM turns WHERE collaboration_id=?", (collab.id,)
    )]
    service.stop_collaboration(collab.id, "P4 duplicate acceptance complete")
    duplicate_text = "重复投递" in " ".join((c["result_text"] or "") for c in calls)
    result = {
        "ok": (
            len(calls) >= 2
            and sum(1 for c in calls if c["status"] == "success") == 1
            and duplicate_text
            and len(deliveries) == 1
            and deliveries[0]["status"] == "completed"
            and all(t["status"] == "completed" for t in turns)
        ),
        "tool_calls": calls,
        "delivery_count": len(deliveries),
        "deliveries": deliveries,
        "turns": turns,
        "duplicate_error_observed": duplicate_text,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    await service.shutdown()
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
