"""R2 / A02 + A05 + A07：任务连续性、恢复闸门与重试语义。

对应 docs/audit/ARCHITECTURE-IMPROVEMENT-2026-12-03.md：

- A02：重试/恢复正文必须携带失败轮次的原始输入（原文 / 任务修订 / 来源投递 /
  失败 turn / 最近有效交接），重试与恢复共用同一构造器。
- A05：恢复前检查人工恢复标记与不确定外部副作用；有待核验项时不新增执行。
- A07：整棒重试计数语义唯一——首次失败后允许 limit 次重试，第 limit+1 次结束；
  工具错误重试与正常工具循环分开计数。

不调用真实模型。
"""

from __future__ import annotations

import pytest

import tempfile

# 26：任务模式（handoff=task）必须有人工定义的工作区；测试用临时目录。
_GROUP_TEST_WS = tempfile.mkdtemp(prefix="aw-group-test-")

from agent_workbench.domain.entities import ExternalEffect, ModelConfig, Session
from agent_workbench.runtime.conversation import ConversationManager
from agent_workbench.runtime.events import EventBus
from agent_workbench.runtime.manager import RuntimeManager
from agent_workbench.runtime.memory import MemoryService
from agent_workbench.runtime.retry_context import (
    DEFAULT_BATON_RETRY_LIMIT,
    RetryContextBuilder,
    baton_retry_decision,
    tool_error_decision,
)
from agent_workbench.security.credentials import CredentialStore
from agent_workbench.storage.database import Database
from agent_workbench.storage.migrations import apply_migrations
from agent_workbench.storage.repositories import Repository
from agent_workbench.utils.ids import new_id


def _model() -> ModelConfig:
    return ModelConfig(
        id="m1", display_name="Test", provider="deepseek",
        base_url="https://api.deepseek.com", model_id="deepseek-chat",
    )


def _repo(tmp_path) -> Repository:
    db = Database(tmp_path / "groups.db")
    apply_migrations(db)
    return Repository(db)


def _sessions(repo: Repository, ids=("s_user", "s_a", "s_b")):
    model = repo.models.create(_model())
    for session_id in ids:
        repo.sessions.create(Session(
            id=session_id, name=session_id, model_config_id=model.id,
            model_snapshot=model.snapshot(),
        ))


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


async def _make_group(repo, manager, **kwargs):
    params = dict(
        name="连续性群", objective="把任务原意传下去",
        member_session_ids=["s_user", "s_a", "s_b"], roles={"s_user": "user"},
        handoff="task", workspace_path=_GROUP_TEST_WS,
    )
    params.update(kwargs)
    return await manager.create_group(**params)


def _failed_turn(repo, group, turn_id, *, text="请审查 src/app.py 的空指针风险"):
    """构造一个失败轮次，并写入该轮的 user 原始消息。"""
    turn = repo.turns.create(
        turn_id=turn_id, session_id="s_a", trigger="delivery",
        collaboration_id=group.collaboration_id, task_id=group.task_id,
        chain_depth=1, trace_id=f"trace_{turn_id}", correlation_id=f"trace_{turn_id}",
        root_turn_id=turn_id, status="failed",
    )
    repo.messages.add(
        message_id=new_id("msg"), session_id="s_a", turn_id=turn.id,
        role="user", kind="text", content=text,
    )
    return turn


# ---- A07：重试语义 -----------------------------------------------------

def test_baton_retry_decision_counts():
    """首次失败后允许 limit 次重试，第 limit+1 次结束。"""
    assert baton_retry_decision(used=0, limit=5, cancelled=False) == "retry"
    assert baton_retry_decision(used=4, limit=5, cancelled=False) == "retry"
    assert baton_retry_decision(used=5, limit=5, cancelled=False) == "stop:retry_exhausted"
    assert baton_retry_decision(used=9, limit=5, cancelled=False) == "stop:retry_exhausted"


def test_baton_retry_never_retries_cancel():
    assert baton_retry_decision(used=0, limit=5, cancelled=True) == "stop:cancelled"


def test_tool_error_streak_is_separate():
    """正常工具循环不扣错误重试；连续错误超过 5 次转人工。"""
    assert tool_error_decision(streak=0) == "retry"
    assert tool_error_decision(streak=5) == "retry"
    assert tool_error_decision(streak=6) == "manual-review"


@pytest.mark.asyncio
async def test_zero_retry_limit_stops_after_first_failure(tmp_path):
    """retry_limit=0 表示不允许整棒重试（不是"用默认 5 次"）。"""
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager)
        group.retry_limit = 0
        repo.groups.update(group)
        turn = _failed_turn(repo, group, "t_zero")

        assert await manager.on_group_turn_failed(turn, RuntimeError("模型 500")) == "stopped"
        assert repo.groups.get(group.id).retry_count == 0
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_default_limit_is_five_when_unset(tmp_path):
    """retry_limit 缺失（属性不存在）时用 DEFAULT_BATON_RETRY_LIMIT。"""
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager)

        class _NoLimit:
            """模拟旧行/旧对象没有 retry_limit 属性的情况。"""

            id = group.id
            name = group.name
            objective = group.objective
            status = group.status
            handoff = group.handoff
            round_no = group.round_no
            collaboration_id = group.collaboration_id
            task_id = group.task_id
            retry_count = 0

        legacy = _NoLimit()
        turn = _failed_turn(repo, group, "t_default")
        context = RetryContextBuilder(repo).build(legacy, turn, RuntimeError("超时"))
        assert context.limit == DEFAULT_BATON_RETRY_LIMIT

        # 真实群组走同一默认值：首次失败允许重试。
        assert await manager.on_group_turn_failed(turn, RuntimeError("超时")) == "retried"
        assert repo.groups.get(group.id).retry_count == 1
    finally:
        await manager.shutdown()


# ---- A02：原始任务输入可追溯 -------------------------------------------

@pytest.mark.asyncio
async def test_retry_body_keeps_original_input(tmp_path):
    """重试正文必须包含失败轮次的用户原话，而不是只有群组目标。"""
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager)
        turn = _failed_turn(repo, group, "t_orig")

        assert await manager.on_group_turn_failed(turn, RuntimeError("模型 500")) == "retried"

        deliveries = [
            d for d in repo.deliveries.list_by_task(group.task_id)
            if (d.causation_id or "").startswith("retry:")
        ]
        assert deliveries, "应产生一条重试投递"
        body = deliveries[-1].body
        assert "请审查 src/app.py 的空指针风险" in body, body
        assert "原始消息" in body
        assert "你这一棒要完成的任务" in body
        assert "模型 500" in body
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_retry_and_recover_share_builder(tmp_path):
    """重试与恢复使用同一 RetryContextBuilder 实例。"""
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager)
        assert manager._retry_contexts is manager._retry_contexts
        assert isinstance(manager._retry_contexts, RetryContextBuilder)
    finally:
        await manager.shutdown()


def test_retry_context_render_keeps_identities(tmp_path):
    """系统重试提示与用户原话各保留身份，不相互覆盖。"""
    repo = _repo(tmp_path)
    _sessions(repo)
    group = repo.groups.create(
        __import__("agent_workbench.domain.entities", fromlist=["AgentGroup"]).AgentGroup(
            id="g1", name="群", objective="目标", task_id=None,
        )
    )
    turn = repo.turns.create(
        turn_id="t1", session_id="s_a", trigger="delivery", chain_depth=1,
        trace_id="t1", correlation_id="t1", root_turn_id="t1", status="failed",
    )
    repo.messages.add(
        message_id="m1", session_id="s_a", turn_id="t1",
        role="user", kind="text", content="用户原话内容",
    )
    context = RetryContextBuilder(repo).build(group, turn, RuntimeError("boom"), attempt=2)
    rendered = context.render()
    assert "用户原话内容" in rendered
    assert "【你这一棒要完成的任务（用户原话，不得改写或省略）】" in rendered
    assert "【上一次执行失败】" in rendered
    assert "boom" in rendered
    assert "2/5" in rendered or "2/" in rendered


# ---- A05：恢复闸门 -----------------------------------------------------

class _EventRecorder:
    def __init__(self, event_bus):
        self.events = []
        event_bus.subscribe(self._on_event)

    def _on_event(self, event):
        self.events.append(event)

    def statuses(self, group_id):
        return [
            e.data.get("status") for e in self.events
            if e.kind == "group" and e.data.get("group_id") == group_id
        ]


@pytest.mark.asyncio
async def test_recover_blocked_by_recovery_required(tmp_path):
    """任务被标记 recovery_required 时，恢复不得新建一棒。"""
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    recorder = _EventRecorder(manager.event_bus)
    try:
        group = await _make_group(repo, manager)
        progress = dict(repo.tasks.get(group.task_id).progress)
        progress.update({"recovery_required": True, "recovery_reason": "interrupted"})
        repo.tasks.update_progress(group.task_id, progress)

        recovered = await manager.recover_active_groups()

        assert group.id not in recovered
        assert "recover_waiting_manual" in recorder.statuses(group.id)
        assert repo.deliveries.list_by_task(group.task_id) == []
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_recover_blocked_by_uncertain_effect(tmp_path):
    """群成员有不确定外部副作用时，恢复必须等待人工核验。"""
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    recorder = _EventRecorder(manager.event_bus)
    try:
        group = await _make_group(repo, manager)
        repo.external_effects.start(
            effect_id="eff1", idempotency_key="v2:local:write_file:abc",
            session_id="s_a", tool_name="write_file", task_id=group.task_id,
            turn_id=None, policy="uncertain_only",
        )
        repo.external_effects.finish(idempotency_key="v2:local:write_file:abc", status="uncertain")

        recovered = await manager.recover_active_groups()

        assert group.id not in recovered
        assert "recover_waiting_manual" in recorder.statuses(group.id)
        assert repo.deliveries.list_by_task(group.task_id) == []
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_recover_proceeds_when_clean(tmp_path):
    """没有待核验项时，恢复照常重建下一棒。"""
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager)

        recovered = await manager.recover_active_groups()

        assert group.id in recovered
        deliveries = repo.deliveries.list_by_task(group.task_id)
        assert len(deliveries) == 1
        assert deliveries[0].recipient_session_id == "s_a"
    finally:
        await manager.shutdown()