"""R1 / A01 + A03：群组终态跨表一致与"一次 turn 只处理一次"。

对应 docs/audit/ARCHITECTURE-IMPROVEMENT-2026-12-03.md：

- A01：群组进入终态时，载体协作、关联 Task、待执行投递必须一起收尾；
  验收通过写 ``task=completed``，用户停止写 ``cancelled``，重试耗尽写 ``failed``。
- A03：取消分支（守卫失败 / 用户停止）也必须让群组控制器消费一次结果，
  且同一个 turn 最多处理一次。

不调用真实模型：直接驱动 RuntimeManager 与 SessionWorker 的终态路径。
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
from agent_workbench.providers.errors import AgentError
from agent_workbench.runtime.session_worker import SessionWorker, TurnRequest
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
    db = Database(tmp_path / "groups.db")
    apply_migrations(db)
    return Repository(db)


def _sessions(repo: Repository, ids=("s_user", "s_a", "s_b")):
    model = repo.models.create(_model())
    rows = []
    for session_id in ids:
        rows.append(repo.sessions.create(Session(
            id=session_id, name=session_id, model_config_id=model.id,
            model_snapshot=model.snapshot(),
        )))
    return rows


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


async def _make_group(repo, manager, *, members=("s_user", "s_a", "s_b"), max_rounds=0):
    return await manager.create_group(
        name="收尾群", objective="验证终态跨表一致",
        member_session_ids=list(members), roles={"s_user": "user"},
        max_rounds=max_rounds, handoff="task", workspace_path=_GROUP_TEST_WS,
    )


async def _completed_turn(repo, session_id, collab_id, task_id, turn_id):
    return repo.turns.create(
        turn_id=turn_id, session_id=session_id, trigger="delivery",
        collaboration_id=collab_id, task_id=task_id, chain_depth=1,
        trace_id=f"trace_{turn_id}", correlation_id=f"trace_{turn_id}",
        root_turn_id=turn_id, status="completed",
    )


def _failed_turn(repo, group, turn_id):
    return repo.turns.create(
        turn_id=turn_id, session_id="s_a", trigger="delivery",
        collaboration_id=group.collaboration_id, task_id=group.task_id,
        chain_depth=1, trace_id=f"trace_{turn_id}", correlation_id=f"trace_{turn_id}",
        root_turn_id=turn_id, status="failed",
    )


def _deliveries(repo, group):
    return repo.deliveries.list_by_task(group.task_id)


class _EventRecorder:
    """订阅 EventBus，按 kind/status 统计事件（EventBus 没有历史缓冲）。"""

    def __init__(self, event_bus):
        self.events = []
        event_bus.subscribe(self._on_event)

    def _on_event(self, event):
        self.events.append(event)

    def count(self, kind, status=None):
        return len([
            e for e in self.events
            if e.kind == kind and (status is None or e.data.get("status") == status)
        ])


# ---- A01：终态跨表一致 -------------------------------------------------

@pytest.mark.asyncio
async def test_retry_exhausted_closes_collaboration_and_task(tmp_path):
    """重试额度耗尽：group=stopped / collaboration=ended / task=failed。"""
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager)
        group.retry_limit = 0
        repo.groups.update(group)
        turn = _failed_turn(repo, group, "t_exhaust")

        assert await manager.on_group_turn_failed(turn, RuntimeError("模型 500")) == "stopped"

        assert repo.groups.get(group.id).status == "stopped"
        assert repo.collaborations.get(group.collaboration_id).status == "ended"
        task = repo.tasks.get(group.task_id)
        assert task is not None and task.status == "failed", task.status
        assert task.finished_at is not None
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_retry_exhausted_cancels_pending_deliveries(tmp_path):
    """终态不得留下可执行投递：queued 投递必须同事务置为 failed。"""
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager)
        turn_a = await _completed_turn(repo, "s_a", group.collaboration_id, group.task_id, "t_a1")
        await manager.on_turn_completed(None, turn_a, "A 的输出", None)
        pending = [d for d in _deliveries(repo, group) if d.status == "queued"]
        assert pending, "A 完成后应有一条排队投递"

        group.retry_limit = 0
        repo.groups.update(group)
        failed = _failed_turn(repo, group, "t_b_fail")
        assert await manager.on_group_turn_failed(failed, RuntimeError("超时")) == "stopped"

        assert all(d.status == "failed" for d in _deliveries(repo, group))
        assert repo.deliveries.list_pending() == []
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_manual_stop_cancels_task(tmp_path):
    """用户停止：task=cancelled（与正常完成区分）。"""
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager)
        manager.stop_group(group.id)

        assert repo.groups.get(group.id).status == "stopped"
        assert repo.collaborations.get(group.collaboration_id).status == "ended"
        task = repo.tasks.get(group.task_id)
        assert task is not None and task.status == "cancelled", task.status
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_single_speaker_completes_task(tmp_path):
    """无下一成员 = 正常走完：task=completed。"""
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager, members=("s_user", "s_a"))
        turn_a = await _completed_turn(repo, "s_a", group.collaboration_id, group.task_id, "t_single")
        await manager.on_turn_completed(None, turn_a, "只有我一个", None)

        assert repo.groups.get(group.id).status == "ended"
        task = repo.tasks.get(group.task_id)
        assert task is not None and task.status == "completed", task.status
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_max_rounds_completes_task(tmp_path):
    """达轮次上限 = 正常走完：task=completed。"""
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager, max_rounds=1)
        for index, (speaker, turn_id) in enumerate(
            [("s_a", "t_r1_a"), ("s_b", "t_r1_b"), ("s_a", "t_r2_a")]
        ):
            turn = await _completed_turn(
                repo, speaker, group.collaboration_id, group.task_id, turn_id,
            )
            await manager.on_turn_completed(None, turn, f"输出 {index}", None)

        assert repo.groups.get(group.id).status == "ended"
        assert repo.groups.get(group.id).ended_reason == "max_rounds"
        task = repo.tasks.get(group.task_id)
        assert task is not None and task.status == "completed", task.status
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_delivery_limit_terminates_group(tmp_path):
    """投递额度耗尽：群组必须一起进终态，task=failed。"""
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager)
        repo.db.execute(
            "UPDATE collaborations SET max_deliveries=1 WHERE id=?",
            (group.collaboration_id,),
        )

        turn_a = await _completed_turn(repo, "s_a", group.collaboration_id, group.task_id, "t_lim_a")
        await manager.on_turn_completed(None, turn_a, "A", None)
        turn_b = await _completed_turn(repo, "s_b", group.collaboration_id, group.task_id, "t_lim_b")
        await manager.on_turn_completed(None, turn_b, "B", None)

        assert repo.groups.get(group.id).status == "stopped"
        assert repo.groups.get(group.id).ended_reason == "delivery_limit"
        assert repo.collaborations.get(group.collaboration_id).status == "ended"
        task = repo.tasks.get(group.task_id)
        assert task is not None and task.status == "failed", task.status
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_terminal_state_never_regresses(tmp_path):
    """完成与停止并发：先落库者定终态，后到者不改写、不重复 emit。"""
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    recorder = _EventRecorder(manager.event_bus)
    try:
        group = await _make_group(repo, manager)
        manager.record_group_verdict(group.id, "s_b", True, "好了")
        turn_b = await _completed_turn(repo, "s_b", group.collaboration_id, group.task_id, "t_acc")
        await manager.on_turn_completed(None, turn_b, "完成", None)

        # 完成之后再执行用户停止：不得把 ended/completed 回退成 stopped/cancelled。
        manager.stop_group(group.id)
        manager.stop_group(group.id)

        assert repo.groups.get(group.id).status == "ended"
        task = repo.tasks.get(group.task_id)
        assert task is not None and task.status == "completed", task.status
        assert recorder.count("group", "ended") == 1, "终态只 emit 一次"
        assert recorder.count("group", "stopped") == 0
    finally:
        await manager.shutdown()


# ---- A03：取消分支的群组通知 -------------------------------------------

class _GroupHookManager:
    """只实现 SessionWorker 需要的群组钩子，记录调用次数。"""

    def __init__(self):
        self.calls: list[tuple[str, str]] = []

    async def on_group_turn_failed(self, turn, exc):
        self.calls.append((turn.id, type(exc).__name__))
        return "stopped"


def _guard_error() -> AgentError:
    return AgentError(
        category="guard",
        code="repeat_read",
        message_raw="重复读取同一内容",
        exception_type="GuardBlockedError",
        title_zh="重复读取同一内容",
    )


def _worker(repo: Repository, manager, hook) -> SessionWorker:
    """真实 manager 提供 bus/event_bus，hook 充当 SessionWorker 看到的 manager。"""
    return SessionWorker(
        session_id="s_a",
        repo=repo,
        bus=manager.bus,
        event_bus=manager.event_bus,
        conversations=manager.conversations,
        credentials=manager.credentials,
        manager=hook,
        inference_semaphore=asyncio.Semaphore(1),
    )


def _codex_session(repo: Repository) -> Session:
    """codex 适配器不要求 API Key，便于在无模型环境里驱动终态分支。"""
    model = repo.models.create(_model())
    return repo.sessions.create(Session(
        id="s_a", name="s_a", model_config_id=model.id,
        model_snapshot=model.snapshot(), adapter_type="codex",
    ))


@pytest.mark.asyncio
async def test_guard_cancel_notifies_group_once(tmp_path):
    """守卫取消（重复读取等）必须通知群组，且一次 turn 只通知一次。"""
    repo = _repo(tmp_path)
    _codex_session(repo)
    manager = _manager(tmp_path, repo)
    hook = _GroupHookManager()
    worker = _worker(repo, manager, hook)
    try:
        async def _cancel(_session, _config, _key, _turn, _request):
            # create_turn 会把 _guard_fatal 复位，所以必须在轮次创建后设置。
            worker._guard_fatal = _guard_error()
            raise asyncio.CancelledError()

        worker._run_agent = _cancel  # type: ignore[assignment]

        request = TurnRequest(text="继续", trigger="user")
        with pytest.raises(asyncio.CancelledError):
            await worker._process(request)
        await asyncio.sleep(0)  # 让 _schedule_group_failure 的后台任务跑完

        assert len(hook.calls) == 1, hook.calls
        assert hook.calls[0][1] == "GuardBlockedError"

        # 同一 turn 再通知一次也必须被吞掉（一次 turn 最多处理一次）。
        turn = repo.turns.get(worker.current_turn_id)
        worker._notify_group_outcome(turn, RuntimeError("x"))
        assert len(hook.calls) == 1
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_user_cancel_notifies_group_without_retry(tmp_path):
    """用户停止：通知群组一次，异常类型是 CancelledError（不触发重试）。"""
    repo = _repo(tmp_path)
    _codex_session(repo)
    manager = _manager(tmp_path, repo)
    hook = _GroupHookManager()
    worker = _worker(repo, manager, hook)
    try:
        async def _cancel(_session, _config, _key, _turn, _request):
            raise asyncio.CancelledError()

        worker._run_agent = _cancel  # type: ignore[assignment]

        request = TurnRequest(text="继续", trigger="user")
        with pytest.raises(asyncio.CancelledError):
            await worker._process(request)
        await asyncio.sleep(0)

        assert len(hook.calls) == 1, hook.calls
        assert hook.calls[0][1] == "CancelledError"
    finally:
        await manager.shutdown()