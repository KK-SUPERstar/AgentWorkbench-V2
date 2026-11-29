"""P4 acceptance: a queued delivery with no wake signal is recovered by the
180-second idle watchdog, then executed by the real model."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / ".acceptance" / "p4_idle"
OUT = ROOT / "artifacts" / "acceptance" / "p4_idle.json"
PROVIDERS = ROOT / ".p0tmp" / "providers.json"


async def main() -> int:
    if DATA.exists():
        shutil.rmtree(DATA)
    os.environ["AGENT_WORKBENCH_DATA_DIR"] = str(DATA)
    provider = json.loads(PROVIDERS.read_text(encoding="utf-8"))["DeepSeek"]
    from agent_workbench.application.service import AppService
    from agent_workbench.domain.entities import Collaboration, ModelConfig
    from agent_workbench.domain.enums import CollaborationDirection, CollaborationMode
    from agent_workbench.utils.ids import new_id

    service = AppService.create()
    await service.start()
    model = service.save_model(ModelConfig(
        id="", display_name="DeepSeek P4 Idle", provider="deepseek",
        base_url=provider["base"], model_id=provider["model"],
        context_limit=128_000, max_output=128, timeout_s=60,
        params={"temperature": 0.0},
    ), api_key=provider["key"])
    a = service.create_session(name="P4-Idle-A", model_config_id=model.id)
    b = service.create_session(name="P4-Idle-B", model_config_id=model.id)
    collab = Collaboration(
        id=new_id("collab"), mode=CollaborationMode.RELAY.value,
        initiator_session_id=a.id, partner_session_id=b.id,
        direction=CollaborationDirection.ONE_WAY.value,
        status="running", max_deliveries=4,
    )
    service.repo.collaborations.create(collab)
    service.repo.collaborations.add_member(collab.id, a.id, "initiator")
    service.repo.collaborations.add_member(collab.id, b.id, "partner")
    service.repo.collab_edges.add(collab.id, a.id, b.id)
    delivery, reason = service.repo.deliveries.enqueue_checked(
        delivery_id=new_id("dlv"), collaboration_id=collab.id,
        sender_session_id=a.id, recipient_session_id=b.id,
        source_turn_id=None, causation_id=None,
        body="Reply with exactly: IDLE-WAKE-OK. Do not call tools.",
    )
    if delivery is None:
        raise SystemExit(f"enqueue failed: {reason}")
    started = time.monotonic()
    deadline = started + 260
    while time.monotonic() < deadline:
        state = service.repo.deliveries.get(delivery.id)
        turns = service.repo.db.query(
            "SELECT status FROM turns WHERE session_id=?", (b.id,)
        )
        if state and state.status == "completed" and any(t["status"] == "completed" for t in turns):
            break
        await asyncio.sleep(1.0)
    state = service.repo.deliveries.get(delivery.id)
    turns = service.repo.db.query(
        "SELECT * FROM turns WHERE session_id=? ORDER BY started_at", (b.id,)
    )
    messages = service.repo.db.query(
        "SELECT content FROM messages WHERE session_id=? AND role='assistant' ORDER BY created_at", (b.id,)
    )
    result = {
        "ok": bool(state and state.status == "completed" and turns and turns[-1]["status"] == "completed"),
        "wake_delay_s": round(time.monotonic() - started, 2),
        "delivery_id": delivery.id,
        "delivery_status": state.status if state else None,
        "turns": [dict(r) for r in turns],
        "assistant_output": messages[-1]["content"] if messages else None,
        "note": "No wake was sent after enqueue; recovery must come from the 180s watchdog.",
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    await service.shutdown()
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
