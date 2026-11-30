from __future__ import annotations

import json
from typing import Any, Iterable

from agent_workbench.domain.entities import SessionEvent, utc_now
from agent_workbench.storage.database import Database

# Only control-plane events enter the durable journal. High-frequency deltas
# and full message bodies stay in their existing stores.
EVENT_JOURNAL_KINDS = frozenset({
    "session_status",
    "turn_started",
    "turn_finished",
    "delivery",
    "collaboration",
    "tool_call",
    "tool_result",
    "task",
    "subscription",
    "subscription_blocked",
    "session_connection",
    "turn_verification",
    "session_workspace_changed",
    "session_permission_granted",
    "session_permission_revoked",
    "workspace_required",
})

_SENSITIVE_KEYS = frozenset({
    "api_key", "authorization", "cookie", "cookies", "password", "secret",
    "token", "access_token", "refresh_token", "text", "content", "body",
    "output", "prompt", "stdout", "stderr", "result_text", "message",
})


def _dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _loads(value: str | None, default: Any) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default


def _safe_payload(value: Any, *, depth: int = 0) -> Any:
    if depth > 4:
        return "[truncated]"
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return value[:500]
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        for key, item in value.items():
            key_text = str(key)
            if key_text.lower() in _SENSITIVE_KEYS:
                continue
            result[key_text[:80]] = _safe_payload(item, depth=depth + 1)
        return result
    if isinstance(value, (list, tuple)):
        return [_safe_payload(item, depth=depth + 1) for item in value[:50]]
    return str(value)[:500]


def _event(row) -> SessionEvent:
    payload = _loads(row["payload_json"], {})
    keys = row.keys()
    return SessionEvent(
        seq=int(row["seq"]),
        event_id=row["event_id"],
        kind=row["kind"],
        session_id=row["session_id"],
        source_session_id=(
            row["source_session_id"] if "source_session_id" in keys
            else payload.get("source_session_id") or payload.get("sender_session_id")
        ),
        collaboration_id=row["collaboration_id"],
        turn_id=row["turn_id"],
        task_id=row["task_id"],
        status=row["status"],
        trace_id=row["trace_id"] if "trace_id" in keys else payload.get("trace_id"),
        correlation_id=(
            row["correlation_id"] if "correlation_id" in keys
            else payload.get("correlation_id")
        ),
        causation_id=(
            row["causation_id"] if "causation_id" in keys
            else payload.get("causation_id")
        ),
        root_turn_id=(
            row["root_turn_id"] if "root_turn_id" in keys
            else payload.get("root_turn_id")
        ),
        chain_depth=int(
            row["chain_depth"] if "chain_depth" in keys
            else payload.get("chain_depth", 0) or 0
        ),
        payload=payload,
        created_at=row["created_at"],
    )


class SessionEventRepository:
    def __init__(self, db: Database):
        self.db = db

    @staticmethod
    def accepts(kind: str) -> bool:
        return kind in EVENT_JOURNAL_KINDS

    def append(
        self,
        *,
        event_id: str,
        kind: str,
        session_id: str | None,
        collaboration_id: str | None = None,
        turn_id: str | None = None,
        task_id: str | None = None,
        status: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> int | None:
        if kind not in EVENT_JOURNAL_KINDS:
            return None
        now = utc_now()
        safe = _safe_payload(payload or {})
        encoded = _dumps(safe)
        if len(encoded) > 4096:
            encoded = _dumps({"truncated": True, "preview": encoded[:3500]})
        source_session_id = safe.get("source_session_id") or safe.get("sender_session_id")
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO session_events(
                    event_id, kind, session_id, collaboration_id, turn_id, task_id,
                    status, source_session_id, trace_id, correlation_id, causation_id,
                    root_turn_id, chain_depth, payload_json, created_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    event_id, kind, session_id, collaboration_id, turn_id, task_id,
                    status, source_session_id, safe.get("trace_id"),
                    safe.get("correlation_id"), safe.get("causation_id"),
                    safe.get("root_turn_id"), int(safe.get("chain_depth", 0) or 0),
                    encoded, now,
                ),
            )
            row = conn.execute(
                "SELECT seq FROM session_events WHERE event_id=?", (event_id,)
            ).fetchone()
        return int(row["seq"]) if row else None

    def get(self, seq: int) -> SessionEvent | None:
        row = self.db.query_one("SELECT * FROM session_events WHERE seq=?", (seq,))
        return _event(row) if row else None

    def latest_seq(self) -> int:
        value = self.db.scalar("SELECT COALESCE(MAX(seq), 0) FROM session_events")
        return int(value or 0)

    def list_after(
        self,
        cursor: int,
        *,
        session_id: str | None = None,
        collaboration_id: str | None = None,
        kinds: Iterable[str] | None = None,
        limit: int = 200,
    ) -> list[SessionEvent]:
        clauses = ["seq > ?"]
        params: list[Any] = [max(0, int(cursor))]
        if session_id:
            clauses.append("session_id=?")
            params.append(session_id)
        if collaboration_id:
            clauses.append("collaboration_id=?")
            params.append(collaboration_id)
        kind_values = [str(kind) for kind in (kinds or []) if str(kind)]
        if kind_values:
            placeholders = ",".join("?" for _ in kind_values)
            clauses.append(f"kind IN ({placeholders})")
            params.extend(kind_values)
        params.append(max(1, min(1000, int(limit))))
        rows = self.db.query(
            "SELECT * FROM session_events WHERE " + " AND ".join(clauses)
            + " ORDER BY seq ASC LIMIT ?",
            params,
        )
        return [_event(row) for row in rows]

    def seq_for_time(self, timestamp: str) -> int:
        row = self.db.query_one(
            "SELECT COALESCE(MAX(seq), 0) AS seq FROM session_events WHERE created_at <= ?",
            (timestamp,),
        )
        return int(row["seq"]) if row else 0
