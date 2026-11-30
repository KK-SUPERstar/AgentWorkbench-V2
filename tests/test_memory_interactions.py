"""长期记忆 M2 交互测试：真实 AppService + 真实 Qt 控件。

覆盖 Composer 记忆状态控件、授权落库、删除会话三选一、继承预显与 lineage、
拓扑详情记忆入口定位、自动记录可见性。Mock 仅限对话框边界（GrantDialog 桩），
服务层、仓储与控件本身均为真实实现。
"""

from __future__ import annotations

import hashlib
import pathlib

import pytest
from PySide6.QtWidgets import QApplication, QComboBox, QPushButton

from agent_workbench.application.service import AppService
from agent_workbench.domain.entities import ModelConfig
from agent_workbench.ui.bridge import UiBridge
from agent_workbench.ui.components import Composer
from agent_workbench.ui.main_window_v2 import MainWindowV2
from agent_workbench.ui.memory_center import GrantDialog, InheritDialog
from agent_workbench.utils.ids import new_id


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _api_model(service: AppService) -> ModelConfig:
    return service.save_model(
        ModelConfig("", "Test", "custom", "http://127.0.0.1:0/v1", "local"),
        api_key="local-test",
    )


def _seed_entry(service: AppService, space_id: str, title: str, content: str,
                *, contributed: str | None = None, kind: str = "note") -> dict:
    digest = hashlib.sha1(content.strip().encode("utf-8")).hexdigest()
    return service.repo.memory.entries.create({
        "id": new_id("ment"),
        "space_id": space_id,
        "kind": kind,
        "title": title,
        "content": content,
        "source": "user",
        "contributed_session_id": contributed,
        "content_hash": digest,
        "lineage_id": None,
    })


def _snapshot(service: AppService, session) -> dict:
    """Mirror MainWindowV2._memory_context_for (window-layer injection contract)."""
    sid = session.id
    settings = service.memory_settings()
    space = service.ensure_memory_space("session", owner_id=sid)
    entries = service.list_memory_entries(space["id"], include_deleted=False)
    grants = [
        g for g in service.list_memory_grants(session_id=sid, include_revoked=False)
        if g["permission"] == "read"
    ]
    last = max((str(e.get("updated_at") or "") for e in entries), default="")
    return {
        "session_id": sid,
        "space_id": space["id"],
        "space_kind": "session",
        "space_name": session.name,
        "auto_record": bool(settings.get("auto_record", True)),
        "authorized": service.memory_authorized(sid),
        "grants": grants,
        "entry_count": len(entries),
        "last_updated": last,
    }


class _StubGrantDialog:
    """Dialog-boundary stub: avoids a modal popup while keeping the real
    window-layer service call path (``grant_memory_access``) intact."""

    def __init__(self, service, parent=None, preset_session_id=None, preset_space_id=None):
        self.mode = QComboBox()
        for mode in ("once", "timed", "persistent"):
            self.mode.addItem(mode, mode)
        self._values = {
            "session_id": preset_session_id,
            "space_id": preset_space_id,
            "permission": "read",
            "mode": "persistent",
            "ttl_seconds": None,
            "reason": "test stub",
        }

    def exec(self) -> bool:
        return True

    def values(self) -> dict:
        return dict(self._values)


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


async def _two_sessions(service: AppService) -> dict:
    model = _api_model(service)
    s1 = service.create_session(name="Alpha", model_config_id=model.id)
    s2 = service.create_session(name="Bravo", model_config_id=model.id)
    return {"s1": s1, "s2": s2, "model": model}


# ---------------------------------------------------------------------------
# 1. Composer 未授权 / 授权文案
# ---------------------------------------------------------------------------


async def test_composer_unauthorized_then_authorized_text(env: AppService):
    sessions = await _two_sessions(env)
    s1 = sessions["s1"]

    composer = Composer()
    composer.set_memory_context(**_snapshot(env, s1))

    assert composer.memory_context()["authorized"] is False
    assert composer.memory_status_text() == (
        "正在记录记忆，历史记忆读取未授权"
    )
    assert "未授权" in composer.memory_btn.text()

    space = env.ensure_memory_space("session", owner_id=s1.id)
    env.grant_memory_access(s1.id, space["id"], "read", "persistent")
    composer.set_memory_context(**_snapshot(env, s1))

    assert composer.memory_context()["authorized"] is True
    status = composer.memory_status_text()
    assert "持续" in status or "persistent" in status
    assert "已授权" in composer.memory_btn.text()
    composer.close()


# ---------------------------------------------------------------------------
# 2. 面板授权动作 → 服务落库、authorized 变真、芯片刷新
# ---------------------------------------------------------------------------


async def test_grant_action_persists_and_refreshes_chip(env: AppService, monkeypatch):
    sessions = await _two_sessions(env)
    s1 = sessions["s1"]
    monkeypatch.setattr("agent_workbench.ui.memory_center.GrantDialog", _StubGrantDialog)

    window = MainWindowV2(env, UiBridge(env.event_bus))
    window.show()
    QApplication.processEvents()

    composer = window.workbench.composer
    assert composer.memory_context()["authorized"] is False

    space = env.ensure_memory_space("session", owner_id=s1.id)
    window._on_memory_grant_requested(s1.id, space["id"], "persistent")
    QApplication.processEvents()

    assert env.memory_authorized(s1.id) is True
    grants = [
        g for g in env.list_memory_grants(session_id=s1.id)
        if g["space_id"] == space["id"] and g["permission"] == "read"
    ]
    assert len(grants) == 1
    assert grants[0]["mode"] == "persistent"

    ctx = composer.memory_context()
    assert ctx["authorized"] is True
    assert "已授权" in composer.memory_btn.text()
    window.hide()


# ---------------------------------------------------------------------------
# 2b. 真实 GrantDialog：真实对话框实例 + 真实窗口槽 + 真实服务落库
#     （仅模态事件循环 exec 被替身；对话框类、控件、校验、取值与服务层均为真实）
# ---------------------------------------------------------------------------


async def test_real_grant_dialog_persists_grant(env: AppService, monkeypatch):
    sessions = await _two_sessions(env)
    s1 = sessions["s1"]
    space = env.ensure_memory_space("session", owner_id=s1.id)

    # 替身仅限模态阻塞：真实 GrantDialog 仍被窗口槽构造、预选并读取取值。
    monkeypatch.setattr(GrantDialog, "exec", lambda self: True)

    window = MainWindowV2(env, UiBridge(env.event_bus))
    window.show()
    QApplication.processEvents()

    composer = window.workbench.composer
    assert composer.memory_context()["authorized"] is False

    window._on_memory_grant_requested(s1.id, space["id"], "persistent")
    QApplication.processEvents()

    assert env.memory_authorized(s1.id) is True
    grants = [
        g for g in env.list_memory_grants(session_id=s1.id)
        if g["space_id"] == space["id"] and g["permission"] == "read"
    ]
    assert len(grants) == 1
    assert grants[0]["mode"] == "persistent"

    ctx = composer.memory_context()
    assert ctx["authorized"] is True
    assert "已授权" in composer.memory_btn.text()
    window.hide()


# ---------------------------------------------------------------------------
# 3. 删除会话三选一：keep / purge_session_only / purge_all
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("memory_mode", ["keep", "purge_session_only", "purge_all"])
async def test_delete_session_memory_modes(env: AppService, memory_mode: str):
    sessions = await _two_sessions(env)
    s1, s2 = sessions["s1"], sessions["s2"]

    s1_space = env.ensure_memory_space("session", owner_id=s1.id)
    project = env.ensure_memory_space("project")
    _seed_entry(env, s1_space["id"], "会话专属条目", "会话私有内容", contributed=s1.id)
    _seed_entry(env, project["id"], "项目共享条目", "项目共享内容", contributed=s1.id)
    env.grant_memory_access(s1.id, project["id"], "read", "persistent")

    await env.delete_session(s1.id, memory_mode=memory_mode)

    assert env.get_session(s1.id) is None
    assert env.get_session(s2.id) is not None

    session_entries = env.list_memory_entries(s1_space["id"], include_deleted=True)
    project_entries = env.list_memory_entries(project["id"], include_deleted=True)
    assert any("项目共享条目" in (e["title"] or "") for e in project_entries)

    space = env.get_memory_space(s1_space["id"])
    if memory_mode == "keep":
        assert any("会话专属条目" in (e["title"] or "") for e in session_entries)
        assert space is not None and space["status"] == "active"
    else:
        assert not any("会话专属条目" in (e["title"] or "") for e in session_entries)
        session_grants = env.list_memory_grants(session_id=s1.id, include_revoked=True)
        assert session_grants == []
        if memory_mode == "purge_session_only":
            assert space is not None and space["status"] == "active"
        else:
            assert space is not None and space["status"] == "archived"


# ---------------------------------------------------------------------------
# 4. 继承预显：3 条含 1 条同内容 → 写入 2 跳过 1；提交后 lineage 存在
# ---------------------------------------------------------------------------


async def test_inherit_preview_and_lineage(env: AppService):
    sessions = await _two_sessions(env)
    s1, s2 = sessions["s1"], sessions["s2"]
    src = env.ensure_memory_space("session", owner_id=s1.id)
    dst = env.ensure_memory_space("session", owner_id=s2.id)

    e_a = _seed_entry(env, src["id"], "条目 A", "alpha 内容", contributed=s1.id)
    e_b = _seed_entry(env, src["id"], "条目 B", "beta 内容", contributed=s1.id)
    dup_content = "与目标重复的相同内容"
    e_c = _seed_entry(env, src["id"], "条目 C", dup_content, contributed=s1.id)
    _seed_entry(env, dst["id"], "目标原有", dup_content, contributed=s2.id)

    dialog = InheritDialog(env, src, [e_a["id"], e_b["id"], e_c["id"]])
    merge_idx = dialog.mode.findData("merge")
    dialog.mode.setCurrentIndex(merge_idx)
    QApplication.processEvents()

    preview = dialog.preview.text()
    assert "3" in preview and "1" in preview
    assert "跳过" in preview or "skip" in preview.lower()

    assert dialog._selected_ids() == [e_a["id"], e_b["id"], e_c["id"]]

    result = await env.inherit_memory_entries(
        src["id"], dst["id"],
        entry_ids=dialog._selected_ids(), mode="merge", actor_session=s1.id,
    )
    assert result["copied"] == 2
    assert result["skipped"] == 1

    dst_entries = env.list_memory_entries(dst["id"], include_deleted=False)
    assert len(dst_entries) == 3  # 原有 1 + 新增 2
    new_entries = [e for e in dst_entries if e["lineage_id"]]
    assert len(new_entries) == 2
    assert {e["lineage_id"] for e in new_entries} == {e_a["id"], e_b["id"]}
    dialog.close()


# ---------------------------------------------------------------------------
# 5. 拓扑详情记忆入口：存在、点击定位到记忆中心对应空间
# ---------------------------------------------------------------------------


async def test_topology_memory_entry_locates_center(env: AppService):
    sessions = await _two_sessions(env)
    s1 = sessions["s1"]
    s1_space = env.ensure_memory_space("session", owner_id=s1.id)
    project = env.ensure_memory_space("project")
    wg = env.ensure_memory_space("workgroup", owner_id="wg-m2", name="M2 工作组")
    env.add_workgroup_member(wg["id"], s1.id)
    env.grant_memory_access(s1.id, wg["id"], "read", "persistent")
    _seed_entry(env, project["id"], "项目共享", "内容", contributed=s1.id)
    _seed_entry(env, wg["id"], "工作组条目", "内容", contributed=s1.id)

    window = MainWindowV2(env, UiBridge(env.event_bus))
    window.show()
    QApplication.processEvents()

    received: list[tuple[str, str]] = []
    window.topology.memory_space_requested.connect(
        lambda sid, kind: received.append((sid, kind))
    )
    window.topology._render_memory_panel(s1)

    rows = [
        window.topology.memory_rows.itemAt(i).widget()
        for i in range(window.topology.memory_rows.count())
    ]
    buttons = []
    for w in rows:
        if w is not None and w.findChildren(QPushButton):
            buttons.append(w.findChildren(QPushButton)[0])
    assert len(buttons) >= 3  # session + workgroup + project

    buttons[0].click()
    assert received[0] == (s1_space["id"], "session")

    # 工作组行按钮：按顺序第二行（session 之后）
    buttons[1].click()
    assert received[1] == (wg["id"], "workgroup")

    window.open_memory_center(space_id=s1_space["id"], kind="session")
    QApplication.processEvents()
    assert window.memory_page.tabs.currentIndex() == 0
    assert window.memory_page.session_panel._space_id == s1_space["id"]
    window.hide()


# ---------------------------------------------------------------------------
# 6. 自动记录可见性：record_turn_memory 后面板显示条目数 / 最近更新
# ---------------------------------------------------------------------------


async def test_auto_record_visible_in_composer(env: AppService):
    sessions = await _two_sessions(env)
    s1 = sessions["s1"]

    await env.record_turn_memory(
        session_id=s1.id, turn_id="turn-m2-1",
        user_text="帮我整理一下本周进度", assistant_text="已整理：三条待办已归档。",
        tool_names=["read"],
    )

    window = MainWindowV2(env, UiBridge(env.event_bus))
    window.show()
    QApplication.processEvents()
    window._load_context(env.get_session(s1.id))

    ctx = window.workbench.composer.memory_context()
    assert ctx["entry_count"] == 1
    assert ctx["last_updated"] not in ("", "—")
    entries = env.list_memory_entries(s1.id)
    assert len(entries) == 1
    assert entries[0]["kind"] == "turn_summary"
    window.hide()
