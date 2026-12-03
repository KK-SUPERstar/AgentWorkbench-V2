"""P0 会话合同：类型白名单、sequence 隔离、幂等作用域、迁移清理。

对应 ``docs/messaging/MESSAGE-CONTRACT.md`` 第 1/2 节。只驱动
``ConversationStore`` 与真实 SQLite，不使用模型、网络或 sleep。
"""

from __future__ import annotations

import pytest

from agent_workbench.messaging.conversations import (
    CONVERSATION_TYPES,
    ConversationStore,
    conversation_id_for,
)
from agent_workbench.storage.database import Database
from agent_workbench.storage.migrations import MIGRATIONS, apply_migrations


@pytest.fixture()
def db(tmp_path):
    database = Database(tmp_path / "conversation-contract.db")
    apply_migrations(database)
    return database


def test_conversation_types_are_explicit():
    assert CONVERSATION_TYPES == frozenset({"group", "direct", "task"})


def test_unknown_type_is_rejected_before_write(tmp_path):
    with pytest.raises(ValueError):
        conversation_id_for("bogus", "x")

    store = ConversationStore(Database(tmp_path / "reject.db"))
    with pytest.raises(ValueError):
        store.ensure_conversation("bogus", "x")
    with pytest.raises(ValueError):
        store.append("bogus:x", sender_id="user", sender_type="user", content="hi")


def test_empty_ref_is_rejected():
    with pytest.raises(ValueError):
        conversation_id_for("group", "")


def test_sequence_is_monotonic_and_isolated_per_conversation(db):
    store = ConversationStore(db)
    first = store.ensure_conversation("direct", "sess_a")
    second = store.ensure_conversation("direct", "sess_b")

    a1, created_a1 = store.append(
        first, sender_id="user", sender_type="user", content="a1",
    )
    b1, created_b1 = store.append(
        second, sender_id="user", sender_type="user", content="b1",
    )
    a2, created_a2 = store.append(
        first, sender_id="sess_a", sender_type="agent", content="a2",
    )

    assert (a1.sequence, a2.sequence) == (1, 2)
    assert b1.sequence == 1
    assert all([created_a1, created_b1, created_a2])


def test_client_message_id_is_scoped_to_conversation(db):
    store = ConversationStore(db)
    first = store.ensure_conversation("direct", "sess_a")
    second = store.ensure_conversation("direct", "sess_b")

    original, created = store.append(
        first, sender_id="user", sender_type="user", content="hello",
        client_message_id="client-1",
    )
    duplicate, duplicate_created = store.append(
        first, sender_id="user", sender_type="user", content="hello again",
        client_message_id="client-1",
    )
    other, other_created = store.append(
        second, sender_id="user", sender_type="user", content="hello",
        client_message_id="client-1",
    )

    assert created and not duplicate_created
    assert duplicate.id == original.id
    assert duplicate.content == "hello", "幂等命中必须返回既有消息，不覆盖内容"
    assert other_created and other.id != original.id


def test_resolve_accepts_only_known_conversation_types(db):
    store = ConversationStore(db)

    assert store.resolve("group:grp_x") == "group:grp_x"
    assert store.resolve("direct:sess_x") == "direct:sess_x"
    assert store.resolve("task:tsk_x") == "task:tsk_x"
    assert store.resolve("bogus:x") is None
    assert store.resolve("group:") is None
    assert store.resolve("grp_new") == "group:grp_new"
    assert store.resolve("sess_new") == "direct:sess_new"


def test_migration_24_removes_group_session_refs(db):
    """gse_* 是早期把 GroupSession id 当群组 id 的孤儿会话，必须清掉且只清它。"""
    store = ConversationStore(db)
    orphan = store.ensure_conversation("group", "gse_deadbeef", title="orphan")
    store.append(orphan, sender_id="system", sender_type="system", content="old")
    valid = store.ensure_conversation("group", "grp_keep", title="keep")
    store.append(valid, sender_id="system", sender_type="system", content="keep")

    with db.transaction() as conn:
        conn.executescript(dict(MIGRATIONS)[24])

    assert store.get_conversation(orphan) is None
    assert store.count(orphan) == 0
    assert store.get_conversation(valid) is not None
    assert store.count(valid) == 1


async def test_message_api_does_not_expose_task_inbox(tmp_path):
    """task:<session_id> 是内部接力 inbox，消息 API 必须拒绝而不是当 Direct 处理。"""
    from types import SimpleNamespace

    from fastapi import Response

    from agent_workbench.api.routers.conversations import create_message, list_messages
    from agent_workbench.api.schemas import ConversationMessagePayload

    database = Database(tmp_path / "api-task.db")
    apply_migrations(database)
    service = SimpleNamespace(repo=SimpleNamespace(db=database))

    with pytest.raises(KeyError):
        await list_messages("task:sess_x", 50, None, service)
    with pytest.raises(KeyError):
        await create_message(
            "task:sess_x",
            ConversationMessagePayload(content="hi"),
            Response(),
            service,
            None,
        )
