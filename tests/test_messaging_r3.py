"""R3-MSG 一期验收：统一消息内核（对应 docs/messaging/ACCEPTANCE.md）。

覆盖：
- D1 连发 3 条 → sequence 1/2/3
- D2 删除成员 Session 后群组历史不变
- D3 600 条游标分页完整取回
- D4 client_message_id 幂等
- D5 用户消息 source_turn_id 恒为 null，接力消息非 null
- R1 同发送者→同接收者连发 2 条都产生投递（P0 回归）
- R3 移除成员取消其 queued 投递

不使用 sleep、不依赖真实模型：Worker 用假对象替身，只驱动持久化与投递路径。
"""

from __future__ import annotations

import pytest

import tempfile

# 26：任务模式（handoff=task）必须有人工定义的工作区；测试用临时目录。
_GROUP_TEST_WS = tempfile.mkdtemp(prefix="aw-group-test-")

from agent_workbench.domain.entities import ModelConfig, Session
from agent_workbench.messaging.conversations import ConversationStore
from agent_workbench.runtime.conversation import ConversationManager
from agent_workbench.runtime.events import EventBus
from agent_workbench.runtime.manager import RuntimeManager
from agent_workbench.runtime.memory import MemoryService
from agent_workbench.security.credentials import CredentialStore
from agent_workbench.storage.database import Database
from agent_workbench.storage.migrations import apply_migrations
from agent_workbench.storage.repositories import Repository


def _model() -> ModelConfig:
    return ModelConfig(
        id="m1", display_name="Test", provider="deepseek",
        base_url="https://api.deepseek.com", model_id="deepseek-chat",
    )


def _repo(tmp_path) -> Repository:
    db = Database(tmp_path / "msg.db")
    apply_migrations(db)
    return Repository(db)


def _sessions(repo: Repository, count: int = 3):
    model = repo.models.create(_model())
    return [
        repo.sessions.create(Session(
            id=f"s{i}", name=f"S{i}", model_config_id=model.id,
            model_snapshot=model.snapshot(),
        ))
        for i in range(count)
    ]


def _manager(tmp_path, repo: Repository) -> RuntimeManager:
    bus = EventBus()
    bus.set_journal(repo.events)
    return RuntimeManager(
        repo=repo,
        credentials=CredentialStore(repo.secrets),
        event_bus=bus,
        conversations=ConversationManager(tmp_path / "conversations.db"),
        memory=MemoryService(tmp_path / "memory.db", project_id="test"),
    )


class _FakeWorker:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str | None]] = []

    def enqueue_user(self, text: str, collaboration_id: str | None = None) -> None:
        self.calls.append((text, collaboration_id))

    def wake_delivery(self) -> None:
        return None


async def _group(manager: RuntimeManager, members=("s0", "s1")):
    return await manager.create_group(
        name="MSG 群", objective="x", member_session_ids=list(members),
        roles={"s0": "user"}, handoff="task", workspace_path=_GROUP_TEST_WS,
    )


def _messages(repo: Repository) -> list[dict]:
    return [
        dict(row) for row in repo.db.query(
            "SELECT * FROM conversation_messages ORDER BY conversation_id, sequence"
        )
    ]


@pytest.mark.asyncio
async def test_consecutive_user_messages_are_not_deduplicated(tmp_path, monkeypatch):
    """D1 + R1：用户连发两条都必须落库并各自产生投递（P0 回归）。"""
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    fake = _FakeWorker()
    monkeypatch.setattr(manager, "ensure_worker", lambda session_id: fake)
    try:
        group = await _group(manager)
        first = await manager.send_group_message(group.id, "s0", "第一条")
        second = await manager.send_group_message(group.id, "s0", "第二条")
        assert first["delivered"] == 1, first
        assert second["delivered"] == 1, second

        rows = _messages(repo)
        assert [row["sequence"] for row in rows] == [1, 2]
        assert [row["content"] for row in rows] == ["第一条", "第二条"]
        # 用户消息不带 source_turn_id（去重只应作用于系统派生投递）
        assert all(row["source_turn_id"] is None for row in rows)

        deliveries = repo.db.query(
            "SELECT * FROM deliveries WHERE status='queued' ORDER BY created_at"
        )
        assert len(deliveries) == 2
        assert {row["recipient_session_id"] for row in deliveries} == {"s1"}
        # 两条消息都挂上了自己的投递，不是共用一条
        assert {row["message_id"] for row in deliveries} == {row["id"] for row in rows}
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_client_message_id_is_idempotent(tmp_path, monkeypatch):
    """D4：同一 client_message_id 重复提交只落一条，且不重复投递。"""
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    fake = _FakeWorker()
    monkeypatch.setattr(manager, "ensure_worker", lambda session_id: fake)
    try:
        group = await _group(manager)
        first = await manager.send_group_message(
            group.id, "s0", "只发一次", client_message_id="c-1"
        )
        second = await manager.send_group_message(
            group.id, "s0", "只发一次", client_message_id="c-1"
        )
        assert first["status"] == "queued"
        assert second["status"] == "duplicate"
        assert first["message_id"] == second["message_id"]
        assert len(_messages(repo)) == 1
        assert repo.db.scalar("SELECT COUNT(*) FROM deliveries") == 1
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_group_history_survives_member_session_deletion(tmp_path, monkeypatch):
    """D2：删除成员 Session 后群组历史仍在（历史不再依赖成员 Session 生命周期）。"""
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    fake = _FakeWorker()
    monkeypatch.setattr(manager, "ensure_worker", lambda session_id: fake)
    try:
        group = await _group(manager)
        await manager.send_group_message(group.id, "s0", "删库前的一条")
        before = manager.group_messages(group.id)
        assert len(before) == 1

        repo.groups.remove_member(group.id, "s1")
        repo.sessions.delete("s1")

        after = manager.group_messages(group.id)
        assert len(after) == 1
        assert after[0]["content"] == "删库前的一条"
        assert after[0]["message_id"] == before[0]["message_id"]
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_cursor_pagination_reads_all_600_messages(tmp_path):
    """D3：600 条消息按游标分页可完整取回，无重复、无跳号。"""
    repo = _repo(tmp_path)
    store = ConversationStore(repo.db)
    conversation_id = store.ensure_conversation("group", "grp_paging", title="分页群")
    for index in range(600):
        store.append(
            conversation_id,
            sender_id="s0",
            sender_type="user",
            content=f"msg-{index}",
        )

    collected: list[int] = []
    before = None
    pages = 0
    while True:
        items, has_more = store.page(conversation_id, limit=50, before=before)
        assert items, "分页中途出现空页"
        collected = [item.sequence for item in items] + collected
        pages += 1
        if not has_more:
            break
        before = items[0].sequence
        assert pages < 20, "分页未收敛"

    assert collected == list(range(1, 601))
    assert store.latest_sequence(conversation_id) == 600


@pytest.mark.asyncio
async def test_relay_message_links_turn_and_target(tmp_path):
    """D5：接力消息带 source_turn_id / target_session_id，并进入同一时间线。"""
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _group(manager, members=("s0", "s1", "s2"))
        turn = repo.turns.create(
            turn_id="t1", session_id="s1", trigger="delivery",
            collaboration_id=group.collaboration_id, task_id=group.task_id,
            chain_depth=1, trace_id="trace_t1", correlation_id="trace_t1",
            root_turn_id="t1", status="completed",
        )
        await manager.on_turn_completed(None, turn, "接力输出", None)
        rows = _messages(repo)
        relay = [row for row in rows if row["sender_type"] == "agent"]
        assert len(relay) == 1
        assert relay[0]["source_turn_id"] == "t1"
        assert relay[0]["target_session_id"] == "s2"
        assert relay[0]["content"] == "接力输出"
        assert relay[0]["sequence"] == 1
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_remove_member_cancels_queued_delivery(tmp_path, monkeypatch):
    """R3：移除成员后其尚未执行的投递转 cancelled；已开始执行的（running）不动。"""
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    fake = _FakeWorker()
    monkeypatch.setattr(manager, "ensure_worker", lambda session_id: fake)
    try:
        group = await _group(manager)
        queued, _ = await manager.bus.enqueue(
            collaboration_id=group.collaboration_id,
            sender_session_id="s0",
            recipient_session_id="s1",
            body="待执行",
            source_turn_id=None,
        )
        running, _ = await manager.bus.enqueue(
            collaboration_id=group.collaboration_id,
            sender_session_id="s0",
            recipient_session_id="s1",
            body="执行中",
            source_turn_id="t-running",
        )
        assert queued is not None and running is not None
        repo.deliveries.mark_running(running.id)

        manager.remove_member(group.id, "s1")

        assert repo.deliveries.get(queued.id).status == "cancelled"
        assert repo.deliveries.get(running.id).status == "running"
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_remove_member_cancelled_event_carries_message_id(tmp_path, monkeypatch):
    """R3-MSG：取消帧必须带 message_id/conversation_id，前端才能把消息标成取消。"""
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    fake = _FakeWorker()
    monkeypatch.setattr(manager, "ensure_worker", lambda session_id: fake)
    seen: list[tuple[str, dict]] = []
    manager.event_bus.subscribe(lambda event: seen.append((event.kind, dict(event.data))))
    try:
        group = await _group(manager)
        sent = await manager.send_group_message(group.id, "s0", "@S1 请回复", ["s1"])
        assert sent["status"] == "queued"
        assert sent["delivered"] == 1
        message_id = sent["message_id"]
        assert [kind for kind, _ in seen if kind == "message.cancelled"] == []

        manager.remove_member(group.id, "s1")

        cancelled = [data for kind, data in seen if kind == "message.cancelled"]
        assert len(cancelled) == 1
        assert cancelled[0]["message_id"] == message_id
        assert cancelled[0]["conversation_id"] == f"group:{group.id}"
        row = repo.db.query_one(
            "SELECT status FROM conversation_messages WHERE id=?", (message_id,)
        )
        assert row["status"] == "cancelled"
    finally:
        await manager.shutdown()
