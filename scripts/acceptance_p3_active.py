"""P3 acceptance: active-mode real tool call (send_message)."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / ".acceptance" / "p3_active"
OUT = ROOT / "artifacts" / "acceptance" / "p3_active.json"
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
        id="", display_name="DeepSeek P3 Active", provider="deepseek",
        base_url=provider["base"], model_id=provider["model"],
        context_limit=128_000, max_output=512, timeout_s=180,
        params={"temperature": 0.2},
    ), api_key=provider["key"])
    a = service.create_session(name="P3-Active-A", model_config_id=model.id)
    b = service.create_session(name="P3-Active-B", model_config_id=model.id)
    collab = await service.start_collaboration(
        initiator_session_id=a.id, partner_session_id=b.id,
        mode="active", direction="two_way",
        initial_task=(
            f"Use the send_message tool exactly once with target_session_id='{b.id}' "
            "and content='ACTIVE-PING'. Do not call finish_collaboration. "
            "You may call list_peers first. Do not use any other tool."
        ),
        max_deliveries=5,
    )
    deadline = asyncio.get_running_loop().time() + 180
    target_delivery = None
    while asyncio.get_running_loop().time() < deadline:
        rows = service.repo.db.query(
            "SELECT * FROM deliveries WHERE collaboration_id=? ORDER BY created_at", (collab.id,)
        )
        target_delivery = next(
            (r for r in rows if r["sender_session_id"] == a.id and r["body"].strip() == "ACTIVE-PING"),
            None,
        )
        turns = service.repo.db.query(
            "SELECT session_id,status FROM turns WHERE collaboration_id=?", (collab.id,)
        )
        a_done = any(t["session_id"] == a.id and t["status"] == "completed" for t in turns)
        b_done = any(t["session_id"] == b.id and t["status"] in ("completed", "failed") for t in turns)
        if target_delivery is not None and target_delivery["status"] == "completed" and a_done and b_done:
            break
        await asyncio.sleep(0.5)
    tool_rows = service.repo.db.query(
        "SELECT tool_name,status,args_json,result_text FROM tool_calls WHERE session_id=? ORDER BY created_at",
        (a.id,),
    )
    send_calls = [dict(r) for r in tool_rows if r["tool_name"] == "send_message"]
    turns = service.repo.db.query(
        "SELECT session_id,status,error FROM turns WHERE collaboration_id=?", (collab.id,)
    )
    service.stop_collaboration(collab.id, "P3 active acceptance complete")
    result = {
        "ok": (
            target_delivery is not None
            and target_delivery["status"] == "completed"
            and any(r["status"] == "success" for r in send_calls)
            and all(t["status"] == "completed" for t in turns)
        ),
        "collaboration_id": collab.id,
        "mode": "active",
        "sessions": [a.id, b.id],
        "delivery": dict(target_delivery) if target_delivery else None,
        "send_message_tool_calls": send_calls,
        "turns": [dict(r) for r in turns],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "ok": result["ok"],
        "delivery_status": result["delivery"]["status"] if result["delivery"] else None,
        "send_calls": [(r["status"], (r["result_text"] or "")[:160]) for r in send_calls],
        "turns": result["turns"],
    }, ensure_ascii=False, indent=2))
    await service.shutdown()
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
