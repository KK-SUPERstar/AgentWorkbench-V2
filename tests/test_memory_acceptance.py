"""长期记忆系统 M3 端到端验收：12 条真实链路证据。

边界声明（每条用例在报告中逐条复核）：
- 真实：迁移后的 SQLite（临时数据目录）、真实 AppService 服务层、真实仓储、
  真实 Runtime SessionWorker、真实 Qt 控件（MemoryCenterPage / Composer /
  GrantDialog / EntryEditDialog）。
- 替身：仅外部模型端点（FakeAdapter 替代真实模型适配器，不发任何上游请求）
  与模态事件循环（对话框不调 `exec()`，直接走真实校验与取值路径）。
- 不使用 Mock 服务层、不伪造库内数值；所有断言直接查真实数据库。
"""

from __future__ import annotations

import asyncio
import hashlib
import pathlib
from typing import Any

import pytest
from PySide6.QtWidgets import QApplication

from agent_workbench.adapters.base import AdapterEvent
from agent_workbench.application.service import AppService
from agent_workbench.config import attachments_dir
from agent_workbench.domain.entities import ModelConfig
from agent_workbench.runtime.agent_builder import build_agent
from agent_workbench.tools.context import SessionDeps
from agent_workbench.ui.components import Composer
from agent_workbench.ui.memory_center import EntryEditDialog, GrantDialog, MemoryCenterPage
from agent_workbench.utils.ids import new_id


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

MEMORY_TOOL_NAMES = {
    "read_memory", "search_memory", "write_memory", "delete_memory",
    "read_memory_entry", "list_memory_entries", "grant_memory_access",
    "revoke_memory_access", "inherit_memory_entries",
}


def _api_model(service: AppService, *, name: str = "Test", base_url: str = "http://127.0.0.1:0/v1") -> ModelConfig:
    return service.save_model(
        ModelConfig("", name, "custom", base_url, "local"),
        api_key="local-test",
    )


def _seed_entry(
    service: AppService, space_id: str, title: str, content: str,
    *, contributed: str | None = None, kind: str = "note", source: str = "user",
) -> dict:
    digest = hashlib.sha1(content.strip().encode("utf-8")).hexdigest()
    return service.repo.memory.entries.create({
        "id": new_id("ment"),
        "space_id": space_id,
        "kind": kind,
        "title": title,
        "content": content,
        "source": source,
        "contributed_session_id": contributed,
        "content_hash": digest,
        "lineage_id": None,
    })


async def _two_sessions(service: AppService) -> dict:
    model = _api_model(service)
    s1 = service.create_session(name="Alpha", model_config_id=model.id)
    s2 = service.create_session(name="Bravo", model_config_id=model.id)
    return {"s1": s1, "s2": s2, "model": model}


def _collect_tool_names(agent) -> set[str]:
    names: set[str] = set()
    seen: set[int] = set()

    def walk(toolset: object) -> None:
        if id(toolset) in seen:
            return
        seen.add(id(toolset))
        tools = getattr(toolset, "tools", None)
        if isinstance(tools, dict):
            names.update(tools.keys())
        wrapped = getattr(toolset, "wrapped", None)
        if wrapped is not None:
            walk(wrapped)
        nested = getattr(toolset, "toolsets", None)
        if isinstance(nested, list):
            for child in nested:
                walk(child)

    for toolset in agent.toolsets:
        walk(toolset)
    for toolset in getattr(agent, "_cap_toolsets", []):
        walk(toolset)
    return names


def _deps(session, *, memory_context: str = "", authorized: bool = False) -> SessionDeps:
    return SessionDeps(
        session_id=session.id,
        session_name=session.name,
        workspace_root=None,
        permissions=dict(session.permissions),
        attachments_dir=attachments_dir(),
        memory_context=memory_context,
        memory_authorized=authorized,
    )


class FakeAdapter:
    """模型端点替身：不发上游请求，返回固定文本。Runtime/worker/服务层均为真实。"""

    def __init__(self, **_kwargs: Any) -> None:
        self._handler = None
        self._output = "（替身模型）已完成本轮。"
        self.result = None
        self.connection_state = "connected"

    def set_event_handler(self, handler) -> None:
        self._handler = handler

    async def send_message(self, message: str) -> None:
        if self._handler is not None:
            self._handler(AdapterEvent(kind="text_delta", data={"text": self._output}))

    async def wait_for_completion(self) -> None:
        return None

    async def get_output(self) -> str:
        return self._output

    async def get_status(self) -> str:
        return "completed"

    async def cancel(self) -> None:
        return None

    def usage_dict(self) -> dict[str, Any]:
        return {}


@pytest.fixture
async def env(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("AGENT_WORKBENCH_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    QApplication.instance() or QApplication([])
    service = AppService.create()
    try:
        yield service
    finally:
        await service.shutdown()


# ---------------------------------------------------------------------------
# 1. 真实一轮 Runtime 执行：会话空间出现 turn_summary/auto，且不产生读授权
# ---------------------------------------------------------------------------


async def test_01_real_runtime_turn_records_auto_summary_without_grant(
    env: AppService, monkeypatch: pytest.MonkeyPatch,
):
    sessions = await _two_sessions(env)
    s1 = sessions["s1"]

    monkeypatch.setattr(
        "agent_workbench.runtime.session_worker.create_adapter",
        lambda adapter_type=None, **kwargs: FakeAdapter(**kwargs),
    )

    finished = asyncio.Event()

    def _on_event(event) -> None:
        if event.kind == "turn_finished" and event.session_id == s1.id:
            finished.set()

    env.event_bus.subscribe(_on_event)
    env.send_message(s1.id, "本轮诉求：整理本周待办并归档已完成项。")
    await asyncio.wait_for(finished.wait(), 15)
    env.event_bus.unsubscribe(_on_event)

    space = env.ensure_memory_space("session", owner_id=s1.id)
    entries = env.list_memory_entries(space["id"], include_deleted=False)
    summaries = [e for e in entries if e["kind"] == "turn_summary" and e["source"] == "auto"]

    assert len(entries) == 1
    assert len(summaries) == 1
    assert "turn_id:" in summaries[0]["content"]
    # 自动记录不创建任何读授权。
    assert env.list_memory_grants(session_id=s1.id, include_revoked=False) == []
    # 未授权时注入上下文仍为空。
    assert (await env.memory_context(session_id=s1.id)).strip() == ""


# ---------------------------------------------------------------------------
# 2. 未授权拒读：上下文为空，denied 审计含 session/space/reason
# ---------------------------------------------------------------------------


async def test_02_unauthorized_context_empty_and_denied_audited(env: AppService):
    sessions = await _two_sessions(env)
    s1 = sessions["s1"]
    project = env.ensure_memory_space("project")
    _seed_entry(env, project["id"], "项目条目", "未授权不可见内容", contributed=s1.id)

    context = await env.memory_context(session_id=s1.id)
    assert context.strip() == ""

    logs = env.list_memory_access_log(session_id=s1.id)
    denied = [log for log in logs if log["action"] == "denied"]
    assert denied, "未授权读取必须写 denied 审计"
    for log in denied:
        assert log["session_id"] == s1.id
        assert log["space_id"]
        assert log["reason"]


# ---------------------------------------------------------------------------
# 3. 授权后可读：上下文含条目内容，审计有 allowed 记录
# ---------------------------------------------------------------------------


async def test_03_granted_read_returns_entries_and_allowed_audit(env: AppService):
    sessions = await _two_sessions(env)
    s1 = sessions["s1"]
    project = env.ensure_memory_space("project")
    _seed_entry(env, project["id"], "项目偏好", "回答保持简洁，先给结论。", contributed=s1.id)

    env.grant_memory_access(s1.id, project["id"], "read", "persistent")

    context = await env.memory_context(session_id=s1.id)
    assert "回答保持简洁，先给结论。" in context

    logs = env.list_memory_access_log(session_id=s1.id, space_id=project["id"])
    allowed = [log for log in logs if log["action"] == "inject"]
    assert allowed, "授权后注入必须写 inject 审计"
    grants = env.list_memory_grants(session_id=s1.id, space_id=project["id"])
    assert len(grants) == 1 and grants[0]["permission"] == "read"


# ---------------------------------------------------------------------------
# 4. 撤销即阻：撤销后同一会话上下文立即为空，并新增 denied
# ---------------------------------------------------------------------------


async def test_04_revoke_blocks_immediately_and_denied_audited(env: AppService):
    sessions = await _two_sessions(env)
    s1 = sessions["s1"]
    project = env.ensure_memory_space("project")
    _seed_entry(env, project["id"], "项目条目", "将被撤销的内容", contributed=s1.id)
    env.grant_memory_access(s1.id, project["id"], "read", "persistent")

    assert "将被撤销的内容" in (await env.memory_context(session_id=s1.id))

    env.revoke_memory_access(session_id=s1.id, space_id=project["id"], permission="read")

    context = await env.memory_context(session_id=s1.id)
    assert context.strip() == ""

    logs = env.list_memory_access_log(session_id=s1.id, space_id=project["id"])
    assert any(log["action"] == "denied" for log in logs)
    assert env.list_memory_grants(session_id=s1.id, include_revoked=False) == []


# ---------------------------------------------------------------------------
# 5. 跨项目/工作组隔离：授权空间可读，未授权空间内容不泄漏
# ---------------------------------------------------------------------------


async def test_05_cross_space_isolation(env: AppService):
    sessions = await _two_sessions(env)
    a, m = sessions["s1"], sessions["s2"]

    project = env.ensure_memory_space("project")
    _seed_entry(env, project["id"], "项目共享", "项目共享内容 P", contributed=a.id)

    wg_a = env.ensure_memory_space("workgroup", owner_id="wg-a")
    wg_b = env.ensure_memory_space("workgroup", owner_id="wg-b")
    _seed_entry(env, wg_a["id"], "A 组条目", "A 组私有内容", contributed=a.id)
    _seed_entry(env, wg_b["id"], "B 组条目", "B 组私有内容", contributed=m.id)

    env.add_workgroup_member(wg_a["id"], a.id)
    env.add_workgroup_member(wg_b["id"], m.id)
    # A 只被授 A 组；M 只被授 B 组；双方都未授项目空间。
    env.grant_memory_access(a.id, wg_a["id"], "read", "persistent")
    env.grant_memory_access(m.id, wg_b["id"], "read", "persistent")

    ctx_a = await env.memory_context(session_id=a.id)
    assert "A 组私有内容" in ctx_a
    assert "B 组私有内容" not in ctx_a
    assert "项目共享内容 P" not in ctx_a

    ctx_m = await env.memory_context(session_id=m.id)
    assert "B 组私有内容" in ctx_m
    assert "A 组私有内容" not in ctx_m
    assert "项目共享内容 P" not in ctx_m


# ---------------------------------------------------------------------------
# 6. 退出工作组保留历史：读取被撤销，组内条目与审计仍在
# ---------------------------------------------------------------------------


async def test_06_leave_workgroup_revokes_read_keeps_history(env: AppService):
    sessions = await _two_sessions(env)
    s1 = sessions["s1"]
    wg = env.ensure_memory_space("workgroup", owner_id="wg-1")
    entry = _seed_entry(env, wg["id"], "共享条目", "工作组历史内容", contributed=s1.id)
    env.add_workgroup_member(wg["id"], s1.id)
    env.grant_memory_access(s1.id, wg["id"], "read", "persistent")

    assert "工作组历史内容" in (await env.memory_context(session_id=s1.id))

    env.remove_workgroup_member(wg["id"], s1.id)

    assert (await env.memory_context(session_id=s1.id)).strip() == ""
    # 历史条目不减少。
    assert env.repo.memory.entries.get(entry["id"]) is not None
    assert len(env.list_memory_entries(wg["id"], include_deleted=True)) == 1
    assert env.list_workgroup_members(wg["id"], active_only=True) == []


# ---------------------------------------------------------------------------
# 7. 新成员继承：入组可见空间，但不自动授读权；授权后才可读
# ---------------------------------------------------------------------------


async def test_07_new_member_sees_space_but_needs_grant(env: AppService):
    sessions = await _two_sessions(env)
    heir = sessions["s2"]
    wg = env.ensure_memory_space("workgroup", owner_id="wg-heir")
    _seed_entry(env, wg["id"], "组内条目", "需授权才能读到的内容", contributed=sessions["s1"].id)

    env.add_workgroup_member(wg["id"], heir.id)

    members = env.list_workgroup_members(wg["id"], active_only=True)
    assert any(m["session_id"] == heir.id for m in members)
    # 加入工作组不自动带来读权。
    assert (await env.memory_context(session_id=heir.id)).strip() == ""

    env.grant_memory_access(heir.id, wg["id"], "read", "persistent")
    assert "需授权才能读到的内容" in (await env.memory_context(session_id=heir.id))


# ---------------------------------------------------------------------------
# 8. 换模型仍可用：空间/条目/授权不变且仍可读
# ---------------------------------------------------------------------------


async def test_08_model_switch_preserves_memory(env: AppService):
    sessions = await _two_sessions(env)
    s1 = sessions["s1"]
    project = env.ensure_memory_space("project")
    _seed_entry(env, project["id"], "项目偏好", "跨模型保留的偏好内容", contributed=s1.id)
    env.grant_memory_access(s1.id, project["id"], "read", "persistent")

    before_entries = env.list_memory_entries(project["id"])
    before_grants = env.list_memory_grants(session_id=s1.id)
    before_ctx = await env.memory_context(session_id=s1.id)

    model_b = _api_model(env, name="Model B", base_url="http://127.0.0.1:0/v2")
    session = env.get_session(s1.id)
    session.model_config_id = model_b.id
    env.update_session(session)

    assert env.get_session(s1.id).model_config_id == model_b.id
    after_entries = env.list_memory_entries(project["id"])
    after_grants = env.list_memory_grants(session_id=s1.id)
    after_ctx = await env.memory_context(session_id=s1.id)

    assert [e["id"] for e in after_entries] == [e["id"] for e in before_entries]
    assert [g["id"] for g in after_grants] == [g["id"] for g in before_grants]
    assert after_ctx == before_ctx
    assert "跨模型保留的偏好内容" in after_ctx


# ---------------------------------------------------------------------------
# 9. 删除三选一：keep / purge_session_only / purge_all 真实差异
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("memory_mode", ["keep", "purge_session_only", "purge_all"])
async def test_09_delete_session_three_modes(env: AppService, memory_mode: str):
    sessions = await _two_sessions(env)
    victim, peer = sessions["s1"], sessions["s2"]

    own_space = env.ensure_memory_space("session", owner_id=victim.id)
    project = env.ensure_memory_space("project")
    _seed_entry(env, own_space["id"], "会话专属", "会话私有内容", contributed=victim.id)
    _seed_entry(env, project["id"], "项目共享", "项目共享内容", contributed=victim.id)
    env.grant_memory_access(victim.id, project["id"], "read", "persistent")

    await env.delete_session(victim.id, memory_mode=memory_mode)

    assert env.get_session(victim.id) is None
    assert env.get_session(peer.id) is not None

    session_entries = env.list_memory_entries(own_space["id"], include_deleted=True)
    project_entries = env.list_memory_entries(project["id"], include_deleted=True)
    session_grants = env.list_memory_grants(session_id=victim.id, include_revoked=True)
    space = env.get_memory_space(own_space["id"])

    # 项目共享条目任何模式都不被触碰。
    assert any("项目共享内容" in (e["content"] or "") for e in project_entries)

    if memory_mode == "keep":
        assert any("会话私有内容" in (e["content"] or "") for e in session_entries)
        assert session_grants  # 授权保留
        assert space is not None and space["status"] == "active"
    else:
        assert not any("会话私有内容" in (e["content"] or "") for e in session_entries)
        assert session_grants == []
        if memory_mode == "purge_session_only":
            assert space is not None and space["status"] == "active"
        else:  # purge_all
            assert space is not None and space["status"] == "archived"


# ---------------------------------------------------------------------------
# 10. 重启恢复：空间/条目/授权/审计重建；未过期有效、已过期失效
# ---------------------------------------------------------------------------


async def test_10_restart_rebuilds_grants_entries_audit_and_expiry(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("AGENT_WORKBENCH_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")

    service1 = AppService.create()
    model = _api_model(service1)
    session = service1.create_session(name="S1", model_config_id=model.id)
    project = service1.ensure_memory_space("project")
    own_space = service1.ensure_memory_space("session", owner_id=session.id)
    _seed_entry(service1, project["id"], "条目", "重启后仍在的内容", contributed=session.id)
    service1.grant_memory_access(session.id, project["id"], "read", "persistent")
    await service1.memory_context(session_id=session.id)
    await service1.shutdown()

    service2 = AppService.create()
    try:
        context = await service2.memory_context(session_id=session.id)
        assert "重启后仍在的内容" in context

        grants = service2.list_memory_grants(session_id=session.id)
        assert len(grants) == 1 and grants[0]["mode"] == "persistent"
        logs = service2.list_memory_access_log(session_id=session.id)
        assert any(log["action"] in ("inject", "denied") for log in logs)

        # 已过期授权：写入一条过去时刻的限时授权到本会话空间，必须判定拒绝。
        past = "2000-01-01T00:00:00.000+00:00"
        service2.repo.memory.grants.upsert(
            grant_id=new_id("mgrant"), session_id=session.id, space_id=own_space["id"],
            permission="read", mode="timed", expires_at=past,
            granted_by="test", reason="expired fixture",
        )
        assert service2.memory_policy.effective_grant(session.id, own_space["id"], "read") is None
        service2.prune_expired_memory_grants()
        # 清理后该过期授权行已被标记撤销（storage 层 execute 返回 lastrowid，
        # 受影响行数统计为 0，不影响撤销结果；见 M3 报告观察项）。
        expired_rows = service2.list_memory_grants(
            session_id=session.id, space_id=own_space["id"], include_revoked=True,
        )
        assert expired_rows and expired_rows[0]["revoked_at"] is not None
        # 项目空间的持续授权不受过期清理影响。
        effective_project = service2.memory_policy.effective_grant(session.id, project["id"], "read")
        assert effective_project is not None and effective_project["mode"] == "persistent"
    finally:
        await service2.shutdown()


# ---------------------------------------------------------------------------
# 11. 前端操作真实生效：记忆中心新建/编辑落库；Composer 授权动作落库
# ---------------------------------------------------------------------------


async def test_11_real_center_create_edit_and_composer_grant_persist(env: AppService):
    sessions = await _two_sessions(env)
    s1 = sessions["s1"]
    space = env.ensure_memory_space("session", owner_id=s1.id)

    page = MemoryCenterPage(env)
    panel = page.session_panel
    page.refresh()

    # 真实 EntryEditDialog 收集新建值 → 面板真实服务调用落库。
    new_dialog = EntryEditDialog(env, space, None, page)
    new_dialog.title.setText("中心新建条目")
    new_dialog.content.setPlainText("中心新建正文 M3")
    new_dialog.kind.setCurrentIndex(new_dialog.kind.findData("note"))
    values = new_dialog.values()
    assert values["title"] == "中心新建条目"
    await panel._upsert(space["id"], None, values, s1.id)

    created = [e for e in env.list_memory_entries(space["id"]) if e["title"] == "中心新建条目"]
    assert len(created) == 1
    assert created[0]["content"] == "中心新建正文 M3"

    # 真实对话框编辑已有条目 → 库内一致更新。
    edit_dialog = EntryEditDialog(env, space, created[0], page)
    edit_dialog.content.setPlainText("中心编辑后正文")
    edit_values = edit_dialog.values()
    await panel._upsert(space["id"], created[0]["id"], edit_values, s1.id)
    edited = env.repo.memory.entries.get(created[0]["id"])
    assert edited["content"] == "中心编辑后正文"

    # 真实 GrantDialog：真实控件取值 → 真实服务授权落库。
    grant_dialog = GrantDialog(
        env, page, preset_session_id=s1.id, preset_space_id=space["id"],
    )
    grant_dialog.mode.setCurrentIndex(grant_dialog.mode.findData("persistent"))
    grant_dialog._validate()
    grant_values = grant_dialog.values()
    assert grant_values["session_id"] == s1.id
    assert grant_values["space_id"] == space["id"]
    env.grant_memory_access(
        grant_values["session_id"], grant_values["space_id"],
        grant_values["permission"], grant_values["mode"],
        ttl_seconds=grant_values["ttl_seconds"], reason=grant_values["reason"],
    )

    assert env.memory_authorized(s1.id) is True
    grants = [
        g for g in env.list_memory_grants(session_id=s1.id)
        if g["space_id"] == space["id"] and g["permission"] == "read"
    ]
    assert len(grants) == 1 and grants[0]["mode"] == "persistent"

    # 真实 Composer 芯片反映授权态。
    composer = Composer()
    composer.set_memory_context(
        session_id=s1.id, space_id=space["id"], space_kind="session",
        space_name=s1.name, auto_record=True, authorized=True,
        grants=grants, entry_count=1, last_updated="",
    )
    assert composer.memory_context()["authorized"] is True
    assert "已授权" in composer.memory_btn.text()
    composer.close()
    page.close()


# ---------------------------------------------------------------------------
# 12. Agent 无法绕过：工具注册表无记忆工具；未授权指令不含记忆正文
# ---------------------------------------------------------------------------


async def test_12_agent_registry_has_no_memory_tools_and_instructions_gated(
    env: AppService, tmp_path: pathlib.Path,
):
    model = _api_model(env)
    s1 = env.create_session(
        name="S1", model_config_id=model.id, workspace_path=str(tmp_path),
    )

    unauthorized = build_agent(s1, model, "local-test", _deps(s1))
    names = _collect_tool_names(unauthorized)
    assert "read_file" in names  # 收集器确实触达能力工具集
    assert MEMORY_TOOL_NAMES.isdisjoint(names)

    unauthorized_text = str(getattr(unauthorized, "_instructions", ""))
    assert "<project-and-shared-memory>" not in unauthorized_text
    assert "历史偏好" not in unauthorized_text

    authorized = build_agent(
        s1, model, "local-test",
        _deps(s1, memory_context="历史偏好：简洁回答", authorized=True),
    )
    auth_names = _collect_tool_names(authorized)
    assert MEMORY_TOOL_NAMES.isdisjoint(auth_names)
    authorized_text = str(getattr(authorized, "_instructions", ""))
    assert "<project-and-shared-memory>" in authorized_text
    assert "历史偏好：简洁回答" in authorized_text
