"""多 Agent 群组会话：确定性接力、幂等、用户优先输入、暂停/停止、预算与重启恢复。

不调用真实模型：直接驱动 RuntimeManager.on_turn_completed 与投递仓储，
验证控制器语义（与 test_multi_collaboration 同款手法）。
"""

from __future__ import annotations

import pytest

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
    db = Database(tmp_path / "groups.db")
    apply_migrations(db)
    return Repository(db)


def _sessions(repo: Repository, ids=("s_user", "s_a", "s_b")):
    model = repo.models.create(_model())
    rows = []
    for session_id in ids:
        rows.append(repo.sessions.create(Session(
            id=session_id, name=session_id, model_config_id=model.id, model_snapshot=model.snapshot(),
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


async def _make_group(repo, manager, *, name="接力群", objective="把关键词传下去",
                     members=("s_user", "s_a", "s_b"), roles=None, max_rounds=0, budget=None):
    return await manager.create_group(
        name=name, objective=objective,
        member_session_ids=list(members), roles=roles or {"s_user": "user"},
        max_rounds=max_rounds, budget=budget,
    )


async def _completed_turn(repo, session_id, collab_id, task_id, turn_id):
    return repo.turns.create(
        turn_id=turn_id, session_id=session_id, trigger="delivery",
        collaboration_id=collab_id, task_id=task_id, chain_depth=1,
        trace_id=f"trace_{turn_id}", correlation_id=f"trace_{turn_id}",
        root_turn_id=turn_id, status="completed",
    )


def _deliveries(repo, group):
    return repo.deliveries.list_by_task(group.task_id)


@pytest.mark.asyncio
async def test_group_create_and_deterministic_relay(tmp_path):
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager)
        assert group.status == "active"
        assert group.collaboration_id is not None
        members = repo.groups.members(group.id)
        assert [m.role for m in members] == ["user", "speaker", "speaker"]

        collab = repo.collaborations.get(group.collaboration_id)
        assert collab.mode == "relay"
        assert collab.direction == "one_way"

        # A 完成 → 投递给 B（不给自己）
        turn_a = await _completed_turn(repo, "s_a", group.collaboration_id, group.task_id, "turn_a1")
        await manager.on_turn_completed(None, turn_a, "A 的公开输出", None)
        deliveries = _deliveries(repo, group)
        assert deliveries, "A 完成后应向 B 投递"
        assert {d.recipient_session_id for d in deliveries} == {"s_b"}
        assert all(d.sender_session_id == "s_a" for d in deliveries)

        # B 完成 → 回绕给 A
        turn_b = await _completed_turn(repo, "s_b", group.collaboration_id, group.task_id, "turn_b1")
        await manager.on_turn_completed(None, turn_b, "B 的公开输出", None)
        assert {d.recipient_session_id for d in _deliveries(repo, group)} == {"s_b", "s_a"}
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_group_relay_is_idempotent_and_never_self_triggers(tmp_path):
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager, name="幂等群")
        turn_a = await _completed_turn(repo, "s_a", group.collaboration_id, group.task_id, "turn_a1")
        await manager.on_turn_completed(None, turn_a, "输出", None)
        first = len(_deliveries(repo, group))
        # 同一完成事件重复触发：不重复启动下一轮
        await manager.on_turn_completed(None, turn_a, "输出", None)
        assert len(_deliveries(repo, group)) == first
        # A 不会收到自己的输出
        assert all(d.recipient_session_id != "s_a" for d in _deliveries(repo, group))
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_failed_turn_does_not_advance_relay(tmp_path):
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager, name="失败群")
        failed = repo.turns.create(
            turn_id="turn_failed", session_id="s_a", trigger="delivery",
            collaboration_id=group.collaboration_id, task_id=group.task_id,
            chain_depth=1, status="failed",
        )
        await manager.on_turn_completed(None, failed, "半截输出", None)
        assert _deliveries(repo, group) == []
        interrupted = repo.turns.create(
            turn_id="turn_int", session_id="s_a", trigger="delivery",
            collaboration_id=group.collaboration_id, task_id=group.task_id,
            chain_depth=1, status="interrupted",
        )
        await manager.on_turn_completed(None, interrupted, "半截输出", None)
        assert _deliveries(repo, group) == []
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_user_message_priority_and_mention(tmp_path):
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager, name="用户群")
        # 无 @：发给下一发言者（A 是第一个 speaker）
        result = await manager.send_group_message(group.id, "s_user", "请继续")
        assert result["status"] == "queued"
        assert result["targets"] == ["s_a"]
        # 有 @：只发给被 @ 的成员
        result = await manager.send_group_message(
            group.id, "s_user", "@s_b 请看这个", mention_session_ids=["s_b"],
        )
        assert result["status"] == "queued"
        assert result["targets"] == ["s_b"]
        # @ 列表中的发送者自己被过滤，其余成员仍正常投递
        result = await manager.send_group_message(
            group.id, "s_user", "x", mention_session_ids=["s_a", "s_user"],
        )
        assert result["status"] == "queued"
        assert result["targets"] == ["s_a"]
        # @ 的目标不在群组内 → 拒绝
        result = await manager.send_group_message(
            group.id, "s_user", "x", mention_session_ids=["s_not_member"],
        )
        assert result["status"] == "denied"
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_pause_stops_relay_but_stop_cancels(tmp_path):
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager, name="控制群")
        manager.pause_group(group.id)
        assert repo.groups.get(group.id).auto_relay is False
        assert repo.groups.get(group.id).status == "paused"
        turn_a = await _completed_turn(repo, "s_a", group.collaboration_id, group.task_id, "turn_a1")
        await manager.on_turn_completed(None, turn_a, "输出", None)
        assert _deliveries(repo, group) == []

        manager.stop_group(group.id)
        assert repo.groups.get(group.id).ended_reason == "用户停止群组"
        assert repo.groups.get(group.id).status == "stopped"
        assert repo.collaborations.get(group.collaboration_id).status == "ended"
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_pause_resume_stop_chain_writes_status(tmp_path):
    """pause → resume → stop 全链路：status 每次都落库（B A7 DoD）。"""
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager, name="链路群")
        row = repo.groups.get(group.id)
        assert row.status == "active"

        manager.pause_group(group.id)
        assert repo.groups.get(group.id).status == "paused"
        assert repo.groups.get(group.id).auto_relay is False

        await manager.resume_group(group.id)
        row = repo.groups.get(group.id)
        assert row.status == "active"
        assert row.auto_relay is True

        manager.stop_group(group.id)
        row = repo.groups.get(group.id)
        assert row.status == "stopped"
        assert row.auto_relay is False
        assert row.ended_reason == "用户停止群组"
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_finish_group_is_idempotent_on_terminal(tmp_path):
    """重复 stop 不重复写终态、不重复 emit（A7 遗留修）。"""
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    emitted = []
    real_emit = manager.event_bus.emit

    def _recording_emit(kind, session_id=None, **kwargs):
        emitted.append((kind, kwargs.get("status")))
        return real_emit(kind, session_id, **kwargs)

    manager.event_bus.emit = _recording_emit
    try:
        group = await _make_group(repo, manager, name="幂等群")
        manager.stop_group(group.id)
        manager.stop_group(group.id)  # 重复 stop
        manager.stop_group(group.id)

        row = repo.groups.get(group.id)
        assert row.status == "stopped"
        assert row.ended_reason == "用户停止群组"
        stopped_events = [e for e in emitted if e == ("group", "stopped")]
        assert len(stopped_events) == 1, "终态只 emit 一次，重复 stop 幂等"
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_start_group_denied_after_finished(tmp_path):
    """已结束（ended/stopped）的群组不能重新开始；paused 的「开始」回到 active。"""
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager, name="终态群")
        manager.stop_group(group.id)
        result = await manager.start_group(group.id)
        assert result["status"] == "denied"

        group2 = await _make_group(repo, manager, name="暂停群")
        manager.pause_group(group2.id)
        result = await manager.start_group(group2.id)
        assert result["status"] == "ok"
        assert repo.groups.get(group2.id).status == "active"
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_max_rounds_and_single_speaker(tmp_path):
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager, name="上限群", max_rounds=1)
        turn_a = await _completed_turn(repo, "s_a", group.collaboration_id, group.task_id, "turn_a1")
        await manager.on_turn_completed(None, turn_a, "输出", None)
        assert len(_deliveries(repo, group)) == 1
        turn_b = await _completed_turn(repo, "s_b", group.collaboration_id, group.task_id, "turn_b1")
        await manager.on_turn_completed(None, turn_b, "输出", None)
        # max_rounds=1：第一棒投递后已达上限，不再接力
        assert len(_deliveries(repo, group)) == 1
        assert repo.groups.get(group.id).ended_reason == "max_rounds"
        assert repo.groups.get(group.id).status == "ended"

        # 单发言者群组：完成后不接力（禁止自触发）
        repo2 = _repo(tmp_path / "single")
        _sessions(repo2, ids=("s_user", "s_a"))
        manager2 = _manager(tmp_path / "single", repo2)
        try:
            single = await _make_group(
                repo2, manager2, name="单人群", members=("s_user", "s_a"),
            )
            turn = await _completed_turn(repo2, "s_a", single.collaboration_id, single.task_id, "t1")
            await manager2.on_turn_completed(None, turn, "输出", None)
            assert repo2.deliveries.list_by_task(single.task_id) == []
            assert repo2.groups.get(single.id).status == "ended"
            assert repo2.groups.get(single.id).ended_reason == "single_speaker"
        finally:
            await manager2.shutdown()
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_group_lifecycle_and_members(tmp_path):
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager, name="生命群")
        detail = manager.group_detail(group.id)
        assert detail is not None
        assert len(detail["members"]) == 3
        assert detail["progress"]["delivery_count"] == 0

        # 移除成员后链边重建（不含 user 角色）
        manager.remove_member(group.id, "s_b")
        assert repo.groups.member_session_ids(group.id) == ["s_user", "s_a"]
        # 归档后拒绝编辑
        manager.archive_group(group.id)
        assert repo.groups.get(group.id).status == "archived"
        with pytest.raises(ValueError):
            manager.update_group(group.id, name="不应成功")
        manager.delete_group(group.id)
        assert repo.groups.get(group.id) is None
        assert repo.collaborations.get(group.collaboration_id).status == "ended"
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_budget_pause_blocks_relay(tmp_path, monkeypatch):
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager, name="预算群", budget={"max_model_calls": 1})
        collab_id = group.collaboration_id

        class _Blocked:
            blocked = True

            def reason(self):
                return "模型调用数超限"

        def _blocked_check(task_id, **kwargs):
            repo.collaborations.update_status(collab_id, "paused")
            return _Blocked()

        monkeypatch.setattr(manager, "check_task_budget", _blocked_check)
        turn_a = await _completed_turn(repo, "s_a", collab_id, group.task_id, "turn_a1")
        await manager.on_turn_completed(None, turn_a, "输出", None)
        assert _deliveries(repo, group) == []
        assert repo.collaborations.get(collab_id).status == "paused"
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_group_messages_shared_stream(tmp_path):
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager, name="消息群", objective="接力写诗")
        turn = repo.turns.create(
            turn_id="turn_user_msg", session_id="s_user", trigger="user",
            collaboration_id=group.collaboration_id, task_id=group.task_id,
            chain_depth=0, status="completed",
        )
        repo.messages.add(
            message_id="msg_u", session_id="s_user", turn_id=turn.id,
            role="user", kind="text", content="接力写诗",
        )
        turn_a = await _completed_turn(repo, "s_a", group.collaboration_id, group.task_id, "turn_a1")
        repo.messages.add(
            message_id="msg_a", session_id="s_a", turn_id=turn_a.id,
            role="user", kind="collaboration", content="A 的输出",
            metadata={"collaboration_id": group.collaboration_id, "from_session_id": "s_a"},
        )
        await manager.on_turn_completed(None, turn_a, "A 的输出", None)
        rows = manager.group_messages(group.id)
        assert [r["role"] for r in rows] == ["user", "agent"]
        assert rows[0]["sender"] == "用户"
        assert rows[1]["sender"] == "s_a"
    finally:
        await manager.shutdown()
