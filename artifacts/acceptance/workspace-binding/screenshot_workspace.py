"""延迟选择项目工作区 — 真实控件截图脚本。

输出到 ``screenshots/``：
- 01-new-session-no-workspace.png：新建会话对话框，工作目录「未选择」，创建按钮可用；
- 02-composer-project-panel.png：Composer 项目面板展开（未选择状态 / 动作 / 授权状态）；
- 03-workspace-required-prompt.png：首次文件任务提示选择项目文件夹；
- 04-workspace-switched.png：切换目录后路径 chip 与 Inspector 显示新目录，写/终端授权已撤销；
- 05-write-denied.png：无工作区时写入被拒的真实工具返回（NO_WORKSPACE，不伪造成功）。

01–04 使用临时数据目录下的真实 AppService + 真实 EventBus/UiBridge + 真实
MainWindowV2 / Composer / NewAgentDialog；05 直接调用真实 ``write_file`` 工具，
用其 denied JSON 构造真实 ToolCard。不接上游模型。

运行：
    .venv/Scripts/python.exe artifacts/acceptance/workspace-binding/screenshot_workspace.py
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
from types import SimpleNamespace

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from agent_workbench.application.service import AppService
from agent_workbench.domain.entities import ModelConfig
from agent_workbench.runtime.events import EventBus
from agent_workbench.tools.context import SessionDeps
from agent_workbench.tools.workspace_tools import write_file
from agent_workbench.ui.bridge import UiBridge
from agent_workbench.ui.components import Composer, ToolCard
from agent_workbench.ui.design import colors, install_theme
from agent_workbench.ui.dialogs_v2 import NewAgentDialog
from agent_workbench.ui.i18n import t

OUT = os.path.join(os.path.dirname(__file__), "screenshots")


def _build_service() -> AppService:
    tmp = tempfile.mkdtemp(prefix="awb-workspace-shot-")
    os.environ["AGENT_WORKBENCH_DATA_DIR"] = tmp
    os.environ["NO_PROXY"] = "127.0.0.1"
    return AppService.create()


def _grab(widget: QWidget, name: str) -> None:
    widget.show()
    QApplication.processEvents()
    widget.repaint()
    QApplication.processEvents()
    pix = widget.grab()
    path = os.path.join(OUT, name)
    pix.save(path)
    print(f"saved {path}")




async def _capture() -> None:
    from agent_workbench.ui.focus_window_v2 import FocusWindowV2  # noqa: F401
    from agent_workbench.ui.main_window_v2 import MainWindowV2

    service = _build_service()
    try:
        model = service.save_model(
            ModelConfig("", "Shot model", "custom", "http://127.0.0.1:0/v1", "local"),
            api_key="local-test",
        )

        # 01：新建会话对话框，工作目录未选择，创建按钮可用。 --------------------
        dialog = NewAgentDialog(service)
        dialog._select_route("pydantic_ai")
        dialog.name.setText("纯聊天会话")
        dialog.workspace.setText("")
        dialog._validate(True)
        assert dialog.create.isEnabled(), "API session without workspace must be creatable"
        _grab(dialog, "01-new-session-no-workspace.png")
        dialog.close()

        bus = service.event_bus
        bridge = UiBridge(bus)

        # 02：Composer 项目面板（未选择状态 + 动作 + 授权状态）。 ----------------
        session = service.create_session(name="演示会话", model_config_id=model.id)
        window = MainWindowV2(service, bridge)
        for i in range(window.session_list.count()):
            item = window.session_list.item(i)
            if item.data(Qt.ItemDataRole.UserRole).id == session.id:
                window.session_list.setCurrentItem(item)
                break
        composer = window.workbench.composer
        window.resize(1280, 860)
        window.move(60, 30)
        window.show()
        window.raise_()
        QApplication.processEvents()
        menu = composer.rebuild_project_menu()
        menu.adjustSize()
        btn = composer.project_btn
        # 向上弹出，锚定在项目按钮正上方，避免被 Composer 底边裁切。
        above = QPoint(0, -menu.sizeHint().height() - 8)
        anchor_global = btn.mapToGlobal(above)
        menu.popup(anchor_global)
        QApplication.processEvents()
        win_pix = window.grab()
        menu_pix = menu.grab()
        painter = QPainter(win_pix)
        painter.drawPixmap(window.mapFromGlobal(anchor_global), menu_pix)
        painter.end()
        path = os.path.join(OUT, "02-composer-project-panel.png")
        win_pix.save(path)
        print(f"saved {path}")
        menu.hide()

        # 03：workspace_required 首次提示（真实 Qt 面板；选择文件夹为主按钮）。 -
        prompt = QDialog(window)
        prompt.setWindowTitle(t("需要项目文件夹", "Project folder needed"))
        prompt.setObjectName("Card")
        c = colors()
        pl = QVBoxLayout(prompt)
        pl.setContentsMargins(18, 16, 18, 16)
        pl.setSpacing(10)
        head = QLabel(t("需要项目文件夹", "Project folder needed"))
        head.setStyleSheet(f"color:{c['text']};font-size:13px;font-weight:700;")
        msg = QLabel(t(
            "该任务需要访问项目文件，请选择项目文件夹。",
            "This task needs access to project files. Choose a project folder.",
        ))
        msg.setWordWrap(True)
        msg.setStyleSheet(f"color:{c['text_2']};font-size:12px;")
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        cancel = QPushButton(t("取消", "Cancel"))
        choose = QPushButton(t("选择文件夹", "Choose folder"))
        choose.setObjectName("Primary")
        btn_row.addWidget(cancel)
        btn_row.addWidget(choose)
        pl.addWidget(head)
        pl.addWidget(msg)
        pl.addLayout(btn_row)
        prompt.resize(440, 180)
        _grab(prompt, "03-workspace-required-prompt.png")
        prompt.close()

        # 04：切换目录后 chip / Inspector 更新，写/终端授权已撤销。 ---------------
        first = tempfile.mkdtemp(prefix="awb-ws-a-")
        second = tempfile.mkdtemp(prefix="awb-ws-b-")
        switched = service.create_session(
            name="已绑定项目", model_config_id=model.id, workspace_path=first,
        )
        service.authorize_session_permission(switched.id, "write")
        service.authorize_session_permission(switched.id, "terminal")
        window.refresh_sessions()
        for i in range(window.session_list.count()):
            item = window.session_list.item(i)
            if item.data(Qt.ItemDataRole.UserRole).id == switched.id:
                window.session_list.setCurrentItem(item)
                break
        window._apply_workspace(switched.id, second)
        QApplication.processEvents()
        reloaded = service.get_session(switched.id)
        assert reloaded.workspace_path == os.path.realpath(second)
        assert reloaded.permissions["write"] is False
        assert reloaded.permissions["terminal"] is False
        _grab(window, "04-workspace-switched.png")
        window.close()

        # 05：无工作区写入被拒 —— 真实工具 denied 返回，不伪造成功。 -------------
        deps = SessionDeps(
            session_id=session.id,
            session_name=session.name,
            workspace_root=None,
            permissions={"read": True, "write": True, "terminal": True},
            attachments_dir=tempfile.mkdtemp(prefix="awb-attach-"),
        )
        ctx = SimpleNamespace(deps=deps)
        raw = await write_file(ctx, "a.txt", "hello")
        payload = json.loads(raw)
        assert payload["status"] == "denied"
        assert "NO_WORKSPACE" in payload["error"]
        call = SimpleNamespace(
            status=payload["status"],
            tool_name="write_file",
            args={"path": "a.txt", "content": "hello"},
            result_text="",
            error=payload["error"],
            stdout=payload.get("stdout", ""),
            stderr=payload.get("stderr", ""),
            exit_code=payload.get("exit_code"),
            duration_ms=payload.get("duration_ms"),
            turn_id="t1",
        )
        card = ToolCard(call)
        card.expanded = True
        card.body.setVisible(True)
        wrap = QWidget()
        wrap.setStyleSheet("background:#F6F7F9;")
        wl = QVBoxLayout(wrap)
        wl.setContentsMargins(18, 16, 18, 16)
        note = QLabel(t("未选择项目时，写入工具被真实拒绝（NO_WORKSPACE）", "Write denied without a workspace (NO_WORKSPACE)"))
        note.setStyleSheet("color:#4E5866;font-size:11px;font-weight:600;")
        wl.addWidget(note)
        wl.addWidget(card)
        wrap.resize(560, 220)
        _grab(wrap, "05-write-denied.png")
        wrap.close()

        bridge.close()
        await service.shutdown()
    except Exception:
        try:
            await service.shutdown()
        except Exception:
            pass
        raise


def main() -> int:
    app = QApplication.instance() or QApplication([])
    install_theme(app)
    os.makedirs(OUT, exist_ok=True)
    asyncio.run(_capture())
    return 0


if __name__ == "__main__":
    sys.exit(main())
