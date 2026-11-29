"""P4 acceptance: real network failure then same-session recovery.

The outage is injected by pointing the model at a closed local port. The
failure is a real connection error; recovery uses the real DeepSeek endpoint.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / ".acceptance" / "p4_network"
OUT = ROOT / "artifacts" / "acceptance" / "p4_network.json"
PROVIDERS = ROOT / ".p0tmp" / "providers.json"


def config(model_id: str, base_url: str):
    from agent_workbench.domain.entities import ModelConfig
    return ModelConfig(
        id=model_id, display_name="DeepSeek P4 Network", provider="deepseek",
        base_url=base_url, model_id="deepseek-v4-pro",
        context_limit=128_000, max_output=64, timeout_s=10,
        params={"temperature": 0.0},
    )


async def main() -> int:
    if DATA.exists():
        shutil.rmtree(DATA)
    os.environ["AGENT_WORKBENCH_DATA_DIR"] = str(DATA)
    provider = json.loads(PROVIDERS.read_text(encoding="utf-8"))["DeepSeek"]
    from agent_workbench.application.service import AppService

    service = AppService.create()
    await service.start()
    bad = config("", "http://127.0.0.1:9/v1")
    model = service.save_model(bad, api_key=provider["key"])
    session = service.create_session(name="P4-Network", model_config_id=model.id)

    service.send_message(session.id, "Reply with exactly: NET-OK. Do not call tools.")
    deadline = time.monotonic() + 90
    failed_turn = None
    while time.monotonic() < deadline:
        rows = service.repo.db.query(
            "SELECT * FROM turns WHERE session_id=? ORDER BY started_at", (session.id,)
        )
        if rows and rows[-1]["status"] in ("failed", "completed"):
            failed_turn = rows[-1]
            break
        await asyncio.sleep(0.5)
    if failed_turn is None or failed_turn["status"] != "failed":
        result = {"ok": False, "error": "outage turn did not fail", "turn": dict(failed_turn) if failed_turn else None}
        OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(result, ensure_ascii=False, indent=2))
        await service.shutdown()
        return 1
    outage_error = failed_turn["error"]
    outage_status = failed_turn["status"]

    real = config(model.id, provider["base"])
    service.save_model(real, api_key=provider["key"])
    service.send_message(session.id, "Reply with exactly: NET-BACK-OK. Do not call tools.")
    deadline = time.monotonic() + 120
    turns = []
    while time.monotonic() < deadline:
        turns = service.repo.db.query(
            "SELECT * FROM turns WHERE session_id=? ORDER BY started_at", (session.id,)
        )
        if len(turns) >= 2 and turns[-1]["status"] in ("failed", "completed"):
            break
        await asyncio.sleep(0.5)
    messages = service.repo.db.query(
        "SELECT content FROM messages WHERE session_id=? AND role='assistant' ORDER BY created_at",
        (session.id,),
    )
    output = messages[-1]["content"] if messages else None
    result = {
        "ok": (
            len(turns) >= 2
            and turns[0]["status"] == "failed"
            and turns[-1]["status"] == "completed"
            and output is not None and "NET-BACK-OK" in output
        ),
        "outage_turn": {"status": outage_status, "error": outage_error},
        "recovery_turn": dict(turns[-1]) if turns else None,
        "assistant_output": output,
        "injection": "model base_url pointed at closed 127.0.0.1:9; recovered to real DeepSeek endpoint without restarting the session",
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    await service.shutdown()
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
