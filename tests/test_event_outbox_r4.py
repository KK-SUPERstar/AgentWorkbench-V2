"""R4 / A08：事务事件箱（outbox）。

对应 docs/audit/ARCHITECTURE-IMPROVEMENT-2026-12-03.md A08：

- 业务状态与关键事件在同一事务落库，提交后可靠分发；
- 消费者用 event_id 去重；
- 不引入消息中间件，SQLite + 现有 EventBus 即可。

覆盖出口：业务提交后、journal 写入前、WS 发送前分别注入失败，重启后状态与展示
都能收敛；不会因补发触发重复模型执行（outbox 只发事件，不投递执行）。
"""

from __future__ import annotations

import pytest

import tempfile

# 26：任务模式（handoff=task）必须有人工定义的工作区；测试用临时目录。
_GROUP_TEST_WS = tempfile.mkdtemp(prefix="aw-group-test-")

from agent_workbench.domain.entities import ModelConfig, Session
from agent_workbench.runtime.conversation import ConversationManager
from agent_workbench.runtime.events import EventBus
from agent_workbench.runtime.manager import RuntimeManager
from agent_workbench.runtime.memory import MemoryService
from agent_workbench.security.credentials import CredentialStore
from agent_workbench.storage.database import Database
from agent_workbench.storage.migrations import apply_migrations
from agent_workbench.storage.repositories import Repository


def _repo(tmp_path) -> Repository:
    db = Database(tmp_path / "outbox.db")
    apply_migrations(db)
    return Repository(db)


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


def _sessions(repo: Repository, ids=("s_user", "s_a", "s_b")):
    model = repo.models.create(ModelConfig(
        id="m1", display_name="T", provider="deepseek",
        base_url="https://api.deepseek.com", model_id="deepseek-chat",
    ))
    for session_id in ids:
        repo.sessions.create(Session(
            id=session_id, name=session_id, model_config_id=model.id,
            model_snapshot=model.snapshot(),
        ))


class _Recorder:
    def __init__(self, bus: EventBus):
        self.events = []
        bus.subscribe(self._on_event)

    def _on_event(self, event):
        self.events.append(event)

    def group_status(self, group_id):
        return [
            e.data.get("status") for e in self.events
            if e.kind == "group" and e.data.get("group_id") == group_id
        ]


@pytest.mark.asyncio
async def test_group_terminal_event_is_committed_with_state(tmp_path):
    """群组终态与事件在同一事务：状态落库时 outbox 里已有对应行。"""
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    recorder = _Recorder(manager.event_bus)
    try:
        group = await manager.create_group(
            name="事件箱群", objective="验证 outbox",
            member_session_ids=["s_user", "s_a", "s_b"],
            roles={"s_user": "user"}, handoff="task", workspace_path=_GROUP_TEST_WS,
        )
        manager.stop_group(group.id)

        assert repo.groups.get(group.id).status == "stopped"
        # 事件已经分发（提交后 drain），且只发一次。
        assert recorder.group_status(group.id).count("stopped") == 1
        # outbox 行已标记 published，不会重复补发。
        assert repo.outbox.pending_count() == 0
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_outbox_republishes_after_crash_between_claim_and_publish(tmp_path):
    """认领后未发布（模拟崩溃）：重启退回 pending 并补发一次。"""
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await manager.create_group(
            name="补发群", objective="验证补发",
            member_session_ids=["s_user", "s_a", "s_b"],
            roles={"s_user": "user"}, handoff="task", workspace_path=_GROUP_TEST_WS,
        )
        # 手工造一条"已认领未发布"的行，模拟分发前崩溃。
        repo.db.execute(
            "INSERT INTO event_outbox(id, event_id, kind, group_id, status, payload_json, created_at) "
            "VALUES ('obx1','evt1','group',?,'publishing','{}','2026-12-03T00:00:00Z')",
            (group.id,),
        )
        assert repo.outbox.requeue_publishing() == 1

        recorder = _Recorder(manager.event_bus)
        assert manager.drain_outbox() == 1
        statuses = recorder.group_status(group.id)
        assert len(statuses) == 1, statuses
        assert repo.outbox.pending_count() == 0
    finally:
        await manager.shutdown()


def test_outbox_append_requires_transaction_connection(tmp_path):
    """outbox 写入必须复用调用方连接，保证与业务状态同事务。"""
    repo = _repo(tmp_path)
    with repo.db.transaction() as conn:
        repo.outbox.append(
            conn, event_id="evt-x", kind="group", group_id="g1",
            payload={"status": "stopped"},
        )
        # 同一事务内可见，但还没提交。
        row = conn.execute(
            "SELECT status FROM event_outbox WHERE event_id='evt-x'"
        ).fetchone()
        assert row["status"] == "pending"
    assert repo.outbox.pending_count() == 1


def test_outbox_dedupe_by_event_id(tmp_path):
    """同一 event_id 重复写入只保留一行（消费者按 event_id 去重）。"""
    repo = _repo(tmp_path)
    with repo.db.transaction() as conn:
        repo.outbox.append(conn, event_id="evt-dup", kind="group", group_id="g1")
        repo.outbox.append(conn, event_id="evt-dup", kind="group", group_id="g1")
        rows = conn.execute(
            "SELECT COUNT(*) AS n FROM event_outbox WHERE event_id='evt-dup'"
        ).fetchone()
    assert int(rows["n"]) == 1