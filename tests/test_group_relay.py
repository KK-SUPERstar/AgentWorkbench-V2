"""多 Agent 群组会话：确定性接力、幂等、用户优先输入、暂停/停止、预算与重启恢复。

不调用真实模型：直接驱动 RuntimeManager.on_turn_completed 与投递仓储，
验证控制器语义（与 test_multi_collaboration 同款手法）。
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
                     members=("s_user", "s_a", "s_b"), roles=None, max_rounds=0,
                     budget=None, handoff="task"):
    return await manager.create_group(
        name=name, objective=objective,
        member_session_ids=list(members), roles=roles or {"s_user": "user"},
        max_rounds=max_rounds, budget=budget, handoff=handoff, workspace_path=_GROUP_TEST_WS,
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
async def test_new_group_defaults_to_conversational_handoff(tmp_path):
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await manager.create_group(
            name="默认聊天群",
            objective="",
            member_session_ids=["s_user", "s_a", "s_b"],
            roles={"s_user": "user"},
        )
        assert group.handoff == "message"
        assert _deliveries(repo, group) == [], "聊天群创建后应等待用户首条消息"
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_group_progress_reports_current_and_next_speaker(tmp_path):
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager, name="状态群")
        repo.turns.create(
            turn_id="turn_live", session_id="s_a", trigger="delivery",
            collaboration_id=group.collaboration_id, task_id=group.task_id,
            chain_depth=1, status="running",
        )

        progress = manager.group_progress(group.id)

        assert progress["current_speaker"] == "s_a"
        assert progress["next_speaker"] == "s_b"
    finally:
        await manager.shutdown()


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
async def test_manual_one_way_route_adds_affixes_and_waits_at_endpoint(tmp_path):
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    calls: list[tuple[str, str, str | None]] = []

    class _ChatWorker:
        def __init__(self, session_id: str):
            self.session_id = session_id

        def enqueue_user(self, text: str, *, collaboration_id: str | None = None):
            calls.append((self.session_id, text, collaboration_id))

    try:
        group = await _make_group(repo, manager, handoff="message")
        manager.ensure_worker = lambda session_id: _ChatWorker(session_id)  # type: ignore[method-assign]
        routes = manager.set_group_routes(group.id, [{
            "source_session_id": "s_a",
            "target_session_id": "s_b",
            "direction": "one_way",
            "header_text": "【人工补充头】只检查用户体验",
            "footer_text": "【人工补充尾】完成后先等待",
        }])
        assert len(routes) == 1
        assert manager.group_detail(group.id)["routes"][0]["direction"] == "one_way"

        turn_a = await _completed_turn(
            repo, "s_a", group.collaboration_id, group.task_id, "turn_route_a",
        )
        await manager.on_turn_completed(None, turn_a, "A 的公开输出", None)

        assert calls and calls[-1][0] == "s_b"
        delivered_body = calls[-1][1]
        assert delivered_body.startswith("【人工补充头】只检查用户体验\n\n")
        assert "A 的公开输出" in delivered_body
        assert delivered_body.endswith("\n\n【人工补充尾】完成后先等待")
        timeline = manager.group_messages(group.id)
        public_a = next(row for row in timeline if row["turn_id"] == turn_a.id)
        assert public_a["content"] == "A 的公开输出"
        assert "人工补充头" not in public_a["content"]

        before = len(calls)
        turn_b = await _completed_turn(
            repo, "s_b", group.collaboration_id, group.task_id, "turn_route_b",
        )
        await manager.on_turn_completed(None, turn_b, "B 的末端输出", None)

        assert len(calls) == before, "单向线路末端不能回退到成员顺序继续派发"
        assert repo.groups.get(group.id).status == "active"
        assert manager.group_progress(group.id)["next_speaker"] is None
        timeline = manager.group_messages(group.id)
        assert sum(row["turn_id"] == turn_b.id for row in timeline) == 1
        assert next(row for row in timeline if row["turn_id"] == turn_b.id)["content"] == "B 的末端输出"
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_manual_two_way_route_returns_to_sender(tmp_path):
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager)
        manager.set_group_routes(group.id, [{
            "source_session_id": "s_a",
            "target_session_id": "s_b",
            "direction": "two_way",
            "header_text": "人工头",
            "footer_text": "人工尾",
        }])

        turn_b = await _completed_turn(
            repo, "s_b", group.collaboration_id, group.task_id, "turn_route_back",
        )
        await manager.on_turn_completed(None, turn_b, "B 返回给 A", None)

        delivery = _deliveries(repo, group)[-1]
        assert delivery.sender_session_id == "s_b"
        assert delivery.recipient_session_id == "s_a"
        assert delivery.body.startswith("人工头\n\n")
        assert delivery.body.endswith("\n\n人工尾")
        assert manager.group_progress(group.id)["next_speaker"] == "s_a"
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_manual_routes_reject_duplicate_or_nonmember_sources(tmp_path):
    repo = _repo(tmp_path)
    _sessions(repo, ids=("s_user", "s_a", "s_b", "s_c"))
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager)
        with pytest.raises(ValueError, match="当前群组成员"):
            manager.set_group_routes(group.id, [{
                "source_session_id": "s_a", "target_session_id": "s_c",
            }])
        with pytest.raises(ValueError, match="只能指定一个接收方"):
            manager.set_group_routes(group.id, [
                {
                    "source_session_id": "s_a", "target_session_id": "s_b",
                    "direction": "two_way",
                },
                {
                    "source_session_id": "s_b", "target_session_id": "s_a",
                    "direction": "one_way",
                },
            ])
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
        # max_rounds=1 是"1 轮"（A、B 各说一次）：回绕后允许跑满本轮，
        # 回到起点时才停，所以这里是 2 跳 2 条投递，而不是按跳数掐断。
        assert len(_deliveries(repo, group)) == 2
        updated = repo.groups.get(group.id)
        assert updated.round_no == 1
        assert updated.status == "active", "第 1 轮刚开跑，还没到收尾时机"

        turn_a2 = await _completed_turn(repo, "s_a", group.collaboration_id, group.task_id, "turn_a2")
        await manager.on_turn_completed(None, turn_a2, "输出", None)
        turn_b2 = await _completed_turn(repo, "s_b", group.collaboration_id, group.task_id, "turn_b2")
        await manager.on_turn_completed(None, turn_b2, "输出", None)
        # 第 1 轮已跑满，再次回绕时触发上限收尾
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

# ---- G1/G2/G3：轮次、验收、插话、恢复 -------------------------------------


@pytest.mark.asyncio
async def test_round_increments_only_on_wrap(tmp_path):
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager)
        turn_a = await _completed_turn(repo, "s_a", group.collaboration_id, group.task_id, "t_a1")
        await manager.on_turn_completed(None, turn_a, "A1", None)
        assert repo.groups.get(group.id).round_no == 0

        turn_b = await _completed_turn(repo, "s_b", group.collaboration_id, group.task_id, "t_b1")
        await manager.on_turn_completed(None, turn_b, "B1", None)
        # B（末位）→ A（首位）= 进入第 1 轮
        assert repo.groups.get(group.id).round_no == 1
        rows = manager.group_messages(group.id)
        system = [r for r in rows if r["kind"] == "round"]
        assert any("第 1 轮开始" in r["content"] for r in system), rows
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_verdict_only_last_speaker_can_report(tmp_path):
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager)
        denied = manager.record_group_verdict(group.id, "s_a", True, "A 认为通过")
        assert denied["status"] == "denied"
        assert denied["expected_session_id"] == "s_b"

        ok = manager.record_group_verdict(group.id, "s_b", False, "缺少回归测试")
        assert ok["status"] == "ok" and ok["verdict"] == "rejected"
        assert repo.groups.get(group.id).verdict_reason == "缺少回归测试"
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_message_handoff_is_chat_loop_without_verdict_or_duplicate_timeline(tmp_path):
    """会话式接力围绕消息循环，不验收、不带工程任务头、每棒只落一条时间线。"""
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    calls: list[tuple[str, str, str | None]] = []

    class _ChatWorker:
        def __init__(self, session_id: str):
            self.session_id = session_id

        def enqueue_user(self, text: str, *, collaboration_id: str | None = None):
            calls.append((self.session_id, text, collaboration_id))

    try:
        group = await _make_group(
            repo, manager, objective="", handoff="message",
        )
        manager.ensure_worker = lambda session_id: _ChatWorker(session_id)  # type: ignore[method-assign]

        denied = manager.record_group_verdict(group.id, "s_b", True, "聊天结束")
        assert denied["status"] == "denied"
        assert repo.groups.get(group.id).verdict is None

        turn_a = await _completed_turn(
            repo, "s_a", group.collaboration_id, group.task_id, "turn_chat_a",
        )
        await manager.on_turn_completed(None, turn_a, "喵喵喵", None)
        assert calls and calls[-1][0] == "s_b"
        assert "这是持续对话，不是验收任务" in calls[-1][1]
        assert "群组目标" not in calls[-1][1]
        assert "上一轮验收结论" not in calls[-1][1]

        turn_b = await _completed_turn(
            repo, "s_b", group.collaboration_id, group.task_id, "turn_chat_b",
        )
        await manager.on_turn_completed(None, turn_b, "继续唱下去", None)

        updated = repo.groups.get(group.id)
        assert updated.status == "active"
        assert updated.auto_relay is True
        assert updated.round_no == 1
        rows = manager.group_messages(group.id)
        assert sum(row["turn_id"] == "turn_chat_a" for row in rows) == 1
        assert sum(row["turn_id"] == "turn_chat_b" for row in rows) == 1
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_accepted_verdict_ends_group_without_relay(tmp_path):
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager)
        manager.record_group_verdict(group.id, "s_b", True, "验收通过")

        before = len(_deliveries(repo, group))
        turn_b = await _completed_turn(repo, "s_b", group.collaboration_id, group.task_id, "t_b_ok")
        await manager.on_turn_completed(None, turn_b, "全部完成", None)

        assert len(_deliveries(repo, group)) == before, "验收通过后不得再接力"
        updated = repo.groups.get(group.id)
        assert updated.status == "ended"
        assert updated.ended_reason == "accepted"
        assert updated.auto_relay is False
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_interjection_is_queued_while_a_turn_is_running(tmp_path):
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager)
        # 模拟 A 正在执行：控制器据此判断"插话不能新开一条链"。
        manager._running_group_speaker = lambda _group: "s_a"

        result = await manager.send_group_message(
            group.id, "s_user", "另外补一个异常退出场景", mode="safe",
        )
        assert result["status"] == "queued_interjection"
        assert result["running_session_id"] == "s_a"
        assert _deliveries(repo, group) == [], "安全插话不应立刻产生投递"
        pending = repo.groups.pending_interjections(group.id)
        assert len(pending) == 1 and pending[0].content.startswith("另外补一个")

        # 下一棒派发时把插话拼进输入，并标记已处理
        turn_a = await _completed_turn(repo, "s_a", group.collaboration_id, group.task_id, "t_a2")
        await manager.on_turn_completed(None, turn_a, "A2", None)
        deliveries = _deliveries(repo, group)
        assert any("另外补一个异常退出场景" in d.body for d in deliveries)
        assert repo.groups.pending_interjections(group.id) == []
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_recover_active_groups_resumes_chain(tmp_path):
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager)
        recovered = await manager.recover_active_groups()
        assert group.id in recovered
        deliveries = _deliveries(repo, group)
        assert len(deliveries) == 1
        assert deliveries[0].recipient_session_id == "s_a"
        assert deliveries[0].causation_id.startswith("recover:")

        # 幂等：同一轮次重复恢复不会双发
        await manager.recover_active_groups()
        assert len(_deliveries(repo, group)) == 1
    finally:
        await manager.shutdown()

@pytest.mark.asyncio
async def test_failed_turn_retries_same_speaker_then_stops(tmp_path):
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager)
        group.retry_limit = 2
        repo.groups.update(group)

        async def _failed_turn(turn_id):
            turn = repo.turns.create(
                turn_id=turn_id, session_id="s_a", trigger="delivery",
                collaboration_id=group.collaboration_id, task_id=group.task_id,
                chain_depth=1, trace_id=f"trace_{turn_id}", correlation_id=f"trace_{turn_id}",
                root_turn_id=turn_id, status="failed",
            )
            return turn

        turn1 = await _failed_turn("t_a_fail1")
        assert await manager.on_group_turn_failed(turn1, RuntimeError("模型 500")) == "retried"
        deliveries = [d for d in _deliveries(repo, group) if d.recipient_session_id == "s_a"]
        assert len(deliveries) == 1, "失败的一棒要原地重跑，不能跳给下一位"
        assert deliveries[0].causation_id.startswith("retry:")

        turn2 = await _failed_turn("t_a_fail2")
        assert await manager.on_group_turn_failed(turn2, RuntimeError("模型 500")) == "retried"
        turn3 = await _failed_turn("t_a_fail3")
        assert await manager.on_group_turn_failed(turn3, RuntimeError("模型 500")) == "stopped"
        updated = repo.groups.get(group.id)
        assert updated.status == "stopped"
        assert updated.ended_reason == "retry_exhausted"

        rows = manager.group_messages(group.id)
        assert any(r["kind"] == "retry" and "停止接力" in r["content"] for r in rows)
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_successful_turn_resets_retry_counter(tmp_path):
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager)
        group.retry_limit = 3
        repo.groups.update(group)
        turn = repo.turns.create(
            turn_id="t_a_failX", session_id="s_a", trigger="delivery",
            collaboration_id=group.collaboration_id, task_id=group.task_id,
            chain_depth=1, trace_id="trace_x", correlation_id="trace_x",
            root_turn_id="t_a_failX", status="failed",
        )
        await manager.on_group_turn_failed(turn, RuntimeError("超时"))
        assert repo.groups.get(group.id).retry_count == 1

        ok = await _completed_turn(repo, "s_a", group.collaboration_id, group.task_id, "t_a_ok")
        await manager.on_turn_completed(None, ok, "A 好了", None)
        assert repo.groups.get(group.id).retry_count == 0
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_default_group_stops_only_after_five_failed_retries(tmp_path, monkeypatch):
    import agent_workbench.runtime.group_ops as group_ops

    monkeypatch.setattr(group_ops, "RETRY_BACKOFF_BASE_S", 0.0)
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager)
        assert group.retry_limit == 5
        for attempt in range(5):
            turn = repo.turns.create(
                turn_id=f"t_default_retry_{attempt}",
                session_id="s_a",
                trigger="delivery",
                collaboration_id=group.collaboration_id,
                task_id=group.task_id,
                chain_depth=1,
                trace_id=f"trace_default_{attempt}",
                correlation_id=f"trace_default_{attempt}",
                root_turn_id=f"t_default_retry_{attempt}",
                status="failed",
            )
            assert await manager.on_group_turn_failed(turn, RuntimeError("模型错误")) == "retried"

        sixth = repo.turns.create(
            turn_id="t_default_retry_5",
            session_id="s_a",
            trigger="delivery",
            collaboration_id=group.collaboration_id,
            task_id=group.task_id,
            chain_depth=1,
            trace_id="trace_default_5",
            correlation_id="trace_default_5",
            root_turn_id="t_default_retry_5",
            status="failed",
        )
        assert await manager.on_group_turn_failed(sixth, RuntimeError("模型错误")) == "stopped"
        assert repo.groups.get(group.id).ended_reason == "retry_exhausted"
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_retry_backoff_can_be_skipped_and_still_retries(tmp_path, monkeypatch):
    import agent_workbench.runtime.group_ops as group_ops

    monkeypatch.setattr(group_ops, "RETRY_BACKOFF_BASE_S", 0.0)
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager)
        group.retry_limit = 1
        repo.groups.update(group)
        turn = repo.turns.create(
            turn_id="t_backoff", session_id="s_a", trigger="delivery",
            collaboration_id=group.collaboration_id, task_id=group.task_id,
            chain_depth=1, trace_id="trace_bo", correlation_id="trace_bo",
            root_turn_id="t_backoff", status="failed",
        )
        assert await manager.on_group_turn_failed(turn, RuntimeError("429")) == "retried"
        assert len(_deliveries(repo, group)) == 1
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_mention_turn_returns_to_original_position(tmp_path, monkeypatch):
    """@ 临时插入：B 被 @ 补一次发言后，链回到本来该轮到的 A，且不推进轮次。"""
    import agent_workbench.runtime.group_ops as group_ops

    monkeypatch.setattr(group_ops, "RETRY_BACKOFF_BASE_S", 0.0)
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager)
        # 用户 @B（此时 A 才是本应轮到的人）
        sent = await manager.send_group_message(
            group.id, "s_user", "B 你先看一下", ["s_b"],
        )
        assert sent["status"] == "queued"
        mention_delivery = next(
            d for d in _deliveries(repo, group)
            if d.recipient_session_id == "s_b" and (d.causation_id or "").startswith("mention:")
        )
        assert mention_delivery.causation_id == f"mention:{group.id}:s_a"

        # B 完成 → 必须回到 A，而不是按 B 的下一棒绕回 B/A 之外的人
        turn_b = repo.turns.create(
            turn_id="t_mention_b", session_id="s_b", trigger="delivery",
            collaboration_id=group.collaboration_id, task_id=group.task_id,
            source_delivery_id=mention_delivery.id,
            chain_depth=1, trace_id="trace_mb", correlation_id="trace_mb",
            root_turn_id="t_mention_b", status="completed",
        )
        await manager.on_turn_completed(None, turn_b, "B 的补充", None)
        after = _deliveries(repo, group)
        assert any(
            d.recipient_session_id == "s_a" and not (d.causation_id or "").startswith("mention:")
            for d in after
        ), f"被 @ 的成员说完后必须回到原位置，实际投递={[(d.recipient_session_id, d.causation_id) for d in after]}"
        assert repo.groups.get(group.id).round_no == 0, "@ 临时插入不应推进轮次"
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_round_completed_event_is_distinct_from_task_completed(tmp_path):
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    kinds: list[str] = []
    try:
        original = manager.event_bus.emit

        def _spy(kind, session_id=None, **data):
            kinds.append(kind)
            return original(kind, session_id, **data)

        manager.event_bus.emit = _spy  # type: ignore[method-assign]
        group = await _make_group(repo, manager)
        turn_a = await _completed_turn(repo, "s_a", group.collaboration_id, group.task_id, "t_rc_a")
        await manager.on_turn_completed(None, turn_a, "A", None)
        turn_b = await _completed_turn(repo, "s_b", group.collaboration_id, group.task_id, "t_rc_b")
        await manager.on_turn_completed(None, turn_b, "B", None)
        assert "group.round_completed" in kinds
        assert "group.task_completed" not in kinds, "没验收通过就不能报任务完成"

        manager.record_group_verdict(group.id, "s_b", True, "通过")
        turn_a2 = await _completed_turn(repo, "s_a", group.collaboration_id, group.task_id, "t_rc_a2")
        await manager.on_turn_completed(None, turn_a2, "A2", None)
        turn_b2 = await _completed_turn(repo, "s_b", group.collaboration_id, group.task_id, "t_rc_b2")
        await manager.on_turn_completed(None, turn_b2, "B2", None)
        assert "group.task_completed" in kinds
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_accepted_with_empty_output_still_ends_group(tmp_path):
    """末位成员提交通过但正文为空：仍必须收尾，不能停在 accepted+active。"""
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager)
        manager.record_group_verdict(group.id, "s_b", True, "已经做完")
        before = len(_deliveries(repo, group))

        turn_b = await _completed_turn(repo, "s_b", group.collaboration_id, group.task_id, "t_empty_b")
        await manager.on_turn_completed(None, turn_b, "   ", None)

        assert len(_deliveries(repo, group)) == before, "空输出也不得继续派活"
        updated = repo.groups.get(group.id)
        assert updated.status == "ended" and updated.ended_reason == "accepted"
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_accepted_then_failure_is_not_retried(tmp_path):
    """先提交通过、随后这一轮才报错：验收优先，不许退化成失败重试。"""
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager)
        manager.record_group_verdict(group.id, "s_b", True, "通过")
        before = len(_deliveries(repo, group))

        turn_b = await _completed_turn(repo, "s_b", group.collaboration_id, group.task_id, "t_acc_fail")
        repo.turns.finish(turn_b.id, "failed", error="boom")
        turn_b = repo.turns.get(turn_b.id)
        result = await manager.on_group_turn_failed(turn_b, RuntimeError("boom"))

        assert result == "stopped:accepted"
        assert len(_deliveries(repo, group)) == before
        updated = repo.groups.get(group.id)
        assert updated.status == "ended" and updated.ended_reason == "accepted"
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_user_message_in_turn_boundary_gap_is_queued(tmp_path):
    """上一棒投递已入队但还没开跑：此时插话必须排队，不能另起并行链。"""
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager)
        turn_a = await _completed_turn(repo, "s_a", group.collaboration_id, group.task_id, "t_gap_a")
        await manager.on_turn_completed(None, turn_a, "A 的输出", None)
        before = len(_deliveries(repo, group))
        assert before == 1, "A 完成后应先给 B 入队一条接力投递"

        result = await manager.send_group_message(
            group.id, "s_user", "补充一句要求", mode="interrupt",
        )

        assert result["status"] == "queued_interjection", result
        assert len(_deliveries(repo, group)) == before, "空窗期插话不得新增投递"
        pending = repo.groups.pending_interjections(group.id)
        assert len(pending) == 1 and pending[0].content == "补充一句要求"
    finally:
        await manager.shutdown()



@pytest.mark.asyncio
async def test_user_mirror_turn_does_not_double_dispatch(tmp_path):
    """用户会话的 trigger=user 镜像轮次不能当成接力的一棒。"""
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager)
        before = len(_deliveries(repo, group))
        mirror = repo.turns.create(
            turn_id="turn_user_mirror", session_id="s_user", trigger="user",
            collaboration_id=group.collaboration_id, task_id=group.task_id,
            chain_depth=1, trace_id="t_mirror", correlation_id="t_mirror",
            root_turn_id="turn_user_mirror", status="completed",
        )
        await manager.on_turn_completed(None, mirror, "用户会话自己的回复", None)

        assert len(_deliveries(repo, group)) == before, "镜像轮次不得再派首棒"
        messages = repo.conversations.latest(f"group:{group.id}", limit=50) if hasattr(repo, "conversations") else []
        assert all(m.sender_id != "s_user" for m in messages), "用户回复不能被写成群组 agent 消息"
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_accepted_closes_collaboration_and_task(tmp_path):
    """accepted 之后协作与任务必须一起收尾，不能一直挂 running。"""
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager)
        manager.record_group_verdict(group.id, "s_b", True, "好了")
        turn_b = await _completed_turn(repo, "s_b", group.collaboration_id, group.task_id, "t_acc_close")
        await manager.on_turn_completed(None, turn_b, "完成", None)

        collab = repo.collaborations.get(group.collaboration_id)
        task = repo.tasks.get(group.task_id)
        assert collab.status == "ended", collab.status
        # A01：验收通过是正常完成，Task 必须写 completed，不能复用"用户停止"的 cancelled。
        assert task is not None and task.status == "completed", task.status
        assert task.finished_at is not None, "正常完成必须记录结束时间"
        assert repo.deliveries.list_pending() == [], "验收通过后不得留有排队投递"
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_interjection_mention_target_gets_a_turn(tmp_path):
    """运行中 safe 模式 @ 某人：下一棒要额外给被 @ 者投一条 mention 投递。"""
    repo = _repo(tmp_path)
    _sessions(repo, ids=("s_user", "s_a", "s_b", "s_c"))
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager, members=("s_user", "s_a", "s_b", "s_c"))
        from agent_workbench.domain.entities import GroupInterjection
        from agent_workbench.utils.ids import new_id

        repo.groups.add_interjection(GroupInterjection(
            id=new_id("gij"), group_id=group.id, sender_id="s_user",
            content="顺带请 C 也看一下", message_id=None,
            mention_session_ids=("s_c",), mode="safe",
        ))
        turn_a = await _completed_turn(repo, "s_a", group.collaboration_id, group.task_id, "t_gij_a")
        await manager.on_turn_completed(None, turn_a, "A 的输出", None)

        causes = [(d.recipient_session_id, d.causation_id) for d in _deliveries(repo, group)]
        assert any(
            recipient == "s_c" and (cause or "").startswith("mention-extra:")
            for recipient, cause in causes
        ), causes
        assert repo.groups.pending_interjections(group.id) == [], "投递成功后插话应被标记已处理"

        # 旁支那一棒跑完不得再派一棒，也不得推进轮次（否则同一个人跑两次）。
        extra = next(
            d for d in _deliveries(repo, group)
            if (d.causation_id or "").startswith("mention-extra:")
        )
        before = len(_deliveries(repo, group))
        turn_c = repo.turns.create(
            turn_id="t_extra_c", session_id="s_c", trigger="delivery",
            collaboration_id=group.collaboration_id, task_id=group.task_id,
            source_delivery_id=extra.id, chain_depth=1,
            trace_id="t_extra_c", correlation_id="t_extra_c",
            root_turn_id="t_extra_c", status="completed",
        )
        await manager.on_turn_completed(None, turn_c, "C 的补充", None)
        assert len(_deliveries(repo, group)) == before, "旁支点名不得再产生投递"
        assert repo.groups.get(group.id).round_no == 0, "旁支点名不得推进轮次"
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_pause_and_resume_denied_on_terminal_group(tmp_path):
    """终态群组不允许 pause/resume 复活。"""
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager)
        manager.stop_group(group.id)
        with pytest.raises(ValueError):
            manager.pause_group(group.id)
        with pytest.raises(ValueError):
            await manager.resume_group(group.id)
        assert repo.groups.get(group.id).status == "stopped"
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_recover_resumes_after_last_speaker_and_is_idempotent(tmp_path):
    """崩溃恢复要接在最后一棒之后，且重复调用不重复投递。"""
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager)
        turn_a = await _completed_turn(repo, "s_a", group.collaboration_id, group.task_id, "t_rec_a")
        await manager.on_turn_completed(None, turn_a, "A 完成", None)
        # 模拟 A→B 的投递在崩溃中丢失
        for item in repo.deliveries.list_by_task(group.task_id):
            repo.deliveries.mark_completed(item.id)

        recovered = await manager.recover_active_groups()
        assert recovered == [group.id]
        fresh = [d for d in repo.deliveries.list_by_task(group.task_id)]
        assert fresh[-1].recipient_session_id == "s_b", [d.recipient_session_id for d in fresh]

        again = await manager.recover_active_groups()
        assert again == [], "第二次恢复不得重复投递"
    finally:
        await manager.shutdown()



@pytest.mark.asyncio
async def test_recover_target_after_two_rounds_uses_finish_time(tmp_path):
    """两轮交替后最后一棒是 B：恢复必须派给 A，不能被会话内 seq 并列带偏。"""
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager)
        seq = [("s_a", "t_r_a1"), ("s_b", "t_r_b1"), ("s_a", "t_r_a2"), ("s_b", "t_r_b2")]
        for session_id, turn_id in seq:
            await _completed_turn(repo, session_id, group.collaboration_id, group.task_id, turn_id)
        for item in repo.deliveries.list_by_task(group.task_id):
            repo.deliveries.mark_completed(item.id)

        recovered = await manager.recover_active_groups()
        assert recovered == [group.id]
        last = repo.deliveries.list_by_task(group.task_id)[-1]
        assert last.recipient_session_id == "s_a", last.recipient_session_id
    finally:
        await manager.shutdown()


class _PipelineHost:
    """ExecutionPipeline 只需 repo/manager/session_id 三个只读入口。"""

    def __init__(self, repo, manager, session_id):
        self.repo = repo
        self.manager = manager
        self.session_id = session_id


@pytest.mark.asyncio
async def test_relay_group_context_still_exposes_verdict(tmp_path):
    """relay 协作不暴露 send_message，但群组轮次必须能拿到 report_verdict。"""
    from agent_workbench.runtime.execution_pipeline import ExecutionPipeline

    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager)
        pipeline_a = ExecutionPipeline(_PipelineHost(repo, manager, "s_a"), lifecycle=None)
        found, is_last = pipeline_a.build_group_context(group.collaboration_id)
        assert found is not None and found.id == group.id
        assert is_last is False, "A 不是末位成员"
        # relay 模式仍不注入协作工具上下文（避免模型绕过接力图）。
        assert pipeline_a.build_collaboration(group.collaboration_id, "t_ctx") is None

        pipeline_b = ExecutionPipeline(_PipelineHost(repo, manager, "s_b"), lifecycle=None)
        found_b, is_last_b = pipeline_b.build_group_context(group.collaboration_id)
        assert found_b is not None and found_b.id == group.id
        assert is_last_b is True, "B 是末位成员，应能提交验收"

        assert pipeline_a.build_group_context(None) == (None, False)
        assert pipeline_a.build_group_context("collab_missing") == (None, False)
    finally:
        await manager.shutdown()
