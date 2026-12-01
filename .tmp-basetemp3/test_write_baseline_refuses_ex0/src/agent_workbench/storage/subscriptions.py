from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable

from agent_workbench.domain.entities import (
    SessionEvent,
    SessionInboxItem,
    SessionSubscription,
    utc_now,
)
from agent_workbench.storage.database import Database
from agent_workbench.utils.ids import new_id


def _dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _loads(value: str | None, default: Any) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default


def _subscription(row) -> SessionSubscription:
    keys = row.keys()
    enabled = bool(row["enabled"])
    status = row["status"] if "status" in keys else ("watching" if enabled else "paused")
    return SessionSubscription(
        id=row["id"],
        subscriber_session_id=row["subscriber_session_id"],
        collaboration_id=row["collaboration_id"],
        source_session_ids=_loads(row["source_session_ids_json"], []),
        event_kinds=_loads(row["event_kinds_json"], []),
        filter=_loads(row["filter_json"], {}),
        trigger_mode=row["trigger_mode"],
        enabled=enabled,
        status=status,
        status_reason=row["status_reason"] if "status_reason" in keys else None,
        backfill_mode=row["backfill_mode"] if "backfill_mode" in keys else "now",
        backfill_from_seq=row["backfill_from_seq"] if "backfill_from_seq" in keys else None,
        backfill_from_time=row["backfill_from_time"] if "backfill_from_time" in keys else None,
        backfill_limit=row["backfill_limit"] if "backfill_limit" in keys else 200,
        cursor_seq=int(row["cursor_seq"]),
        batch_window_ms=int(row["batch_window_ms"]),
        max_events_per_wake=int(row["max_events_per_wake"]),
        max_wakes_per_minute=int(row["max_wakes_per_minute"]),
        cooldown_s=int(row["cooldown_s"]),
        max_chain_depth=int(row["max_chain_depth"]),
        max_inbox_pending=int(row["max_inbox_pending"]),
        priority=int(row["priority"]),
        expires_at=row["expires_at"],
        last_wake_at=row["last_wake_at"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _inbox(row) -> SessionInboxItem:
    return SessionInboxItem(
        id=row["id"],
        subscription_id=row["subscription_id"],
        session_id=row["session_id"],
        event_seq=int(row["event_seq"]),
        event_id=row["event_id"],
        kind=row["kind"],
        payload=_loads(row["payload_json"], {}),
        status=row["status"],
        attempt_count=int(row["attempt_count"]),
        created_at=row["created_at"],
        claimed_at=row["claimed_at"],
        consumed_at=row["consumed_at"],
        error=row["error"],
    )


class SubscriptionRepository:
    def __init__(self, db: Database):
        self.db = db

    def list(self, *, enabled_only: bool = False, subscriber_session_id: str | None = None) -> list[SessionSubscription]:
        clauses: list[str] = []
        params: list[Any] = []
        if enabled_only:
            clauses.append("enabled=1")
        if subscriber_session_id:
            clauses.append("subscriber_session_id=?")
            params.append(subscriber_session_id)
        sql = "SELECT * FROM session_subscriptions"
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY priority DESC, created_at ASC"
        return [_subscription(row) for row in self.db.query(sql, params)]

    def get(self, subscription_id: str) -> SessionSubscription | None:
        row = self.db.query_one("SELECT * FROM session_subscriptions WHERE id=?", (subscription_id,))
        return _subscription(row) if row else None

    def create(self, subscription: SessionSubscription) -> SessionSubscription:
        now = utc_now()
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO session_subscriptions(
                    id, subscriber_session_id, collaboration_id, source_session_ids_json,
                    event_kinds_json, filter_json, trigger_mode, enabled, status,
                    status_reason, backfill_mode, backfill_from_seq, backfill_from_time,
                    backfill_limit, cursor_seq,
                    batch_window_ms, max_events_per_wake, max_wakes_per_minute, cooldown_s,
                    max_chain_depth, max_inbox_pending, priority, expires_at, last_wake_at,
                    created_at, updated_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    subscription.id, subscription.subscriber_session_id,
                    subscription.collaboration_id, _dumps(subscription.source_session_ids),
                    _dumps(subscription.event_kinds), _dumps(subscription.filter),
                    subscription.trigger_mode, int(subscription.enabled),
                    subscription.status, subscription.status_reason,
                    subscription.backfill_mode, subscription.backfill_from_seq,
                    subscription.backfill_from_time, subscription.backfill_limit,
                    max(0, subscription.cursor_seq), subscription.batch_window_ms,
                    subscription.max_events_per_wake, subscription.max_wakes_per_minute,
                    subscription.cooldown_s, subscription.max_chain_depth,
                    subscription.max_inbox_pending, subscription.priority,
                    subscription.expires_at, subscription.last_wake_at, now, now,
                ),
            )
        subscription.created_at = now
        subscription.updated_at = now
        return subscription

    def update(self, subscription: SessionSubscription) -> SessionSubscription:
        now = utc_now()
        with self.db.transaction() as conn:
            cur = conn.execute(
                """
                UPDATE session_subscriptions SET
                    collaboration_id=?, source_session_ids_json=?, event_kinds_json=?,
                    filter_json=?, trigger_mode=?, enabled=?, status=?, status_reason=?,
                    backfill_mode=?, backfill_from_seq=?, backfill_from_time=?,
                    backfill_limit=?, batch_window_ms=?,
                    max_events_per_wake=?, max_wakes_per_minute=?, cooldown_s=?,
                    max_chain_depth=?, max_inbox_pending=?, priority=?, expires_at=?,
                    last_wake_at=?, updated_at=?
                WHERE id=?
                """,
                (
                    subscription.collaboration_id, _dumps(subscription.source_session_ids),
                    _dumps(subscription.event_kinds), _dumps(subscription.filter),
                    subscription.trigger_mode, int(subscription.enabled),
                    subscription.status, subscription.status_reason,
                    subscription.backfill_mode, subscription.backfill_from_seq,
                    subscription.backfill_from_time, subscription.backfill_limit,
                    subscription.batch_window_ms, subscription.max_events_per_wake,
                    subscription.max_wakes_per_minute, subscription.cooldown_s,
                    subscription.max_chain_depth, subscription.max_inbox_pending,
                    subscription.priority, subscription.expires_at, subscription.last_wake_at,
                    now, subscription.id,
                ),
            )
            if cur.rowcount == 0:
                raise KeyError(f"subscription not found: {subscription.id}")
        subscription.updated_at = now
        return subscription

    def set_enabled(self, subscription_id: str, enabled: bool) -> None:
        status = "watching" if enabled else "paused"
        self.db.execute(
            "UPDATE session_subscriptions SET enabled=?, status=?, updated_at=? WHERE id=?",
            (int(enabled), status, utc_now(), subscription_id),
        )

    def set_status(self, subscription_id: str, status: str, reason: str | None = None) -> None:
        if status not in ("watching", "paused", "blocked"):
            raise ValueError(f"invalid subscription status: {status}")
        self.db.execute(
            "UPDATE session_subscriptions SET status=?, status_reason=?, enabled=?, updated_at=? "
            "WHERE id=?",
            (status, reason, int(status == "watching"), utc_now(), subscription_id),
        )

    def grant_wake(
        self, subscription_id: str, *, granted_by: str, reason: str | None = None,
        expires_at: str | None = None,
    ) -> str:
        grant_id = new_id("wakegrant")
        now = utc_now()
        with self.db.transaction() as conn:
            conn.execute(
                "UPDATE subscription_wake_grants SET revoked_at=? "
                "WHERE subscription_id=? AND revoked_at IS NULL",
                (now, subscription_id),
            )
            conn.execute(
                """
                INSERT INTO subscription_wake_grants(
                    id, subscription_id, granted_by, grant_kind, scope_json, reason,
                    granted_at, expires_at, revoked_at
                ) VALUES (?,?,?,?,?,?,?,?,NULL)
                """,
                (grant_id, subscription_id, granted_by, "user", "{}", reason, now, expires_at),
            )
        return grant_id

    def has_wake_grant(self, subscription_id: str) -> bool:
        row = self.db.query_one(
            "SELECT 1 FROM subscription_wake_grants WHERE subscription_id=? "
            "AND revoked_at IS NULL AND (expires_at IS NULL OR expires_at > ?)",
            (subscription_id, utc_now()),
        )
        return row is not None

    def revoke_wake(self, subscription_id: str) -> None:
        self.db.execute(
            "UPDATE subscription_wake_grants SET revoked_at=? "
            "WHERE subscription_id=? AND revoked_at IS NULL",
            (utc_now(), subscription_id),
        )

    def claim_wake_ledger(
        self, session_id: str, event_id: str, subscription_id: str | None
    ) -> bool:
        """Return True only for the first subscriber that wakes this event."""
        with self.db.transaction() as conn:
            cur = conn.execute(
                "INSERT OR IGNORE INTO session_wake_ledger("
                "session_id, wake_key, event_id, subscription_id, created_at"
                ") VALUES (?,?,?,?,?)",
                (session_id, event_id, event_id, subscription_id, utc_now()),
            )
            return cur.rowcount > 0

    def release_wake_ledger(self, session_id: str, event_id: str) -> None:
        self.db.execute(
            "DELETE FROM session_wake_ledger WHERE session_id=? AND wake_key=?",
            (session_id, event_id),
        )

    def record_wake(self, subscription_id: str) -> None:
        now = utc_now()
        self.db.execute(
            "UPDATE session_subscriptions SET last_wake_at=?, updated_at=? WHERE id=?",
            (now, now, subscription_id),
        )

    def count_recent_wake_batches(self, subscription_id: str, *, seconds: int = 60) -> int:
        """Count actual wake batches, not ledger event rows.

        A single batch may claim many inbox events; rate limiting must count the
        batch once. Each wake batch writes one ``subscription`` journal event
        with ``status='wake'`` and the subscription id in its payload.
        """
        cutoff = (datetime.now(timezone.utc) - timedelta(seconds=max(1, int(seconds)))).isoformat(
            timespec="milliseconds"
        )
        return int(self.db.scalar(
            "SELECT COUNT(*) FROM session_events "
            "WHERE kind='subscription' AND status='wake' AND created_at>? "
            "AND COALESCE(json_extract(CASE WHEN json_valid(payload_json) "
            "THEN payload_json ELSE '{}' END, '$.subscription_id'), '')=?",
            (cutoff, subscription_id),
        ) or 0)

    def cleanup_wake_ledger(self, *, older_than_hours: int = 24) -> int:
        cutoff = (
            datetime.now(timezone.utc) - timedelta(hours=max(1, int(older_than_hours)))
        ).isoformat(timespec="milliseconds")
        with self.db.transaction() as conn:
            cursor = conn.execute(
                "DELETE FROM session_wake_ledger WHERE created_at<?", (cutoff,)
            )
            return int(cursor.rowcount)

    def delete(self, subscription_id: str) -> None:
        self.db.execute("DELETE FROM session_subscriptions WHERE id=?", (subscription_id,))

    def disable_for_session(self, session_id: str) -> int:
        """Archive guard: pause only actively watching subscriptions.

        Manually paused and blocked subscriptions keep their own status so an
        unarchive cannot silently resume a subscription the user stopped.
        """
        with self.db.transaction() as conn:
            cursor = conn.execute(
                "UPDATE session_subscriptions SET enabled=0, status='paused', "
                "status_reason='session_archived', updated_at=? "
                "WHERE subscriber_session_id=? AND status='watching'",
                (utc_now(), session_id),
            )
            conn.execute(
                "UPDATE session_subscriptions SET enabled=0, updated_at=? "
                "WHERE subscriber_session_id=? AND status='blocked'",
                (utc_now(), session_id),
            )
            return int(cursor.rowcount)

    def restore_for_session(self, session_id: str) -> int:
        """Explicitly resume subscriptions that were paused by archiving."""
        with self.db.transaction() as conn:
            cursor = conn.execute(
                "UPDATE session_subscriptions SET enabled=1, status='watching', "
                "status_reason=NULL, updated_at=? "
                "WHERE subscriber_session_id=? AND status='paused' "
                "AND status_reason='session_archived'",
                (utc_now(), session_id),
            )
            return int(cursor.rowcount)

    def delete_for_session(self, session_id: str) -> int:
        """Remove subscriptions where the session is subscriber or source."""
        rows = self.db.query_all("SELECT * FROM session_subscriptions")
        removed = 0
        with self.db.transaction() as conn:
            for row in rows:
                sub = _subscription(row)
                if sub.subscriber_session_id == session_id or session_id in sub.source_session_ids:
                    conn.execute("DELETE FROM session_inbox WHERE subscription_id=?", (sub.id,))
                    conn.execute("DELETE FROM session_subscriptions WHERE id=?", (sub.id,))
                    removed += 1
        return removed

    def advance_cursor(self, subscription_id: str, seq: int) -> None:
        self.db.execute(
            "UPDATE session_subscriptions SET cursor_seq=MAX(cursor_seq, ?), updated_at=? WHERE id=?",
            (max(0, int(seq)), utc_now(), subscription_id),
        )

    def edge_allows(self, subscription: SessionSubscription, event: SessionEvent) -> bool:
        source_id = event.source_session_id or event.session_id
        if not subscription.collaboration_id or not source_id:
            return False
        if event.collaboration_id and event.collaboration_id != subscription.collaboration_id:
            return False
        if source_id == subscription.subscriber_session_id:
            return False
        if subscription.source_session_ids and source_id not in subscription.source_session_ids:
            return False
        member = self.db.query_one(
            "SELECT 1 FROM collaboration_members WHERE collaboration_id=? AND session_id=?",
            (subscription.collaboration_id, subscription.subscriber_session_id),
        )
        source_member = self.db.query_one(
            "SELECT 1 FROM collaboration_members WHERE collaboration_id=? AND session_id=?",
            (subscription.collaboration_id, source_id),
        )
        if member is None or source_member is None:
            return False
        edge = self.db.query_one(
            "SELECT 1 FROM collaboration_edges WHERE collaboration_id=? "
            "AND source_session_id=? AND target_session_id=?",
            (subscription.collaboration_id, source_id, subscription.subscriber_session_id),
        )
        return edge is not None

    def record_event(
        self,
        subscription: SessionSubscription,
        event: SessionEvent,
        *,
        matched: bool,
        status: str = "queued",
    ) -> SessionInboxItem | None:
        """Atomically insert (when matched) and advance the cursor."""
        now = utc_now()
        item: SessionInboxItem | None = None
        with self.db.transaction() as conn:
            conn.execute(
                "UPDATE session_subscriptions SET cursor_seq=MAX(cursor_seq, ?), updated_at=? WHERE id=?",
                (max(0, event.seq), now, subscription.id),
            )
            if matched:
                inbox_id = new_id("inbox")
                conn.execute(
                    """
                    INSERT OR IGNORE INTO session_inbox(
                        id, subscription_id, session_id, event_seq, event_id, kind,
                        payload_json, status, attempt_count, created_at
                    ) VALUES (?,?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        inbox_id, subscription.id, subscription.subscriber_session_id,
                        event.seq, event.event_id, event.kind, _dumps(event.payload),
                        status, 0, now,
                    ),
                )
                row = conn.execute(
                    "SELECT * FROM session_inbox WHERE subscription_id=? AND event_seq=?",
                    (subscription.id, event.seq),
                ).fetchone()
                item = _inbox(row) if row else None
        return item

    def pending_wake(self, *, limit: int = 200) -> list[SessionInboxItem]:
        rows = self.db.query(
            """
            SELECT i.* FROM session_inbox i
            JOIN session_subscriptions s ON s.id=i.subscription_id
            WHERE i.status='queued' AND s.enabled=1 AND s.trigger_mode='wake'
              AND (s.expires_at IS NULL OR s.expires_at > ?)
            ORDER BY s.priority DESC, i.created_at ASC
            LIMIT ?
            """,
            (utc_now(), max(1, int(limit))),
        )
        return [_inbox(row) for row in rows]

    def pending_count(self, subscription_id: str) -> int:
        return int(self.db.scalar(
            "SELECT COUNT(*) FROM session_inbox WHERE subscription_id=? AND status IN ('queued','claimed')",
            (subscription_id,),
        ) or 0)


class InboxRepository:
    def __init__(self, db: Database):
        self.db = db
        # Expression index for the collaboration-scoped claim query. It is an
        # index-only addition: no schema version change, safe on an existing v8
        # database, and CREATE INDEX IF NOT EXISTS keeps startup idempotent.
        try:
            self.db.execute(
                "CREATE INDEX IF NOT EXISTS idx_inbox_collab_event "
                "ON session_inbox(session_id, status, "
                "COALESCE(json_extract(CASE WHEN json_valid(payload_json) "
                "THEN payload_json ELSE '{}' END, '$.collaboration_id'), ''), event_seq)"
            )
        except sqlite3.DatabaseError:
            # Older SQLite builds without JSON1 still use the non-indexed path.
            pass

    def get(self, inbox_id: str) -> SessionInboxItem | None:
        row = self.db.query_one("SELECT * FROM session_inbox WHERE id=?", (inbox_id,))
        return _inbox(row) if row else None

    def list_for_session(
        self,
        session_id: str,
        *,
        statuses: Iterable[str] | None = None,
        limit: int = 100,
    ) -> list[SessionInboxItem]:
        clauses = ["session_id=?"]
        params: list[Any] = [session_id]
        status_values = [str(item) for item in (statuses or []) if str(item)]
        if status_values:
            clauses.append("status IN (" + ",".join("?" for _ in status_values) + ")")
            params.extend(status_values)
        params.append(max(1, int(limit)))
        rows = self.db.query(
            "SELECT * FROM session_inbox WHERE " + " AND ".join(clauses)
            + " ORDER BY event_seq ASC LIMIT ?",
            params,
        )
        return [_inbox(row) for row in rows]

    def claim_pending(
        self, session_id: str, *, collaboration_id: str | None = None, limit: int = 50
    ) -> list[SessionInboxItem]:
        """Claim a session's queued inbox events for one collaboration.

        This is the cross-subscription dedup point: two subscriptions may
        receive the same source event, but only one serialized Turn consumes
        the session's pending batch. Events from different collaborations are
        never mixed into the same Turn.
        """
        now = utc_now()
        with self.db.transaction() as conn:
            rows = conn.execute(
                "SELECT * FROM session_inbox WHERE session_id=? AND status='queued' "
                "AND COALESCE(json_extract(CASE WHEN json_valid(payload_json) "
                "THEN payload_json ELSE '{}' END, '$.collaboration_id'), '') = ? "
                "ORDER BY event_seq ASC LIMIT ?",
                (session_id, collaboration_id or "", max(1, int(limit))),
            ).fetchall()
            selected = [row["id"] for row in rows]
            if not selected:
                return []
            placeholders = ",".join("?" for _ in selected)
            conn.execute(
                f"UPDATE session_inbox SET status='claimed', attempt_count=attempt_count+1, "
                f"claimed_at=? WHERE session_id=? AND status='queued' AND id IN ({placeholders})",
                (now, session_id, *selected),
            )
            claimed_rows = conn.execute(
                f"SELECT * FROM session_inbox WHERE id IN ({placeholders}) "
                "ORDER BY event_seq ASC",
                tuple(selected),
            ).fetchall()
        return [_inbox(row) for row in claimed_rows]

    def claim(self, session_id: str, inbox_ids: Iterable[str]) -> list[SessionInboxItem]:
        ids = [str(item) for item in inbox_ids if str(item)]
        if not ids:
            return []
        now = utc_now()
        placeholders = ",".join("?" for _ in ids)
        with self.db.transaction() as conn:
            conn.execute(
                f"UPDATE session_inbox SET status='claimed', attempt_count=attempt_count+1, claimed_at=? "
                f"WHERE session_id=? AND status='queued' AND id IN ({placeholders})",
                (now, session_id, *ids),
            )
            rows = conn.execute(
                f"SELECT * FROM session_inbox WHERE session_id=? AND id IN ({placeholders}) "
                "AND status='claimed' ORDER BY event_seq ASC",
                (session_id, *ids),
            ).fetchall()
        return [_inbox(row) for row in rows]

    def mark_consumed(
        self, inbox_ids: Iterable[str], *, _conn: sqlite3.Connection | None = None
    ) -> None:
        ids = [str(item) for item in inbox_ids if str(item)]
        if not ids:
            return
        placeholders = ",".join("?" for _ in ids)
        sql = (
            f"UPDATE session_inbox SET status='consumed', consumed_at=? WHERE id IN ({placeholders})"
        )
        params = (utc_now(), *ids)
        if _conn is not None:
            _conn.execute(sql, params)
            return
        self.db.execute(sql, params)

    def mark_status(self, inbox_id: str, status: str, error: str | None = None) -> None:
        self.db.execute(
            "UPDATE session_inbox SET status=?, error=?, consumed_at=CASE WHEN ?='consumed' THEN ? ELSE consumed_at END "
            "WHERE id=?",
            (status, error, status, utc_now(), inbox_id),
        )

    def recover_startup(self) -> int:
        # A claimed item may have been interrupted before its Turn was created.
        # Do not silently re-run a model: expose it for explicit verification.
        row = self.db.query_one(
            "SELECT COUNT(*) AS c FROM session_inbox WHERE status='claimed'"
        )
        count = int(row["c"] or 0) if row else 0
        if count:
            self.db.execute(
                "UPDATE session_inbox SET status='uncertain', error=? WHERE status='claimed'",
                ("进程在订阅唤醒后中断，需人工核验是否已执行",),
            )
        return count

    def pending_count(self, session_id: str) -> int:
        return int(self.db.scalar(
            "SELECT COUNT(*) FROM session_inbox WHERE session_id=? AND status='queued'",
            (session_id,),
        ) or 0)
