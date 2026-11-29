from __future__ import annotations

import json
import sqlite3
from typing import Any, Iterable

from agent_workbench.domain.entities import (
    Collaboration,
    CollaborationEdge,
    Delivery,
    ExecutionEvent,
    Message,
    ModelConfig,
    Session,
    ToolCall,
    Turn,
    utc_now,
)
from agent_workbench.storage.database import Database
from agent_workbench.utils.ids import new_id


def _loads(value: str | None, default: Any) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default


def _dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _model(row: sqlite3.Row) -> ModelConfig:
    return ModelConfig(
        id=row["id"],
        display_name=row["display_name"],
        provider=row["provider"],
        base_url=row["base_url"],
        model_id=row["model_id"],
        credential_ref=row["credential_ref"],
        context_limit=int(row["context_limit"]),
        max_output=int(row["max_output"]),
        timeout_s=float(row["timeout_s"]),
        params=_loads(row["params_json"], {}),
        capabilities=_loads(row["capabilities_json"], {}),
        enabled=bool(row["enabled"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _session(row: sqlite3.Row) -> Session:
    return Session(
        id=row["id"],
        name=row["name"],
        model_config_id=row["model_config_id"],
        model_snapshot=_loads(row["model_snapshot_json"], {}),
        workspace_path=row["workspace_path"],
        system_prompt=row["system_prompt"],
        permissions=_loads(row["permissions_json"], {}),
        memory_enabled=bool(row["memory_enabled"]),
        status=row["status"],
        archived=bool(row["archived"]),
        adapter_type=row["adapter_type"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _turn(row: sqlite3.Row) -> Turn:
    return Turn(
        id=row["id"],
        session_id=row["session_id"],
        seq=int(row["seq"]),
        trigger=row["trigger"],
        status=row["status"],
        collaboration_id=row["collaboration_id"],
        source_delivery_id=row["source_delivery_id"],
        error=row["error"],
        usage=_loads(row["usage_json"], None),
        started_at=row["started_at"],
        finished_at=row["finished_at"],
        created_at=row["created_at"],
    )


def _message(row: sqlite3.Row) -> Message:
    return Message(
        id=row["id"],
        session_id=row["session_id"],
        turn_id=row["turn_id"],
        seq=int(row["seq"]),
        role=row["role"],
        kind=row["kind"],
        content=row["content"],
        metadata=_loads(row["metadata_json"], None),
        created_at=row["created_at"],
    )


def _tool_call(row: sqlite3.Row) -> ToolCall:
    return ToolCall(
        id=row["id"],
        session_id=row["session_id"],
        turn_id=row["turn_id"],
        call_id=row["call_id"],
        tool_name=row["tool_name"],
        args=_loads(row["args_json"], None),
        status=row["status"],
        stdout=row["stdout"],
        stderr=row["stderr"],
        exit_code=row["exit_code"],
        result_text=row["result_text"],
        error=row["error"],
        duration_ms=row["duration_ms"],
        attachment_path=row["attachment_path"],
        created_at=row["created_at"],
        finished_at=row["finished_at"],
    )


def _collaboration(row: sqlite3.Row) -> Collaboration:
    return Collaboration(
        id=row["id"],
        mode=row["mode"],
        initiator_session_id=row["initiator_session_id"],
        partner_session_id=row["partner_session_id"],
        direction=row["direction"],
        status=row["status"],
        max_deliveries=int(row["max_deliveries"]),
        delivery_count=int(row["delivery_count"]),
        initial_task=row["initial_task"],
        stop_condition=row["stop_condition"],
        ended_reason=row["ended_reason"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _delivery(row: sqlite3.Row) -> Delivery:
    return Delivery(
        id=row["id"],
        collaboration_id=row["collaboration_id"],
        sender_session_id=row["sender_session_id"],
        recipient_session_id=row["recipient_session_id"],
        source_turn_id=row["source_turn_id"],
        causation_id=row["causation_id"],
        body=row["body"],
        status=row["status"],
        attempt_count=int(row["attempt_count"]),
        created_at=row["created_at"],
        claimed_at=row["claimed_at"],
        completed_at=row["completed_at"],
        error=row["error"],
    )


class ModelConfigRepository:
    def __init__(self, db: Database):
        self.db = db

    def list(self, *, enabled_only: bool = False) -> list[ModelConfig]:
        sql = "SELECT * FROM model_configs"
        if enabled_only:
            sql += " WHERE enabled=1"
        sql += " ORDER BY updated_at DESC"
        return [_model(r) for r in self.db.query(sql)]

    def get(self, model_id: str) -> ModelConfig | None:
        row = self.db.query_one("SELECT * FROM model_configs WHERE id=?", (model_id,))
        return _model(row) if row else None

    def count(self) -> int:
        return int(self.db.scalar("SELECT COUNT(*) FROM model_configs") or 0)

    def create(self, config: ModelConfig) -> ModelConfig:
        now = utc_now()
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO model_configs(
                    id, display_name, provider, base_url, model_id, credential_ref,
                    context_limit, max_output, timeout_s, params_json, capabilities_json,
                    enabled, created_at, updated_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    config.id, config.display_name, config.provider, config.base_url,
                    config.model_id, config.credential_ref, config.context_limit,
                    config.max_output, config.timeout_s, _dumps(config.params),
                    _dumps(config.capabilities), int(config.enabled), now, now,
                ),
            )
        config.created_at = now
        config.updated_at = now
        return config

    def update(self, config: ModelConfig) -> ModelConfig:
        now = utc_now()
        with self.db.transaction() as conn:
            cur = conn.execute(
                """
                UPDATE model_configs SET
                    display_name=?, provider=?, base_url=?, model_id=?, credential_ref=?,
                    context_limit=?, max_output=?, timeout_s=?, params_json=?,
                    capabilities_json=?, enabled=?, updated_at=?
                WHERE id=?
                """,
                (
                    config.display_name, config.provider, config.base_url, config.model_id,
                    config.credential_ref, config.context_limit, config.max_output,
                    config.timeout_s, _dumps(config.params), _dumps(config.capabilities),
                    int(config.enabled), now, config.id,
                ),
            )
            if cur.rowcount == 0:
                raise KeyError(f"model config not found: {config.id}")
        config.updated_at = now
        return config

    def delete(self, model_id: str) -> None:
        if self.references(model_id):
            raise ValueError("模型仍被会话引用，不能删除")
        with self.db.transaction() as conn:
            conn.execute("DELETE FROM model_configs WHERE id=?", (model_id,))

    def references(self, model_id: str) -> int:
        return int(self.db.scalar("SELECT COUNT(*) FROM sessions WHERE model_config_id=?", (model_id,)) or 0)


class SecretRepository:
    def __init__(self, db: Database):
        self.db = db

    def put(self, secret_id: str, ciphertext: bytes) -> None:
        with self.db.transaction() as conn:
            conn.execute(
                "INSERT INTO secrets(id, ciphertext, created_at) VALUES (?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET ciphertext=excluded.ciphertext, created_at=excluded.created_at",
                (secret_id, sqlite3.Binary(ciphertext), utc_now()),
            )

    def get(self, secret_id: str) -> bytes | None:
        row = self.db.query_one("SELECT ciphertext FROM secrets WHERE id=?", (secret_id,))
        return bytes(row["ciphertext"]) if row else None

    def delete(self, secret_id: str) -> None:
        self.db.execute("DELETE FROM secrets WHERE id=?", (secret_id,))


class SessionRepository:
    def __init__(self, db: Database):
        self.db = db

    def list(self, *, include_archived: bool = False, search: str = "") -> list[Session]:
        sql = "SELECT * FROM sessions"
        clauses: list[str] = []
        params: list[Any] = []
        if not include_archived:
            clauses.append("archived=0")
        if search.strip():
            clauses.append("(name LIKE ? OR system_prompt LIKE ?)")
            term = f"%{search.strip()}%"
            params.extend([term, term])
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY updated_at DESC"
        return [_session(r) for r in self.db.query(sql, params)]

    def get(self, session_id: str) -> Session | None:
        row = self.db.query_one("SELECT * FROM sessions WHERE id=?", (session_id,))
        return _session(row) if row else None

    def create(self, session: Session) -> Session:
        now = utc_now()
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO sessions(
                    id, name, model_config_id, model_snapshot_json, workspace_path,
                    system_prompt, permissions_json, memory_enabled, status, archived,
                    adapter_type, created_at, updated_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    session.id, session.name, session.model_config_id,
                    _dumps(session.model_snapshot), session.workspace_path,
                    session.system_prompt, _dumps(session.permissions),
                    int(session.memory_enabled), session.status, int(session.archived),
                    session.adapter_type, now, now,
                ),
            )
        session.created_at = now
        session.updated_at = now
        return session

    def update(self, session: Session) -> Session:
        now = utc_now()
        with self.db.transaction() as conn:
            cur = conn.execute(
                """
                UPDATE sessions SET
                    name=?, model_config_id=?, model_snapshot_json=?, workspace_path=?,
                    system_prompt=?, permissions_json=?, memory_enabled=?, status=?,
                    archived=?, adapter_type=?, updated_at=?
                WHERE id=?
                """,
                (
                    session.name, session.model_config_id, _dumps(session.model_snapshot),
                    session.workspace_path, session.system_prompt, _dumps(session.permissions),
                    int(session.memory_enabled), session.status, int(session.archived),
                    session.adapter_type, now, session.id,
                ),
            )
            if cur.rowcount == 0:
                raise KeyError(f"session not found: {session.id}")
        session.updated_at = now
        return session

    def set_status(self, session_id: str, status: str) -> None:
        self.db.execute(
            "UPDATE sessions SET status=?, updated_at=? WHERE id=?",
            (status, utc_now(), session_id),
        )

    def set_archived(self, session_id: str, archived: bool) -> None:
        self.db.execute(
            "UPDATE sessions SET archived=?, updated_at=? WHERE id=?",
            (int(archived), utc_now(), session_id),
        )

    def delete(self, session_id: str) -> None:
        self.db.execute("DELETE FROM sessions WHERE id=?", (session_id,))


class TurnRepository:
    def __init__(self, db: Database):
        self.db = db

    def create(
        self,
        *,
        turn_id: str,
        session_id: str,
        trigger: str,
        collaboration_id: str | None = None,
        source_delivery_id: str | None = None,
        status: str = "queued",
    ) -> Turn:
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT COALESCE(MAX(seq), 0) + 1 AS next FROM turns WHERE session_id=?",
                (session_id,),
            ).fetchone()
            seq = int(row["next"])
            now = utc_now()
            conn.execute(
                """
                INSERT INTO turns(
                    id, session_id, seq, trigger, collaboration_id, source_delivery_id,
                    status, created_at
                ) VALUES (?,?,?,?,?,?,?,?)
                """,
                (turn_id, session_id, seq, trigger, collaboration_id, source_delivery_id, status, now),
            )
        return Turn(
            id=turn_id, session_id=session_id, seq=seq, trigger=trigger,
            collaboration_id=collaboration_id, source_delivery_id=source_delivery_id,
            status=status, created_at=now,
        )

    def get(self, turn_id: str) -> Turn | None:
        row = self.db.query_one("SELECT * FROM turns WHERE id=?", (turn_id,))
        return _turn(row) if row else None

    def list_by_session(self, session_id: str, limit: int = 100) -> list[Turn]:
        rows = self.db.query(
            "SELECT * FROM turns WHERE session_id=? ORDER BY seq DESC LIMIT ?",
            (session_id, limit),
        )
        return [_turn(r) for r in reversed(rows)]

    def set_running(self, turn_id: str) -> None:
        self.db.execute(
            "UPDATE turns SET status='running', started_at=?, error=NULL WHERE id=?",
            (utc_now(), turn_id),
        )

    def finish(self, turn_id: str, status: str, *, usage: dict[str, Any] | None = None, error: str | None = None) -> None:
        self.db.execute(
            "UPDATE turns SET status=?, usage_json=?, error=?, finished_at=? WHERE id=?",
            (status, _dumps(usage) if usage else None, error, utc_now(), turn_id),
        )

    def mark_interrupted(self) -> int:
        rows = self.db.query("SELECT id FROM turns WHERE status IN ('queued','running')")
        for row in rows:
            self.db.execute(
                "UPDATE turns SET status='failed', error=?, finished_at=? WHERE id=?",
                ("应用上次退出时该轮次未完成", utc_now(), row["id"]),
            )
        return len(rows)


class MessageRepository:
    def __init__(self, db: Database):
        self.db = db

    def add(
        self,
        *,
        message_id: str,
        session_id: str,
        turn_id: str | None,
        role: str,
        kind: str,
        content: str,
        metadata: dict[str, Any] | None = None,
    ) -> Message:
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT COALESCE(MAX(seq), 0) + 1 AS next FROM messages WHERE session_id=?",
                (session_id,),
            ).fetchone()
            seq = int(row["next"])
            now = utc_now()
            conn.execute(
                """
                INSERT INTO messages(id, session_id, turn_id, seq, role, kind, content, metadata_json, created_at)
                VALUES (?,?,?,?,?,?,?,?,?)
                """,
                (message_id, session_id, turn_id, seq, role, kind, content, _dumps(metadata) if metadata else None, now),
            )
        return Message(
            id=message_id, session_id=session_id, turn_id=turn_id, seq=seq,
            role=role, kind=kind, content=content, metadata=metadata, created_at=now,
        )

    def list(self, session_id: str, limit: int = 2000) -> list[Message]:
        rows = self.db.query(
            "SELECT * FROM messages WHERE session_id=? ORDER BY seq ASC LIMIT ?",
            (session_id, limit),
        )
        return [_message(r) for r in rows]

    def last_seq(self, session_id: str) -> int:
        return int(self.db.scalar("SELECT COALESCE(MAX(seq),0) FROM messages WHERE session_id=?", (session_id,)) or 0)

    def clear(self, session_id: str) -> None:
        self.db.execute("DELETE FROM messages WHERE session_id=?", (session_id,))


class ToolCallRepository:
    def __init__(self, db: Database):
        self.db = db

    def start(
        self,
        *,
        tool_call_id: str,
        session_id: str,
        turn_id: str | None,
        call_id: str,
        tool_name: str,
        args: dict[str, Any] | None,
    ) -> ToolCall:
        now = utc_now()
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO tool_calls(
                    id, session_id, turn_id, call_id, tool_name, args_json, status, created_at
                ) VALUES (?,?,?,?,?,?,?,?)
                ON CONFLICT(session_id, call_id) DO UPDATE SET
                    tool_name=excluded.tool_name, args_json=excluded.args_json
                """,
                (tool_call_id, session_id, turn_id, call_id, tool_name, _dumps(args) if args else None, "running", now),
            )
        row = self.db.query_one("SELECT * FROM tool_calls WHERE session_id=? AND call_id=?", (session_id, call_id))
        assert row is not None
        return _tool_call(row)

    def finish(
        self,
        *,
        session_id: str,
        call_id: str,
        status: str,
        stdout: str | None = None,
        stderr: str | None = None,
        exit_code: int | None = None,
        result_text: str | None = None,
        error: str | None = None,
        duration_ms: int | None = None,
        attachment_path: str | None = None,
    ) -> None:
        self.db.execute(
            """
            UPDATE tool_calls SET status=?, stdout=?, stderr=?, exit_code=?, result_text=?,
                error=?, duration_ms=?, attachment_path=?, finished_at=?
            WHERE session_id=? AND call_id=?
            """,
            (status, stdout, stderr, exit_code, result_text, error, duration_ms,
             attachment_path, utc_now(), session_id, call_id),
        )

    def list_by_turn(self, turn_id: str) -> list[ToolCall]:
        rows = self.db.query("SELECT * FROM tool_calls WHERE turn_id=? ORDER BY created_at ASC", (turn_id,))
        return [_tool_call(r) for r in rows]

    def list_by_session(self, session_id: str, limit: int = 500) -> list[ToolCall]:
        rows = self.db.query(
            "SELECT * FROM tool_calls WHERE session_id=? ORDER BY created_at DESC LIMIT ?",
            (session_id, limit),
        )
        return [_tool_call(r) for r in reversed(rows)]

    def mark_running_as_cancelled(self, session_id: str) -> None:
        self.db.execute(
            "UPDATE tool_calls SET status='cancelled', finished_at=? WHERE session_id=? AND status='running'",
            (utc_now(), session_id),
        )


class CollaborationRepository:
    def __init__(self, db: Database):
        self.db = db

    def create(self, collab: Collaboration) -> Collaboration:
        now = utc_now()
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO collaborations(
                    id, mode, initiator_session_id, partner_session_id, direction, status,
                    max_deliveries, delivery_count, initial_task, stop_condition, ended_reason,
                    created_at, updated_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    collab.id, collab.mode, collab.initiator_session_id, collab.partner_session_id,
                    collab.direction, collab.status, collab.max_deliveries, collab.delivery_count,
                    collab.initial_task, collab.stop_condition, collab.ended_reason, now, now,
                ),
            )
        collab.created_at = now
        collab.updated_at = now
        return collab

    def get(self, collaboration_id: str) -> Collaboration | None:
        row = self.db.query_one("SELECT * FROM collaborations WHERE id=?", (collaboration_id,))
        return _collaboration(row) if row else None

    def list(self, *, statuses: Iterable[str] | None = None, session_id: str | None = None) -> list[Collaboration]:
        sql = "SELECT * FROM collaborations"
        clauses: list[str] = []
        params: list[Any] = []
        if statuses:
            placeholders = ",".join("?" for _ in statuses)
            clauses.append(f"status IN ({placeholders})")
            params.extend(list(statuses))
        if session_id:
            clauses.append(
                "id IN (SELECT collaboration_id FROM collaboration_members WHERE session_id=?)"
            )
            params.append(session_id)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY created_at DESC"
        return [_collaboration(r) for r in self.db.query(sql, params)]

    def active_for_session(self, session_id: str) -> Collaboration | None:
        row = self.db.query_one(
            "SELECT c.* FROM collaborations c "
            "JOIN collaboration_members m ON m.collaboration_id=c.id "
            "WHERE c.status IN ('running','paused') AND m.session_id=? "
            "ORDER BY c.created_at DESC LIMIT 1",
            (session_id,),
        )
        return _collaboration(row) if row else None

    def add_member(self, collaboration_id: str, session_id: str, role: str = "member") -> None:
        with self.db.transaction() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO collaboration_members(collaboration_id, session_id, role, created_at) "
                "VALUES (?,?,?,?)",
                (collaboration_id, session_id, role, utc_now()),
            )

    def members(self, collaboration_id: str) -> list[str]:
        rows = self.db.query(
            "SELECT session_id FROM collaboration_members WHERE collaboration_id=? ORDER BY created_at ASC",
            (collaboration_id,),
        )
        return [r["session_id"] for r in rows]

    def update_status(self, collaboration_id: str, status: str, *, reason: str | None = None) -> None:
        self.db.execute(
            "UPDATE collaborations SET status=?, ended_reason=COALESCE(?, ended_reason), updated_at=? WHERE id=?",
            (status, reason, utc_now(), collaboration_id),
        )

    def increment_delivery(self, collaboration_id: str) -> int:
        with self.db.transaction() as conn:
            conn.execute(
                "UPDATE collaborations SET delivery_count=delivery_count+1, updated_at=? WHERE id=?",
                (utc_now(), collaboration_id),
            )
            row = conn.execute(
                "SELECT delivery_count FROM collaborations WHERE id=?", (collaboration_id,)
            ).fetchone()
            return int(row["delivery_count"]) if row else 0


class CollaborationEdgeRepository:
    def __init__(self, db: Database):
        self.db = db

    def add(self, collaboration_id: str, source_session_id: str, target_session_id: str, forward_mode: str = "full") -> None:
        if source_session_id == target_session_id:
            return
        with self.db.transaction() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO collaboration_edges("
                "id, collaboration_id, source_session_id, target_session_id, forward_mode, created_at"
                ") VALUES (?,?,?,?,?,?)",
                (new_id("edge"),
                 collaboration_id, source_session_id, target_session_id, forward_mode, utc_now()),
            )

    def list(self, collaboration_id: str) -> list[CollaborationEdge]:
        rows = self.db.query(
            "SELECT * FROM collaboration_edges WHERE collaboration_id=? ORDER BY created_at ASC",
            (collaboration_id,),
        )
        return [
            CollaborationEdge(
                id=r["id"], collaboration_id=r["collaboration_id"],
                source_session_id=r["source_session_id"], target_session_id=r["target_session_id"],
                forward_mode=r["forward_mode"], created_at=r["created_at"],
            )
            for r in rows
        ]

    def targets(self, collaboration_id: str, source_session_id: str) -> list[str]:
        rows = self.db.query(
            "SELECT target_session_id FROM collaboration_edges "
            "WHERE collaboration_id=? AND source_session_id=? ORDER BY created_at ASC",
            (collaboration_id, source_session_id),
        )
        return [r["target_session_id"] for r in rows]

    def clear(self, collaboration_id: str) -> None:
        self.db.execute("DELETE FROM collaboration_edges WHERE collaboration_id=?", (collaboration_id,))


class DeliveryRepository:
    def __init__(self, db: Database):
        self.db = db

    def enqueue(
        self,
        *,
        delivery_id: str,
        collaboration_id: str,
        sender_session_id: str,
        recipient_session_id: str,
        source_turn_id: str | None,
        causation_id: str | None,
        body: str,
    ) -> Delivery | None:
        """Insert a delivery. Returns None when the unique key already exists."""
        now = utc_now()
        try:
            with self.db.transaction() as conn:
                conn.execute(
                    """
                    INSERT INTO deliveries(
                        id, collaboration_id, sender_session_id, recipient_session_id,
                        source_turn_id, causation_id, body, status, attempt_count, created_at
                    ) VALUES (?,?,?,?,?,?,?,?,0,?)
                    """,
                    (delivery_id, collaboration_id, sender_session_id, recipient_session_id,
                     source_turn_id, causation_id, body, "queued", now),
                )
        except sqlite3.IntegrityError:
            return None
        row = self.db.query_one("SELECT * FROM deliveries WHERE id=?", (delivery_id,))
        return _delivery(row) if row else None

    def enqueue_checked(
        self,
        *,
        delivery_id: str,
        collaboration_id: str,
        sender_session_id: str,
        recipient_session_id: str,
        source_turn_id: str | None,
        causation_id: str | None,
        body: str,
    ) -> tuple[Delivery | None, str]:
        """Atomically enforce collaboration state/budget, then insert with dedupe.

        Returns (delivery, reason). delivery is None when the collaboration is not
        running, the budget is exhausted, or the unique key already exists.
        """
        now = utc_now()
        with self.db.transaction() as conn:
            collab = conn.execute(
                "SELECT status, delivery_count, max_deliveries FROM collaborations WHERE id=?",
                (collaboration_id,),
            ).fetchone()
            if collab is None:
                return None, "协作不存在"
            if collab["status"] != "running":
                return None, f"协作状态为 {collab['status']}，不能继续投递"
            duplicate = conn.execute(
                "SELECT id FROM deliveries WHERE collaboration_id=? AND source_turn_id IS ? "
                "AND recipient_session_id=?",
                (collaboration_id, source_turn_id, recipient_session_id),
            ).fetchone()
            if duplicate is not None:
                return None, "重复投递已忽略"
            if int(collab["delivery_count"]) >= int(collab["max_deliveries"]):
                conn.execute(
                    "UPDATE collaborations SET status='ended', ended_reason=?, updated_at=? WHERE id=?",
                    ("达到最大投递轮数", now, collaboration_id),
                )
                return None, "达到最大投递轮数"
            try:
                conn.execute(
                    """
                    INSERT INTO deliveries(
                        id, collaboration_id, sender_session_id, recipient_session_id,
                        source_turn_id, causation_id, body, status, attempt_count, created_at
                    ) VALUES (?,?,?,?,?,?,?,?,0,?)
                    """,
                    (delivery_id, collaboration_id, sender_session_id, recipient_session_id,
                     source_turn_id, causation_id, body, "queued", now),
                )
            except sqlite3.IntegrityError:
                return None, "重复投递已忽略"
            conn.execute(
                "UPDATE collaborations SET delivery_count=delivery_count+1, updated_at=? WHERE id=?",
                (now, collaboration_id),
            )
            row = conn.execute("SELECT * FROM deliveries WHERE id=?", (delivery_id,)).fetchone()
        return (_delivery(row) if row else None), "ok"

    def claim_next(self, recipient_session_id: str) -> Delivery | None:
        now = utc_now()
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT id FROM deliveries WHERE recipient_session_id=? AND status='queued' "
                "ORDER BY created_at ASC LIMIT 1",
                (recipient_session_id,),
            ).fetchone()
            if row is None:
                return None
            conn.execute(
                "UPDATE deliveries SET status='claimed', attempt_count=attempt_count+1, claimed_at=? WHERE id=?",
                (now, row["id"]),
            )
            claimed = conn.execute("SELECT * FROM deliveries WHERE id=?", (row["id"],)).fetchone()
        return _delivery(claimed) if claimed else None

    def mark_running(self, delivery_id: str) -> None:
        self.db.execute(
            "UPDATE deliveries SET status='running' WHERE id=? AND status IN ('queued','claimed')",
            (delivery_id,),
        )

    def mark_completed(self, delivery_id: str) -> None:
        self.db.execute(
            "UPDATE deliveries SET status='completed', completed_at=?, error=NULL WHERE id=?",
            (utc_now(), delivery_id),
        )

    def mark_failed(self, delivery_id: str, error: str) -> None:
        self.db.execute(
            "UPDATE deliveries SET status='failed', completed_at=?, error=? WHERE id=?",
            (utc_now(), error, delivery_id),
        )

    def mark_uncertain(self, delivery_id: str, error: str) -> None:
        self.db.execute(
            "UPDATE deliveries SET status='uncertain', completed_at=?, error=? WHERE id=?",
            (utc_now(), error, delivery_id),
        )

    def pending_count(self, recipient_session_id: str) -> int:
        return int(self.db.scalar(
            "SELECT COUNT(*) FROM deliveries WHERE recipient_session_id=? AND status IN ('queued','claimed','running')",
            (recipient_session_id,),
        ) or 0)

    def list_pending(self, recipient_session_id: str | None = None) -> list[Delivery]:
        if recipient_session_id:
            rows = self.db.query(
                "SELECT * FROM deliveries WHERE recipient_session_id=? AND status IN ('queued','claimed','running') "
                "ORDER BY created_at ASC",
                (recipient_session_id,),
            )
        else:
            rows = self.db.query(
                "SELECT * FROM deliveries WHERE status IN ('queued','claimed','running') ORDER BY created_at ASC"
            )
        return [_delivery(r) for r in rows]

    def recover_startup(self) -> int:
        """Claimed/running deliveries may have executed external actions; never auto-replay."""
        rows = self.db.query("SELECT id FROM deliveries WHERE status IN ('claimed','running')")
        for row in rows:
            self.db.execute(
                "UPDATE deliveries SET status='uncertain', error=?, completed_at=? WHERE id=?",
                ("应用重启时投递正在执行，外部操作结果未知，未自动重放", utc_now(), row["id"]),
            )
        return len(rows)

    def get(self, delivery_id: str) -> Delivery | None:
        row = self.db.query_one("SELECT * FROM deliveries WHERE id=?", (delivery_id,))
        return _delivery(row) if row else None

    def cancel_for_collaboration(self, collaboration_id: str, reason: str) -> int:
        rows = self.db.query(
            "SELECT id FROM deliveries WHERE collaboration_id=? AND status IN ('queued','claimed')",
            (collaboration_id,),
        )
        for row in rows:
            self.db.execute(
                "UPDATE deliveries SET status='failed', completed_at=?, error=? WHERE id=?",
                (utc_now(), reason, row["id"]),
            )
        return len(rows)


class SettingsRepository:
    def __init__(self, db: Database):
        self.db = db

    def get(self, key: str, default: str | None = None) -> str | None:
        row = self.db.query_one("SELECT value FROM settings WHERE key=?", (key,))
        return row["value"] if row else default

    def set(self, key: str, value: str) -> None:
        with self.db.transaction() as conn:
            conn.execute(
                "INSERT INTO settings(key, value) VALUES (?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, value),
            )

    def get_json(self, key: str, default: Any = None) -> Any:
        value = self.get(key)
        return _loads(value, default)

    def set_json(self, key: str, value: Any) -> None:
        self.set(key, _dumps(value))


class ExecutionEventRepository:
    def __init__(self, db: Database):
        self.db = db

    def add(self, event: ExecutionEvent) -> ExecutionEvent:
        now = event.created_at or utc_now()
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO execution_events(
                    id, session_id, turn_id, task_id, collaboration_id, kind,
                    tool_name, status, payload_json, created_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    event.id, event.session_id, event.turn_id, event.task_id,
                    event.collaboration_id, event.kind, event.tool_name,
                    event.status, _dumps(event.payload), now,
                ),
            )
        event.created_at = now
        return event

    def list(
        self,
        *,
        session_id: str | None = None,
        turn_id: str | None = None,
        kind: str | None = None,
        limit: int = 200,
    ) -> list[ExecutionEvent]:
        clauses: list[str] = []
        params: list[Any] = []
        if session_id:
            clauses.append("session_id=?")
            params.append(session_id)
        if turn_id:
            clauses.append("turn_id=?")
            params.append(turn_id)
        if kind:
            clauses.append("kind=?")
            params.append(kind)
        sql = "SELECT * FROM execution_events"
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY created_at DESC LIMIT ?"
        params.append(max(1, int(limit)))
        return [
            ExecutionEvent(
                id=r["id"], session_id=r["session_id"], turn_id=r["turn_id"],
                task_id=r["task_id"], collaboration_id=r["collaboration_id"],
                kind=r["kind"], tool_name=r["tool_name"], status=r["status"],
                payload=_loads(r["payload_json"], {}), created_at=r["created_at"],
            )
            for r in self.db.query(sql, params)
        ]


class Repository:
    """Facade used by application/runtime; sections mirror the schema."""

    def __init__(self, db: Database):
        self.db = db
        self.models = ModelConfigRepository(db)
        self.secrets = SecretRepository(db)
        self.sessions = SessionRepository(db)
        self.turns = TurnRepository(db)
        self.messages = MessageRepository(db)
        self.tool_calls = ToolCallRepository(db)
        self.collaborations = CollaborationRepository(db)
        self.collab_edges = CollaborationEdgeRepository(db)
        self.deliveries = DeliveryRepository(db)
        self.execution_events = ExecutionEventRepository(db)
        self.settings = SettingsRepository(db)
