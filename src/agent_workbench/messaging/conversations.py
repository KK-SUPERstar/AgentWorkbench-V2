"""统一消息内核（R3-MSG 一期）。

`ConversationStore` 是 ``conversation_messages`` 的**唯一写入入口**：用户发送、
Agent 接力回写、系统消息都经 ``append()`` 落库，``sequence`` 在事务内分配。

契约：``docs/messaging/MESSAGE-CONTRACT.md``。当前只服务 Group 会话；
Direct 会话保持既有 ``messages`` 表，不迁移历史。会话类型白名单为
``group | direct | task``，未知类型在写入前直接拒绝。
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from typing import Any

from agent_workbench.domain.entities import utc_now
from agent_workbench.storage.database import Database
from agent_workbench.utils.ids import new_id

GROUP = "group"
DIRECT = "direct"
TASK = "task"

# 会话类型白名单：建会话与写消息必须显式声明类型，避免再出现
# ``group:<gse_...>`` 这类未声明的 ref。``task:<session_id>`` 是 R3 接力
# 注入的临时 inbox 命名，任务会话统一用 ``task:<task_id>`` 前不得再扩展。
CONVERSATION_TYPES = frozenset({GROUP, DIRECT, TASK})


def validate_conversation_type(conversation_type: str) -> str:
    if conversation_type not in CONVERSATION_TYPES:
        raise ValueError(f"未知会话类型：{conversation_type!r}")
    return conversation_type


def conversation_id_for(conversation_type: str, ref_id: str) -> str:
    if not ref_id:
        raise ValueError("会话 ref_id 不能为空")
    return f"{validate_conversation_type(conversation_type)}:{ref_id}"


def split_conversation_id(conversation_id: str) -> tuple[str, str]:
    kind, _, ref = conversation_id.partition(":")
    return kind, ref


@dataclass
class ConversationMessage:
    id: str
    conversation_id: str
    conversation_type: str
    sequence: int
    sender_id: str
    sender_type: str
    content: str
    source_session_id: str | None
    source_turn_id: str | None
    delivery_id: str | None
    target_session_id: str | None
    causation_id: str | None
    client_message_id: str | None
    status: str
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "message_id": self.id,
            "conversation_id": self.conversation_id,
            "conversation_type": self.conversation_type,
            "sequence": self.sequence,
            "sender_id": self.sender_id,
            "sender_type": self.sender_type,
            "content": self.content,
            "source_session_id": self.source_session_id,
            "source_turn_id": self.source_turn_id,
            "delivery_id": self.delivery_id,
            "target_session_id": self.target_session_id,
            "causation_id": self.causation_id,
            "client_message_id": self.client_message_id,
            "status": self.status,
            "metadata": self.metadata,
            "created_at": self.created_at,
        }


class ConversationStore:
    def __init__(self, db: Database):
        self.db = db

    # ---- 会话主体 --------------------------------------------------------
    def ensure_conversation(
        self, conversation_type: str, ref_id: str, *, title: str = ""
    ) -> str:
        conv_id = conversation_id_for(conversation_type, ref_id)
        now = utc_now()
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO conversations(id, type, ref_id, title, created_at, updated_at)
                VALUES (?,?,?,?,?,?)
                """,
                (conv_id, conversation_type, ref_id, title, now, now),
            )
            if title:
                conn.execute(
                    "UPDATE conversations SET title=?, updated_at=? WHERE id=? AND title=''",
                    (title, now, conv_id),
                )
        return conv_id

    def resolve(self, raw: str) -> str | None:
        """URL 里的 id → 内部 conversation_id（``group:grp_x`` / ``direct:sess_x``）。

        接受 ``grp_`` / ``sess_`` / ``conv_`` 前缀，或已带类型前缀的完整 id。
        未知形态返回 None，由上层转 404。
        """
        if not raw:
            return None
        kind, sep, ref = raw.partition(":")
        if sep:
            # 只接受白名单类型；未知前缀不落库、不猜测。
            if kind not in CONVERSATION_TYPES or not ref:
                return None
            return raw
        if raw.startswith("grp_"):
            return self.ensure_conversation(GROUP, raw)
        if raw.startswith("sess_"):
            return self.ensure_conversation(DIRECT, raw)
        row = self.db.query_one("SELECT id FROM conversations WHERE id=?", (raw,))
        return str(row["id"]) if row is not None else None

    def get_conversation(self, conversation_id: str) -> dict[str, Any] | None:
        row = self.db.query_one("SELECT * FROM conversations WHERE id=?", (conversation_id,))
        return dict(row) if row is not None else None

    def exists(self, conversation_id: str) -> bool:
        return self.get_conversation(conversation_id) is not None

    # ---- 写入 ------------------------------------------------------------
    def append(
        self,
        conversation_id: str,
        *,
        sender_id: str,
        sender_type: str,
        content: str,
        source_session_id: str | None = None,
        source_turn_id: str | None = None,
        delivery_id: str | None = None,
        target_session_id: str | None = None,
        causation_id: str | None = None,
        client_message_id: str | None = None,
        status: str = "created",
        metadata: dict[str, Any] | None = None,
        created_at: str | None = None,
    ) -> tuple[ConversationMessage, bool]:
        """落库一条消息，返回 ``(message, created)``。

        ``client_message_id`` 命中既有记录时返回既有消息且 ``created=False``，
        不新建、不抛异常（HTTP 层据此返回 200 而不是 201）。
        """
        conversation_type, ref_id = split_conversation_id(conversation_id)
        if not ref_id:
            raise ValueError("conversation_id 缺少 ref_id")
        validate_conversation_type(conversation_type)
        now = created_at or utc_now()
        payload = json.dumps(metadata, ensure_ascii=False) if metadata else None
        for _attempt in range(2):
            try:
                with self.db.transaction() as conn:
                    if client_message_id:
                        existing = conn.execute(
                            "SELECT * FROM conversation_messages "
                            "WHERE conversation_id=? AND client_message_id=?",
                            (conversation_id, client_message_id),
                        ).fetchone()
                        if existing is not None:
                            return self._row(existing, conversation_type), False
                    row = conn.execute(
                        "SELECT COALESCE(MAX(sequence), 0) + 1 AS next "
                        "FROM conversation_messages WHERE conversation_id=?",
                        (conversation_id,),
                    ).fetchone()
                    sequence = int(row["next"])
                    message_id = new_id("msg")
                    conn.execute(
                        """
                        INSERT INTO conversation_messages(
                            id, conversation_id, sequence, sender_id, sender_type, content,
                            source_session_id, source_turn_id, delivery_id, target_session_id,
                            causation_id, client_message_id, status, metadata_json, created_at
                        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                        """,
                        (
                            message_id, conversation_id, sequence, sender_id, sender_type, content,
                            source_session_id, source_turn_id, delivery_id, target_session_id,
                            causation_id, client_message_id, status, payload, now,
                        ),
                    )
                return (
                    ConversationMessage(
                        id=message_id,
                        conversation_id=conversation_id,
                        conversation_type=conversation_type,
                        sequence=sequence,
                        sender_id=sender_id,
                        sender_type=sender_type,
                        content=content,
                        source_session_id=source_session_id,
                        source_turn_id=source_turn_id,
                        delivery_id=delivery_id,
                        target_session_id=target_session_id,
                        causation_id=causation_id,
                        client_message_id=client_message_id,
                        status=status,
                        metadata=metadata or {},
                        created_at=now,
                    ),
                    True,
                )
            except sqlite3.IntegrityError:
                # sequence 竞争：重试一次重新取号。
                if _attempt == 1:
                    raise
        raise RuntimeError("unreachable")

    def attach_delivery(
        self, message_id: str, delivery_id: str, *, target_session_id: str | None = None
    ) -> bool:
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT delivery_id FROM conversation_messages WHERE id=?", (message_id,)
            ).fetchone()
            if row is None:
                return False
            conn.execute(
                "UPDATE conversation_messages SET delivery_id=?, "
                "target_session_id=COALESCE(?, target_session_id) WHERE id=?",
                (delivery_id, target_session_id, message_id),
            )
        return True

    def update_status(self, message_id: str, status: str) -> bool:
        with self.db.transaction() as conn:
            cur = conn.execute(
                "UPDATE conversation_messages SET status=? WHERE id=?", (status, message_id)
            )
            return cur.rowcount > 0

    # ---- 读取 ------------------------------------------------------------
    def get(self, message_id: str) -> ConversationMessage | None:
        row = self.db.query_one(
            "SELECT m.*, c.type AS conversation_type FROM conversation_messages m "
            "JOIN conversations c ON c.id = m.conversation_id WHERE m.id=?",
            (message_id,),
        )
        return self._row(row, row["conversation_type"]) if row is not None else None

    def latest(self, conversation_id: str, *, limit: int = 500) -> list[ConversationMessage]:
        """取最新 N 条（升序返回）。旧接口兼容用，不受 200 条分页上限约束。"""
        conversation_type, _ = split_conversation_id(conversation_id)
        rows = self.db.query(
            "SELECT * FROM conversation_messages WHERE conversation_id=? "
            "ORDER BY sequence DESC LIMIT ?",
            (conversation_id, max(1, int(limit))),
        )
        return [self._row(row, conversation_type) for row in reversed(rows)]

    def page(
        self, conversation_id: str, *, limit: int = 50, before: int | None = None
    ) -> tuple[list[ConversationMessage], bool]:
        limit = max(1, min(200, int(limit)))
        conversation_type, _ = split_conversation_id(conversation_id)
        if before is None:
            rows = self.db.query(
                "SELECT * FROM conversation_messages WHERE conversation_id=? "
                "ORDER BY sequence DESC LIMIT ?",
                (conversation_id, limit + 1),
            )
        else:
            rows = self.db.query(
                "SELECT * FROM conversation_messages WHERE conversation_id=? AND sequence<? "
                "ORDER BY sequence DESC LIMIT ?",
                (conversation_id, int(before), limit + 1),
            )
        has_more = len(rows) > limit
        if has_more:
            rows = rows[:-1]  # DESC 下末位是最旧一条：丢掉它，保持“向上翻页”语义
        items = [self._row(row, conversation_type) for row in reversed(rows)]
        return items, has_more

    def count(self, conversation_id: str) -> int:
        return int(
            self.db.scalar(
                "SELECT COUNT(*) FROM conversation_messages WHERE conversation_id=?",
                (conversation_id,),
            )
            or 0
        )

    def latest_sequence(self, conversation_id: str) -> int:
        return int(
            self.db.scalar(
                "SELECT COALESCE(MAX(sequence),0) FROM conversation_messages WHERE conversation_id=?",
                (conversation_id,),
            )
            or 0
        )

    # ---- 内部 ------------------------------------------------------------
    @staticmethod
    def _row(row: Any, conversation_type: str) -> ConversationMessage:
        metadata: dict[str, Any] = {}
        raw = row["metadata_json"] if "metadata_json" in row.keys() else None
        if raw:
            try:
                metadata = json.loads(raw)
            except (TypeError, ValueError):
                metadata = {}
        return ConversationMessage(
            id=str(row["id"]),
            conversation_id=str(row["conversation_id"]),
            conversation_type=conversation_type,
            sequence=int(row["sequence"]),
            sender_id=str(row["sender_id"]),
            sender_type=str(row["sender_type"]),
            content=str(row["content"]),
            source_session_id=row["source_session_id"],
            source_turn_id=row["source_turn_id"],
            delivery_id=row["delivery_id"],
            target_session_id=row["target_session_id"],
            causation_id=row["causation_id"],
            client_message_id=row["client_message_id"],
            status=str(row["status"]),
            metadata=metadata,
            created_at=str(row["created_at"]),
        )
