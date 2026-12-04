"""R3-A5 后端扩展：并发创建群组、接力幂等、失败不接力、预算阻断、重启恢复。

无网络、无真实后端：直接驱动 RuntimeManager 与仓储（与 test_group_relay 同款手法）。
不允许 sleep 等时序脆弱写法。
"""

from __future__ import annotations

import asyncio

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


def _model() -> ModelConfig:
    return ModelConfig(
        id="m1", display_name="Test", provider="deepseek",
        base_url="https://api.deepseek.com", model_id="deepseek-chat",
    )


def _repo(tmp_path) -> Repository:
    db = Database(tmp_path / "r3a.db")
    apply_migrations(db)
    return Repository(db)


def _sessions(repo: Repository, count: int = 3):
    model = repo.models.create(_model())
    return [
        repo.sessions.create(Session(
            id=f"s{i}", name=f"S{i}", model_config_id=model.id, model_snapshot=model.snapshot(),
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


async def _group(repo, manager, *, members=("s0", "s1", "s2"), max_rounds=0, budget=None):
    return await manager.create_group(
        name="R3A5 群", objective="x", member_session_ids=list(members),
        roles={"s0": "user"}, max_rounds=max_rounds, budget=budget, handoff="task", workspace_path=_GROUP_TEST_WS,
    )


async def _completed_turn(repo, session_id, collab_id, task_id, turn_id):
    return repo.turns.create(
        turn_id=turn_id, session_id=session_id, trigger="delivery",
        collaboration_id=collab_id, task_id=task_id, chain_depth=1,
        trace_id=f"trace_{turn_id}", correlation_id=f"trace_{turn_id}",
        root_turn_id=turn_id, status="completed",
    )


@pytest.mark.asyncio
async def test_concurrent_group_creation_is_isolated(tmp_path):
    """并发创建两个群组：互不串扰，协作/任务/链边各自独立。"""
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        first, second = await asyncio.gather(
            _group(repo, manager),
            _group(repo, manager, members=("s0", "s2", "s1")),
        )
        assert first.id != second.id
        assert first.collaboration_id != second.collaboration_id
        assert first.task_id != second.task_id
        # 各自链边只覆盖自己的成员
        edges_first = repo.collab_edges.list(first.collaboration_id)
        edges_second = repo.collab_edges.list(second.collaboration_id)
        assert {e.source_session_id for e in edges_first} == {"s0", "s1"}
        assert {e.source_session_id for e in edges_second} == {"s0", "s2"}
        # A 完成后只向本群组的下一发言者投递
        turn = await _completed_turn(repo, "s1", first.collaboration_id, first.task_id, "t1")
        await manager.on_turn_completed(None, turn, "out", None)
        deliveries = repo.deliveries.list_by_task(first.task_id)
        assert {d.recipient_session_id for d in deliveries} == {"s2"}
        assert repo.deliveries.list_by_task(second.task_id) == []
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_relay_idempotency_survives_restart_semantics(tmp_path):
    """重启后内存幂等集合丢失，数据库唯一约束兜底：不重复消费历史消息。"""
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _group(repo, manager)
        turn = await _completed_turn(repo, "s1", group.collaboration_id, group.task_id, "t1")
        await manager.on_turn_completed(None, turn, "out", None)
        first = len(repo.deliveries.list_by_task(group.task_id))
        # 重启模拟：新 manager（内存集合为空）重复同一完成事件
        manager2 = _manager(tmp_path, repo)
        try:
            await manager2.on_turn_completed(None, turn, "out", None)
            # 数据库唯一约束挡住重复投递
            assert len(repo.deliveries.list_by_task(group.task_id)) == first
        finally:
            await manager2.shutdown()
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_group_archive_blocks_relay_and_messages(tmp_path):
    """归档群组：接力停止、用户消息被拒（状态为 archived）。"""
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _group(repo, manager)
        manager.archive_group(group.id)
        assert repo.groups.get(group.id).status == "archived"
        turn = await _completed_turn(repo, "s1", group.collaboration_id, group.task_id, "t1")
        await manager.on_turn_completed(None, turn, "out", None)
        assert repo.deliveries.list_by_task(group.task_id) == []
        result = await manager.send_group_message(group.id, "s0", "hi")
        assert result["status"] == "denied"
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_group_budget_block_then_resume_after_limit_raise(tmp_path):
    """预算阻断后协作 paused；人工追加预算（resume_task_with_budget）后恢复。"""
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _group(repo, manager, budget={"max_model_calls": 1})

        class _Blocked:
            blocked = True
            exceeded = []

            def reason(self):
                return "模型调用数超限"

            def to_dict(self):
                return {"reason": "模型调用数超限"}

        def _blocked_check(task_id, **kwargs):
            repo.collaborations.update_status(group.collaboration_id, "paused")
            return _Blocked()

        # 模拟预算评估阻塞（真实链路由 usage 累积触发）
        import unittest.mock as mock

        with mock.patch.object(manager, "check_task_budget", _blocked_check):
            turn = await _completed_turn(repo, "s1", group.collaboration_id, group.task_id, "t1")
            await manager.on_turn_completed(None, turn, "out", None)
        assert repo.deliveries.list_by_task(group.task_id) == []
        assert repo.collaborations.get(group.collaboration_id).status == "paused"

        # 人工追加预算恢复（真实动作：raise_budget_limits 写 budget_events）
        task = repo.tasks.get(group.task_id)
        from agent_workbench.runtime.budget import raise_budget_limits

        class _Report:
            exceeded = []

        new_budget = raise_budget_limits(task, _Report(), percent=100)
        repo.tasks.update_budget(group.task_id, new_budget)
        await manager.resume_group(group.id)
        assert repo.collaborations.get(group.collaboration_id).status == "running"
        assert repo.groups.get(group.id).auto_relay is True
    finally:
        await manager.shutdown()
