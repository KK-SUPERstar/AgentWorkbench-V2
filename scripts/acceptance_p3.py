"""P3 acceptance: 20 consecutive real-model relay deliveries.

Requires G:\\AgentWorkbench\\.p0tmp\\providers.json with a real DeepSeek key.
This is a real end-to-end run; it is intentionally not a unit test.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / ".acceptance" / "p3_relay20"
OUT = ROOT / "artifacts" / "acceptance" / "p3_relay20.json"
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
    finished: list[dict] = []
    deliveries: list[dict] = []

    def on_event(event):
        if event.kind == "turn_finished":
            finished.append({"session_id": event.session_id, **event.data})
        if event.kind == "delivery":
            deliveries.append({"session_id": event.session_id, **event.data})

    service.event_bus.subscribe(on_event)
    model = service.save_model(ModelConfig(
        id="", display_name="DeepSeek P3", provider="deepseek",
        base_url=provider["base"], model_id=provider["model"],
        context_limit=128_000, max_output=512, timeout_s=180,
        params={"temperature": 0.2},
    ), api_key=provider["key"])
    a = service.create_session(name="P3-A", model_config_id=model.id)
    b = service.create_session(name="P3-B", model_config_id=model.id)
    started = time.perf_counter()
    collab = await service.start_collaboration(
        initiator_session_id=a.id, partner_session_id=b.id,
        mode="relay", direction="two_way",
        initial_task="Reply with exactly: RELAY-OK. Do not call tools.",
        max_deliveries=20,
    )
    deadline = time.monotonic() + 600
    while time.monotonic() < deadline:
        state = service.repo.collaborations.get(collab.id)
        rows = service.repo.db.query(
            "SELECT * FROM deliveries WHERE collaboration_id=? ORDER BY created_at", (collab.id,)
        )
        if state and state.status == "ended" and len(rows) >= 20:
            break
        await asyncio.sleep(1.0)
    elapsed = round(time.perf_counter() - started, 2)
    state = service.repo.collaborations.get(collab.id)
    rows = service.repo.db.query(
        "SELECT * FROM deliveries WHERE collaboration_id=? ORDER BY created_at", (collab.id,)
    )
    delivery_list = [
        {
            "sender": r["sender_session_id"], "recipient": r["recipient_session_id"],
            "status": r["status"], "source_turn_id": r["source_turn_id"],
            "body_len": len(r["body"] or ""),
        }
        for r in rows
    ]
    unique_keys = {(r["source_turn_id"], r["recipient_session_id"]) for r in rows}
    turn_rows = service.repo.db.query(
        "SELECT turn_id, session_id, status, error FROM turns WHERE collaboration_id=? ORDER BY started_at",
        (collab.id,),
    )
    usage = [f.get("usage") or {} for f in finished]
    result = {
        "ok": (
            state is not None and state.status == "ended"
            and len(rows) == 20
            and all(r["status"] == "completed" for r in rows)
            and len(unique_keys) == 20
            and len(turn_rows) >= 21
            and not any(t["status"] == "failed" for t in turn_rows)
        ),
        "mode": "relay", "direction": "two_way", "max_deliveries": 20,
        "collaboration_id": collab.id,
        "sessions": [a.id, b.id],
        "elapsed_s": elapsed,
        "collaboration_status": state.status if state else None,
        "ended_reason": state.ended_reason if state else None,
        "delivery_count": state.delivery_count if state else None,
        "deliveries": delivery_list,
        "unique_delivery_keys": len(unique_keys),
        "turns": len(turn_rows),
        "failed_turns": [t for t in turn_rows if t["status"] == "failed"],
        "turn_statuses": [t["status"] for t in turn_rows],
        "usage_sum": {
            key: sum(int(u.get(key) or 0) for u in usage)
            for key in ("input_tokens", "output_tokens", "requests", "tool_calls")
        },
        "event_turn_finished": len(finished),
        "event_delivery": len(deliveries),
        "manual_wakes": 0,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: result[k] for k in (
        "ok", "elapsed_s", "collaboration_status", "delivery_count", "turns",
        "unique_delivery_keys", "failed_turns", "usage_sum",
    )}, ensure_ascii=False, indent=2))
    await service.shutdown()
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
