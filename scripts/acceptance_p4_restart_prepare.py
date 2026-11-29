"""P4 restart phase 1: persist a real model/session/collaboration and leave a
queued delivery with no in-memory wake. Exits the process cleanly."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / ".acceptance" / "p4_restart"
HANDOFF = DATA / "handoff.json"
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
        id="", display_name="DeepSeek P4 Restart", provider="deepseek",
        base_url=provider["base"], model_id=provider["model"],
        context_limit=128_000, max_output=128, timeout_s=60,
        params={"temperature": 0.0},
    ), api_key=provider["key"])
    a = service.create_session(name="P4-Restart-A", model_config_id=model.id)
    b = service.create_session(name="P4-Restart-B", model_config_id=model.id)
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
        body="Reply with exactly: RESTART-OK. Do not call tools.",
    )
    if delivery is None:
        raise SystemExit(f"enqueue failed: {reason}")
    handoff = {
        "model_id": model.id, "session_a": a.id, "session_b": b.id,
        "collaboration_id": collab.id, "delivery_id": delivery.id,
        "delivery_status": delivery.status,
    }
    HANDOFF.write_text(json.dumps(handoff, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(handoff, ensure_ascii=False, indent=2))
    await service.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
