"""Builds the P3 20-relay acceptance JSON from the real run database."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / ".acceptance" / "p3_relay20" / "data" / "workbench.db"
OUT = ROOT / "artifacts" / "acceptance" / "p3_relay20.json"


def main() -> int:
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    collab = db.execute(
        "SELECT * FROM collaborations ORDER BY created_at DESC LIMIT 1"
    ).fetchone()
    if collab is None:
        raise SystemExit("no collaboration in acceptance DB")
    deliveries = db.execute(
        "SELECT * FROM deliveries WHERE collaboration_id=? ORDER BY created_at",
        (collab["id"],),
    ).fetchall()
    turns = db.execute(
        "SELECT * FROM turns WHERE collaboration_id=? ORDER BY started_at",
        (collab["id"],),
    ).fetchall()
    unique_keys = {(r["source_turn_id"], r["recipient_session_id"]) for r in deliveries}
    usage = []
    for turn in turns:
        try:
            value = json.loads(turn["usage_json"] or "{}")
            usage.append(value if isinstance(value, dict) else {})
        except Exception:
            usage.append({})
    start = min((t["started_at"] for t in turns if t["started_at"]), default=None)
    end = max((t["finished_at"] for t in turns if t["finished_at"]), default=None)
    elapsed_s = None
    if start and end:
        from datetime import datetime
        elapsed_s = round((datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds(), 2)
    result = {
        "ok": (
            collab["status"] == "ended"
            and len(deliveries) == 20
            and all(r["status"] == "completed" for r in deliveries)
            and len(unique_keys) == 20
            and len(turns) == 21
            and all(t["status"] == "completed" for t in turns)
        ),
        "mode": "relay",
        "direction": "two_way",
        "max_deliveries": 20,
        "collaboration_id": collab["id"],
        "sessions": list({t["session_id"] for t in turns}),
        "elapsed_s": elapsed_s,
        "collaboration_status": collab["status"],
        "ended_reason": collab["ended_reason"],
        "delivery_count": collab["delivery_count"],
        "deliveries": [
            {
                "sender": r["sender_session_id"],
                "recipient": r["recipient_session_id"],
                "status": r["status"],
                "source_turn_id": r["source_turn_id"],
                "body_len": len(r["body"] or ""),
            }
            for r in deliveries
        ],
        "unique_delivery_keys": len(unique_keys),
        "turns": len(turns),
        "turn_statuses": [t["status"] for t in turns],
        "failed_turns": [dict(t) for t in turns if t["status"] != "completed"],
        "usage_sum": {
            key: sum(int(u.get(key) or 0) for u in usage)
            for key in ("input_tokens", "output_tokens", "requests", "tool_calls")
        },
        "manual_wakes": 0,
        "source": "real DeepSeek end-to-end run; database retained at .acceptance/p3_relay20",
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: result[k] for k in (
        "ok", "elapsed_s", "collaboration_status", "delivery_count", "turns",
        "unique_delivery_keys", "failed_turns", "usage_sum",
    )}, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
