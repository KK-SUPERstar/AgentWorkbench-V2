"""群组任务模式统一 + 人工定义工具执行能力（用户 2026-12-04 需求）。

覆盖：
1. 任务模式（handoff=task）必须有人工定义的群组工作区（收消息模式只需聊天）。
2. 群组范围内人工定义成员工具执行能力：权限可放大会话权限（仅群组内生效）、
   allow/deny 复用 tool_policy 白名单、expires_at 到期失效。
3. 群组人工定义的成员分工（member_intents）按成员注入。
4. 群组聊天不污染成员会话模式（member 会话在群组内执行，权限放大不写回会话表）。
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


def _repo(tmp_path) -> Repository:
    db = Database(tmp_path / "groups.db")
    apply_migrations(db)
    return Repository(db)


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


async def _make_group(repo, manager, *, workspace, handoff="task", members=("s_user", "s_a", "s_b")):
    return await manager.create_group(
        name="能力群", objective="验证人工定义工具能力",
        member_session_ids=list(members), roles={"s_user": "user"},
        workspace_path=workspace, handoff=handoff,
    )


# ---- 1. 任务模式必须有人工定义的工作区 ---------------------------------

@pytest.mark.asyncio
async def test_task_mode_requires_workspace(tmp_path):
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        with pytest.raises(ValueError, match="工作区"):
            await manager.create_group(
                name="无工作区群", objective="x",
                member_session_ids=["s_user", "s_a"], roles={"s_user": "user"},
                handoff="task",
            )
        # 收消息模式不需要工作区
        group = await _make_group(repo, manager, workspace="", handoff="message")
        assert group.handoff == "message"
    finally:
        await manager.shutdown()


# ---- 2. 群组范围内人工定义的成员工具执行能力 ---------------------------

@pytest.mark.asyncio
async def test_member_policy_can_widen_session_permissions(tmp_path):
    """群组里给成员开 write：会话原本 write=False，群组内放大为 True。"""
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager, workspace=str(tmp_path))
        session = repo.sessions.get("s_a")
        assert session.permissions["write"] is False

        policy = manager.set_member_policy(
            group.id, "s_a", permissions={"write": True, "terminal": True},
        )
        assert policy["permissions"]["write"] is True
        assert policy["permissions"]["terminal"] is True

        # 放大只写在群组策略里，不写回会话表。
        assert repo.sessions.get("s_a").permissions["write"] is False
        assert repo.sessions.get("s_a").tool_policy == {}
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_member_policy_rejects_non_member(tmp_path):
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager, workspace=str(tmp_path))
        with pytest.raises(ValueError, match="成员"):
            manager.set_member_policy(group.id, "s_unknown", permissions={"write": True})
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_member_policy_allow_deny_whitelist(tmp_path):
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager, workspace=str(tmp_path))
        policy = manager.set_member_policy(
            group.id, "s_a", allow=["read_file", "list_files"], deny=["run_command"],
        )
        assert sorted(policy["allow"]) == ["list_files", "read_file"]
        assert policy["deny"] == ["run_command"]
        # 重复保存是合并，不是覆盖。
        policy2 = manager.set_member_policy(
            group.id, "s_a", allow=["search_files"],
        )
        assert sorted(policy2["allow"]) == ["list_files", "read_file", "search_files"]
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_member_policy_expiry_is_stored(tmp_path):
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager, workspace=str(tmp_path))
        policy = manager.set_member_policy(
            group.id, "s_a", permissions={"write": True}, expires_at="2026-12-31T00:00:00Z",
        )
        assert policy["expires_at"] == "2026-12-31T00:00:00Z"
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_group_detail_exposes_policy_and_intents(tmp_path):
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager, workspace=str(tmp_path))
        manager.set_member_policy(group.id, "s_a", permissions={"write": True})
        manager.set_member_intents(group.id, {"s_a": "负责代码审查", "s_b": "负责修复"})

        detail = manager.group_detail(group.id)
        member_a = next(m for m in detail["members"] if m["session_id"] == "s_a")
        assert member_a["tool_policy"]["permissions"]["write"] is True
        assert member_a["member_intent"] == "负责代码审查"
        assert detail["members"][2]["member_intent"] == "负责修复"
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_member_intents_reject_non_member(tmp_path):
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager, workspace=str(tmp_path))
        with pytest.raises(ValueError, match="成员"):
            manager.set_member_intents(group.id, {"s_unknown": "x"})
    finally:
        await manager.shutdown()


# ---- 3/4. 权限放大只在群组内生效（不写回会话） ------------------------

def test_effective_session_widens_within_group_only():
    """build_agent 用群组策略构造临时会话视图：不改原会话对象。"""
    from agent_workbench.domain.entities import Session
    from agent_workbench.runtime.agent_builder import _effective_session
    from agent_workbench.tools.context import SessionDeps

    session = Session(
        id="s1", name="s1", model_config_id="m1", model_snapshot={},
        workspace_path="/tmp/ws",
        permissions={"read": True, "write": False, "terminal": False, "dangerous": False},
        tool_policy={},
    )
    deps = SessionDeps(
        session_id="s1", session_name="s1", workspace_root=None,
        permissions=session.permissions, attachments_dir="",
        group_tool_policy={
            "permissions": {"write": True, "dangerous": True},
            "allow": ["read_file"], "deny": [],
        },
    )
    effective = _effective_session(session, deps)
    assert effective.permissions["write"] is True
    assert effective.permissions["dangerous"] is True
    assert effective.permissions["read"] is True
    assert effective.tool_policy["allow"] == ["read_file"]
    # 原会话对象不被修改。
    assert session.permissions["write"] is False
    assert session.tool_policy == {}


@pytest.mark.asyncio
async def test_effective_permissions_do_not_leak_to_session(tmp_path):
    """群组范围内的放大权限不写回会话表：成员离开群组后仍是原权限。"""
    repo = _repo(tmp_path)
    _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        group = await _make_group(repo, manager, workspace=str(tmp_path))
        manager.set_member_policy(group.id, "s_a", permissions={"write": True, "dangerous": True})

        session = repo.sessions.get("s_a")
        assert session.permissions == {
            "read": True, "write": False, "terminal": False, "dangerous": False,
        }
        # 会话自己的 tool_policy 没有被群组策略污染。
        assert session.tool_policy == {}
    finally:
        await manager.shutdown()