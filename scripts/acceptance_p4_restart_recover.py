"""P4 restart phase 2: a new process recovers the queued delivery and runs it
with the real model."""

from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / ".acceptance" / "p4_restart"
HANDOFF = DATA / "handoff.json"
OUT = ROOT / "artifacts" / "acceptance" / "p4_restart.json"


async def main() -> int:
    os.environ["AGENT_WORKBENCH_DATA_DIR"] = str(DATA)
    handoff = json.loads(HANDOFF.read_text(encoding="utf-8"))
    db = sqlite3.connect(DATA / "data" / "workbench.db")
    db.row_factory = sqlite3.Row
    before = dict(db.execute(
        "SELECT status,attempt_count FROM deliveries WHERE id=?", (handoff["delivery_id"],)
    ).fetchone())
    before_turns = db.execute("SELECT COUNT(*) FROM turns").fetchone()[0]
    db.close()

    from agent_workbench.application.service import AppService
    service = AppService.create()
    started = time.monotonic()
    await service.start()
    deadline = time.monotonic() + 150
    while time.monotonic() < deadline:
        delivery = service.repo.deliveries.get(handoff["delivery_id"])
        turns = service.repo.db.query(
            "SELECT status FROM turns WHERE session_id=?", (handoff["session_b"],)
        )
        if delivery and delivery.status == "completed" and turns and turns[-1]["status"] == "completed":
            break
        await asyncio.sleep(0.5)
    delivery = service.repo.deliveries.get(handoff["delivery_id"])
    turns = service.repo.db.query(
        "SELECT * FROM turns WHERE session_id=? ORDER BY started_at", (handoff["session_b"],)
    )
    messages = service.repo.db.query(
        "SELECT content FROM messages WHERE session_id=? AND role='assistant' ORDER BY created_at",
        (handoff["session_b"],),
    )
    result = {
        "ok": (
            before["status"] == "queued"
            and before_turns == 0
            and delivery is not None and delivery.status == "completed"
            and len(turns) == 1 and turns[0]["status"] == "completed"
            and bool(messages) and "RESTART-OK" in messages[-1]["content"]
        ),
        "before_restart": before,
        "before_turns": before_turns,
        "after_restart": {"delivery_status": delivery.status if delivery else None,
                          "turns": [dict(r) for r in turns],
                          "assistant_output": messages[-1]["content"] if messages else None},
        "recovery_latency_s": round(time.monotonic() - started, 2),
        "process_note": "phase 1 exited before this process started",
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    await service.shutdown()
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
