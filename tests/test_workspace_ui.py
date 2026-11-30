"""UI wiring for the lazily-chosen project workspace.

Real AppService (tmp_path + AGENT_WORKBENCH_DATA_DIR) and real Qt widgets;
only QFileDialog / QMessageBox are mocked at the window boundary. Service
calls go through the real AppService / SQLite path.
"""

from __future__ import annotations

from unittest.mock import Mock, patch

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from agent_workbench.application.service import AppService
from agent_workbench.domain.entities import ModelConfig
from agent_workbench.runtime.events import EventBus
from agent_workbench.ui.bridge import UiBridge
from agent_workbench.ui.components import Composer
from agent_workbench.ui.dialogs_v2 import NewAgentDialog
from agent_workbench.ui.main_window_v2 import MainWindowV2


@pytest.fixture
def env(tmp_path, monkeypatch):
    """Sync fixture for dialog / pure-composer tests (no session worker started)."""
    monkeypatch.setenv("AGENT_WORKBENCH_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    QApplication.instance() or QApplication([])
    yield AppService.create()


@pytest.fixture
async def async_env(tmp_path, monkeypatch):
    """Async fixture: session workers need a running loop; shut the runtime down."""
    monkeypatch.setenv("AGENT_WORKBENCH_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    QApplication.instance() or QApplication([])
    service = AppService.create()
    try:
        yield service
    finally:
        await service.shutdown()


def _api_model(service: AppService) -> ModelConfig:
    return service.save_model(
        ModelConfig("", "Test", "custom", "http://127.0.0.1:0/v1", "local"),
        api_key="local-test",
    )


def _open_dialog(service: AppService) -> NewAgentDialog:
    dialog = NewAgentDialog(service)
    dialog.show()
    QApplication.processEvents()
    return dialog


# 1. API 路线 + 空工作目录 → 创建按钮可用 -------------------------------------
def test_api_route_empty_workspace_allows_create(env):
    _api_model(env)
    dialog = _open_dialog(env)
    dialog._select_route("pydantic_ai")
    dialog.name.setText("纯聊天")

    assert dialog.workspace.text() == ""
    assert dialog.create.isEnabled(), "API session without workspace must be creatable"
    assert not dialog.capability_warn.isVisible()


# 2. 勾选写权限 + 空工作目录 → 创建不可用，错误文案正确 ------------------------
def test_write_without_workspace_blocks_create(env):
    _api_model(env)
    dialog = _open_dialog(env)
    dialog._select_route("pydantic_ai")
    dialog.name.setText("要写文件")
    dialog.perm_write.setChecked(True)
    dialog._validate(True)

    assert not dialog.create.isEnabled()
    assert "工作目录" in dialog.error.text()


# 3. codex 路线 + 空工作目录 → 允许创建并显示能力边界提示 ----------------------
def test_codex_empty_workspace_shows_degraded_hint(env):
    dialog = _open_dialog(env)
    dialog._select_route("codex")
    dialog.name.setText("Codex 降级")

    assert dialog.create.isEnabled(), "Codex session without workspace must be creatable"
    assert dialog.capability_warn.isVisible()
    assert "项目文件夹" in dialog.capability_warn.text()


# 4. Composer：项目按钮存在可点击；面板含「未选择」与动作 -----------------------
def test_composer_project_panel_state_and_actions(env):
    composer = Composer()
    composer.set_activity("s1", False)
    composer.set_context("", "", {})

    assert composer.project_btn.isEnabled()
    clicked: list[str] = []
    composer.project_clicked.connect(lambda sid: clicked.append(sid))
    composer.project_btn.click()
    assert clicked == ["s1"]

    menu = composer.rebuild_project_menu()
    texts = [a.text() for a in menu.actions()]
    assert any("未选择" in t for t in texts)
    assert any("选择项目文件夹" in t for t in texts)
    remove = next(a for a in menu.actions() if "移除当前工作目录" in a.text())
    assert not remove.isEnabled()
    grant_actions = [a for a in menu.actions() if "授权" in a.text()]
    assert len(grant_actions) >= 2
    composer.close()


def _window(service: AppService):
    bus = service.event_bus
    bridge = UiBridge(bus)
    window = MainWindowV2(service, bridge)
    QApplication.processEvents()
    return window, bridge, bus


def _select(window: MainWindowV2, session_id: str) -> None:
    for i in range(window.session_list.count()):
        item = window.session_list.item(i)
        if item.data(Qt.ItemDataRole.UserRole).id == session_id:
            window.session_list.setCurrentItem(item)
            break


# 5. 窗口层切换目录：路径 chip / Inspector 更新，写/终端被撤销 ------------------
async def test_window_switch_workspace_revokes_write_terminal(async_env, tmp_path):
    env = async_env
    model = _api_model(env)
    first = tmp_path / "dir-a"
    session = env.create_session(
        name="会话", model_config_id=model.id, workspace_path=str(first)
    )
    env.authorize_session_permission(session.id, "write")
    env.authorize_session_permission(session.id, "terminal")

    window, _, _ = _window(env)
    _select(window, session.id)

    second = tmp_path / "dir-b"
    window._apply_workspace(session.id, str(second))

    loaded = env.get_session(session.id)
    assert loaded.workspace_path == str(second.resolve())
    assert loaded.permissions["write"] is False
    assert loaded.permissions["terminal"] is False
    assert str(second.resolve()) in window.workbench.composer.path_chip.text()
    assert str(second.resolve()) in window.inspector.kv_workspace.v.text()
    window.close()


# 6. 繁忙会话切换目录 → 弹 warning，会话配置不变 --------------------------------
async def test_busy_session_switch_shows_warning_and_keeps_config(async_env, tmp_path):
    env = async_env
    model = _api_model(env)
    session = env.create_session(name="会话", model_config_id=model.id)
    env.repo.sessions.set_status(session.id, "running")

    window, _, _ = _window(env)
    _select(window, session.id)

    with patch(
        "agent_workbench.ui.main_window_v2.QMessageBox"
    ) as msg_box:
        msg_box.warning.return_value = None
        window._apply_workspace(session.id, str(tmp_path / "other"))

    assert msg_box.warning.called
    loaded = env.get_session(session.id)
    assert loaded.workspace_path is None
    window.close()


# 7. workspace_required 事件 → 弹一次；连续两次只弹一次（去抖） ----------------
class _FakeMessageBox:
    instances: list["_FakeMessageBox"] = []
    warning_calls: list = []
    info_calls: list = []

    def __init__(self, parent=None):
        type(self).instances.append(self)
        self._buttons = []
        self._clicked = None

    def setWindowTitle(self, _t):
        pass

    def setText(self, _t):
        pass

    def addButton(self, label, role=None):
        btn = Mock()
        btn.text = label
        self._buttons.append(btn)
        return btn

    def exec(self):
        self._clicked = None
        return 0

    def clickedButton(self):
        return self._clicked

    @classmethod
    def warning(cls, *args, **kwargs):
        cls.warning_calls.append((args, kwargs))

    @classmethod
    def information(cls, *args, **kwargs):
        cls.info_calls.append((args, kwargs))


async def test_workspace_required_prompt_is_debounced(async_env):
    env = async_env
    model = _api_model(env)
    session = env.create_session(name="会话", model_config_id=model.id)

    window, _, bus = _window(env)
    _select(window, session.id)

    _FakeMessageBox.instances.clear()
    with patch("agent_workbench.ui.main_window_v2.QMessageBox", _FakeMessageBox):
        bus.emit("workspace_required", session.id, tool_name="write_file", reason="NO_WORKSPACE: 缺目录")
        bus.emit("workspace_required", session.id, tool_name="write_file", reason="NO_WORKSPACE: 缺目录")
        QApplication.processEvents()

    assert len(_FakeMessageBox.instances) == 1, "workspace_required prompt must be debounced per session"
    window.close()


# 8. session_permission_granted 事件 → Inspector / Composer 授权状态刷新 --------
async def test_permission_granted_event_refreshes_ui(async_env, tmp_path):
    env = async_env
    model = _api_model(env)
    workspace = tmp_path / "proj"
    session = env.create_session(
        name="会话", model_config_id=model.id, workspace_path=str(workspace)
    )

    window, _, bus = _window(env)
    _select(window, session.id)

    env.authorize_session_permission(session.id, "write")
    bus.emit("session_permission_granted", session.id, permission="write")
    QApplication.processEvents()

    chip_text = window.workbench.composer.perm_chip.text()
    assert ("写" in chip_text) or ("Write" in chip_text)
    grant_rows = [
        (window.inspector.grant_rows.itemAt(i).widget().k.text(),
         window.inspector.grant_rows.itemAt(i).widget().v.text())
        for i in range(window.inspector.grant_rows.count())
    ]
    write_row = next(v for k, v in grant_rows if k in ("写入", "Write"))
    assert "用户授权" in write_row or "user-granted" in write_row
    window.close()
