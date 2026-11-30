from __future__ import annotations

import html
from typing import Any

from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QCloseEvent
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QStyle,
    QSystemTrayIcon,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from agent_workbench.application.service import AppService
from agent_workbench.runtime.events import RuntimeEvent
from agent_workbench.ui.bridge import UiBridge
from agent_workbench.ui.collaboration_dialog import CollaborationDialog
from agent_workbench.ui.codex_account_dialog import CodexAccountDialog
from agent_workbench.ui.dialogs import ModelManagerDialog, SessionDialog
from agent_workbench.ui.memory_dialog import MemoryDialog
from agent_workbench.ui.session_window import SessionWindow
from agent_workbench.ui.supervisor_dialog import SupervisorDialog
from agent_workbench.ui.task_dialogs import RecoveryDialog, TaskManagerDialog
from agent_workbench.ui.web_account_dialog import WebAccountDialog


class MainWindow(QMainWindow):
    quit_requested = Signal()

    def __init__(self, service: AppService, bridge: UiBridge):
        super().__init__()
        self.service = service
        self.bridge = bridge
        self.setWindowTitle("AgentWorkbench")
        self.resize(1280, 820)
        self._current_session_id: str | None = None
        self._stream_text = ""
        self._stream_turn_id: str | None = None
        self._tool_rows: dict[str, int] = {}
        self._session_windows: dict[str, SessionWindow] = {}
        self._tray_hint_shown = False
        self._really_quit = False

        self._build_toolbar()
        self._build_ui()
        self._build_tray()
        self.bridge.event_received.connect(self._on_event)
        self.refresh_sessions()

    # ---- construction ---------------------------------------------------
    def _build_toolbar(self) -> None:
        bar = QToolBar("主工具栏")
        bar.setMovable(False)
        self.addToolBar(bar)
        new_session = QAction("新建会话", self)
        new_session.triggered.connect(self._new_session)
        open_window = QAction("独立窗口", self)
        open_window.triggered.connect(self._open_current_window)
        models = QAction("模型管理", self)
        models.triggered.connect(self._manage_models)
        codex = QAction("Codex 账号", self)
        codex.triggered.connect(self._manage_codex_account)
        web = QAction("Web 账号", self)
        web.triggered.connect(self._manage_web_accounts)
        collab = QAction("新建协作", self)
        collab.triggered.connect(self._new_collaboration)
        tasks = QAction("任务", self)
        tasks.triggered.connect(self._manage_tasks)
        supervisor = QAction("监督", self)
        supervisor.triggered.connect(self._manage_supervisors)
        recovery = QAction("恢复", self)
        recovery.triggered.connect(self._manage_recovery)
        memory = QAction("记忆", self)
        memory.triggered.connect(self._manage_memory)
        refresh = QAction("刷新", self)
        refresh.triggered.connect(self.refresh_sessions)
        for action in (
            new_session, open_window, models, codex, web, collab, tasks, supervisor, recovery, memory, refresh
        ):
            bar.addAction(action)

    def _build_ui(self) -> None:
        brand = QLabel("AgentWorkbench")
        brand.setObjectName("brand")
        subtitle = QLabel("多 Agent 本地工作台")
        subtitle.setObjectName("subtitle")
        self.session_search = QLineEdit()
        self.session_search.setPlaceholderText("搜索 Agent")
        self.session_search.setClearButtonEnabled(True)
        self.session_search.textChanged.connect(self._filter_sessions)
        self.session_list = QListWidget()
        self.session_list.setMinimumWidth(230)
        self.session_list.currentItemChanged.connect(self._select_session)
        self.session_list.itemDoubleClicked.connect(self._open_item_window)
        self.session_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.session_list.customContextMenuRequested.connect(self._session_context_menu)

        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar.setMinimumWidth(250)
        sidebar.setMaximumWidth(380)
        side_layout = QVBoxLayout(sidebar)
        side_layout.setContentsMargins(12, 14, 12, 10)
        side_layout.setSpacing(8)
        side_layout.addWidget(brand)
        side_layout.addWidget(subtitle)
        side_layout.addSpacing(6)
        side_layout.addWidget(self.session_search)
        side_layout.addWidget(self.session_list, 1)
        side_footer = QLabel("本地 Runtime · 源码运行")
        side_footer.setObjectName("sidebarFooter")
        side_layout.addWidget(side_footer)

        self.header = QLabel("未选择会话")
        self.header.setObjectName("sessionHeader")
        self.chat = QTextBrowser()
        self.chat.setOpenExternalLinks(True)
        self.tools = QTableWidget(0, 5)
        self.tools.setHorizontalHeaderLabels(["工具", "状态", "退出码", "耗时", "结果"])
        self.tools.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.tools.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tools.horizontalHeader().setStretchLastSection(True)
        self.tools.setAlternatingRowColors(True)
        self.tools.setMaximumHeight(190)

        self.input = QPlainTextEdit()
        self.input.setPlaceholderText("输入任务，Enter 发送，Shift+Enter 换行")
        self.input.setFixedHeight(92)
        self.input.installEventFilter(self)
        self.send_button = QPushButton("发送")
        self.send_button.setObjectName("primary")
        self.send_button.clicked.connect(self._send)
        self.stop_button = QPushButton("停止")
        self.stop_button.setObjectName("danger")
        self.stop_button.clicked.connect(self._stop)
        self.stop_button.setEnabled(False)

        input_row = QHBoxLayout()
        input_row.addWidget(self.input, 1)
        buttons = QVBoxLayout()
        buttons.addWidget(self.send_button)
        buttons.addWidget(self.stop_button)
        input_row.addLayout(buttons)

        tools_title = QLabel("工具调用")
        tools_title.setObjectName("sectionTitle")
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(10, 10, 10, 10)
        right_layout.setSpacing(8)
        right_layout.addWidget(self.header)
        right_layout.addWidget(self.chat, 1)
        right_layout.addWidget(tools_title)
        right_layout.addWidget(self.tools)
        right_layout.addLayout(input_row)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(sidebar)
        splitter.addWidget(right)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([270, 1010])
        self.setCentralWidget(splitter)

        self.status_label = QLabel("就绪")
        self.recovery_label = QLabel("")
        self.recovery_label.setStyleSheet("color:#a05a00")
        self.pending_label = QLabel("")
        self.statusBar().addWidget(self.status_label, 1)
        self.statusBar().addPermanentWidget(self.recovery_label)
        self.statusBar().addPermanentWidget(self.pending_label)

    def _build_tray(self) -> None:
        icon = QApplication.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon)
        self.setWindowIcon(icon)
        self.tray = QSystemTrayIcon(icon, self)
        menu = QMenu()
        show = menu.addAction("显示主窗口")
        show.triggered.connect(self._show_from_tray)
        menu.addSeparator()
        quit_action = menu.addAction("退出")
        quit_action.triggered.connect(self._quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._tray_activated)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()

    def _tray_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self._show_from_tray()

    def _show_from_tray(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    # ---- sessions -------------------------------------------------------
    def refresh_sessions(self) -> None:
        current = self._current_session_id
        self.session_list.blockSignals(True)
        self.session_list.clear()
        status_labels = {
            "idle": "空闲", "running": "执行中", "tool": "调用工具",
            "queued": "排队", "paused": "已暂停", "failed": "失败", "ended": "已结束",
        }
        status_colors = {
            "running": "#1d4ed8", "tool": "#1d4ed8", "paused": "#7c3aed",
            "failed": "#b42318", "idle": "#15803d", "ended": "#667085",
        }
        for session in self.service.list_sessions():
            model = self.service.get_model(session.model_config_id)
            model_name = model.display_name if model else "模型缺失"
            status = status_labels.get(session.status, session.status)
            item = QListWidgetItem(f"{session.name}\n{status}  ·  {model_name}")
            item.setData(Qt.ItemDataRole.UserRole, session.id)
            item.setData(Qt.ItemDataRole.UserRole + 1, f"{session.name} {session.status} {model_name}")
            item.setForeground(QColor(status_colors.get(session.status, "#667085")))
            font = item.font()
            font.setBold(session.status in ("running", "tool"))
            item.setFont(font)
            item.setToolTip(
                f"工作目录：{session.workspace_path or '未绑定'}\n"
                f"模型：{model_name}\n会话 ID：{session.id}"
            )
            self.session_list.addItem(item)
            if session.id == current:
                self.session_list.setCurrentItem(item)
        self.session_list.blockSignals(False)
        self._filter_sessions(self.session_search.text())
        self._update_recovery_notice()
        if self._current_session_id is None and self.session_list.count():
            self.session_list.setCurrentRow(0)
        elif self._current_session_id:
            self._select_session(self.session_list.currentItem(), None)

    def _filter_sessions(self, text: str) -> None:
        needle = (text or "").strip().lower()
        for index in range(self.session_list.count()):
            item = self.session_list.item(index)
            haystack = str(item.data(Qt.ItemDataRole.UserRole + 1) or "").lower()
            item.setHidden(bool(needle) and needle not in haystack)

    def _update_recovery_notice(self) -> None:
        tasks = self.service.tasks_needing_recovery()
        if tasks:
            self.recovery_label.setText(f"需人工恢复任务：{len(tasks)}（工具栏“恢复”/“任务”）")
            self.recovery_label.setToolTip(
                "\n".join(f"{task.title} · {task.id}" for task in tasks[:8])
            )
        else:
            self.recovery_label.setText("")
            self.recovery_label.setToolTip("")

    def _select_session(self, current: QListWidgetItem | None, previous) -> None:
        if current is None:
            return
        session_id = current.data(Qt.ItemDataRole.UserRole)
        if not session_id:
            return
        self._current_session_id = session_id
        self._stream_text = ""
        self._stream_turn_id = None
        session = self.service.get_session(session_id)
        if session is None:
            return
        model = self.service.get_model(session.model_config_id)
        workspace = session.workspace_path or "未绑定工作目录"
        self.header.setText(
            f"{session.name}  ·  {model.display_name if model else '模型缺失'}\n"
            f"工作目录：{workspace}"
        )
        # Paint the selection and header before loading a potentially large
        # message history / tool table, otherwise a long session makes the
        # click feel unresponsive.
        self.chat.setPlainText("正在加载会话…")
        self.tools.setRowCount(0)
        self._load_token = getattr(self, "_load_token", 0) + 1
        token = self._load_token
        session_id = self._current_session_id
        QTimer.singleShot(0, lambda: self._load_session_content(session_id, token))
        self._set_busy(session.status in ("running", "tool", "queued"))
        self._update_pending()

    def _load_session_content(self, session_id: str, token: int) -> None:
        if token != getattr(self, "_load_token", 0) or self._current_session_id != session_id:
            return
        self._load_messages()
        self._load_tools()
        self._scroll_bottom()

    def _session_context_menu(self, pos) -> None:
        item = self.session_list.itemAt(pos)
        if item is None:
            return
        session_id = item.data(Qt.ItemDataRole.UserRole)
        if not session_id:
            return
        menu = QMenu(self)
        open_action = menu.addAction("打开独立窗口")
        supervisor_action = menu.addAction("监督此 Agent")
        menu.addSeparator()
        refresh_action = menu.addAction("刷新")
        chosen = menu.exec(self.session_list.viewport().mapToGlobal(pos))
        if chosen == open_action:
            self._open_session_window(session_id)
        elif chosen == supervisor_action:
            self._open_supervisor_for_session(session_id)
        elif chosen == refresh_action:
            self.refresh_sessions()

    def _open_current_window(self) -> None:
        if self._current_session_id:
            self._open_session_window(self._current_session_id)

    def _open_item_window(self, item: QListWidgetItem) -> None:
        session_id = item.data(Qt.ItemDataRole.UserRole)
        if session_id:
            self._open_session_window(session_id)

    def _open_session_window(self, session_id: str) -> None:
        existing = self._session_windows.get(session_id)
        if existing is not None:
            existing.showNormal()
            existing.raise_()
            existing.activateWindow()
            return
        try:
            window = SessionWindow(self.service, self.bridge, session_id)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "打开独立窗口失败", f"{type(exc).__name__}: {exc}")
            return
        window.closed.connect(self._session_window_closed)
        window.open_supervisor.connect(self._open_supervisor_for_session)
        self._session_windows[session_id] = window
        window.show()

    def _session_window_closed(self, session_id: str) -> None:
        self._session_windows.pop(session_id, None)

    def _open_supervisor_for_session(self, session_id: str) -> None:
        if self.service.is_supervisor_session(session_id):
            self._open_session_window(session_id)
            return
        self._manage_supervisors(preselected_session_id=session_id)

    def _manage_supervisors(self, *, preselected_session_id: str | None = None) -> None:
        if not self.service.list_models(enabled_only=True):
            QMessageBox.information(self, "没有模型", "请先配置一个可用模型。")
            return
        try:
            dialog = SupervisorDialog(
                self.service, self, preselected_session_id=preselected_session_id,
            )
            dialog.open_session.connect(self._open_session_window)
            dialog.open_target.connect(self._open_session_window)
            dialog.exec()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "打开监督界面失败", f"{type(exc).__name__}: {exc}")
            return
        self.refresh_sessions()

    def _close_session_windows(self) -> None:
        for window in list(self._session_windows.values()):
            window.close()
        self._session_windows.clear()

    def _load_messages(self) -> None:
        if not self._current_session_id:
            return
        self.chat.setHtml(self._render_messages(self.service.messages(self._current_session_id)))
        self._scroll_bottom()

    def _render_messages(self, messages, stream: str = "") -> str:
        parts = [
            "<style>"
            "body{font-family:'Segoe UI Variable','Microsoft YaHei UI';color:#1f2328;}"
            ".msg{margin:0 0 12px 0;padding:9px 11px;border-radius:8px;}"
            ".user{background:#eaf1ff;border-left:3px solid #2563eb;}"
            ".assistant{background:#f7f8fa;border-left:3px solid #98a2b3;}"
            ".system{background:#fff8e6;border-left:3px solid #c49a00;color:#5f4b00;}"
            ".role{font-weight:600;font-size:12px;color:#475467;margin-bottom:4px;}"
            "pre{white-space:pre-wrap;word-wrap:break-word;margin:0;font-size:13px;"
            "line-height:1.55;font-family:'Segoe UI Variable','Microsoft YaHei UI';}"
            "</style>"
        ]
        for message in messages:
            role = message.role
            cls = "user" if role == "user" else ("assistant" if role == "assistant" else "system")
            label = {"user": "你", "assistant": "助手", "system": "系统"}.get(role, role)
            body = html.escape(message.content or "")
            parts.append(
                f'<div class="msg {cls}"><div class="role">{label}</div><pre>{body}</pre></div>'
            )
        if stream:
            parts.append(
                '<div class="msg assistant"><div class="role">助手 · 生成中</div>'
                f"<pre>{html.escape(stream)}</pre></div>"
            )
        return "".join(parts)

    def _load_tools(self) -> None:
        self.tools.setRowCount(0)
        self._tool_rows.clear()
        if not self._current_session_id:
            return
        for call in self.service.tool_calls(self._current_session_id):
            self._upsert_tool(call)

    def _upsert_tool(self, call) -> None:
        row = self._tool_rows.get(call.call_id)
        if row is None:
            row = self.tools.rowCount()
            self.tools.insertRow(row)
            self._tool_rows[call.call_id] = row
        values = [
            call.tool_name,
            call.status,
            "" if call.exit_code is None else str(call.exit_code),
            "" if call.duration_ms is None else f"{call.duration_ms} ms",
            (call.result_text or call.error or "")[:600],
        ]
        for col, value in enumerate(values):
            self.tools.setItem(row, col, QTableWidgetItem(str(value)))

    def _update_pending(self) -> None:
        if not self._current_session_id:
            self.pending_label.setText("")
            return
        pending = self.service.pending_count(self._current_session_id)
        self.pending_label.setText(f"待处理投递：{pending}" if pending else "")

    def _set_busy(self, busy: bool) -> None:
        self.send_button.setEnabled(not busy)
        self.stop_button.setEnabled(busy)

    # ---- actions --------------------------------------------------------
    def _new_session(self) -> None:
        if not self.service.list_models(enabled_only=True):
            QMessageBox.information(self, "没有模型", "请先在模型管理中新增一个模型。")
            self._manage_models()
            return
        if SessionDialog(self.service, self).exec():
            self.refresh_sessions()

    def _manage_models(self) -> None:
        ModelManagerDialog(self.service, self).exec()

    def _manage_codex_account(self) -> None:
        CodexAccountDialog(self).exec()

    def _manage_web_accounts(self) -> None:
        WebAccountDialog(self.service, self).exec()

    def _new_collaboration(self) -> None:
        if len(self.service.list_sessions()) < 2:
            QMessageBox.information(self, "会话不足", "至少需要两个会话才能建立协作。")
            return
        if CollaborationDialog(self.service, self).exec():
            self.refresh_sessions()

    def _manage_tasks(self) -> None:
        TaskManagerDialog(self.service, self).exec()
        self._update_recovery_notice()

    def _manage_recovery(self) -> None:
        RecoveryDialog(self.service, self).exec()
        self.refresh_sessions()

    def _manage_memory(self) -> None:
        MemoryDialog(self.service, self).exec()

    def _send(self) -> None:
        if not self._current_session_id:
            QMessageBox.information(self, "未选择会话", "请先选择一个会话。")
            return
        text = self.input.toPlainText().strip()
        if not text:
            return
        try:
            if self.service.is_supervisor_session(self._current_session_id):
                self.service.send_supervisor_question(self._current_session_id, text)
            else:
                self.service.send_message(self._current_session_id, text)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "发送失败", str(exc))
            return
        self.input.clear()
        self._stream_text = ""
        self._stream_turn_id = None
        self._set_busy(True)
        self.status_label.setText("已提交，等待模型…")

    def _stop(self) -> None:
        if not self._current_session_id:
            return
        if self.service.stop_session(self._current_session_id):
            self.status_label.setText("已请求停止当前轮次")

    # ---- events ---------------------------------------------------------
    def _on_event(self, event: RuntimeEvent) -> None:
        try:
            self._dispatch_event(event)
        except Exception as exc:  # noqa: BLE001
            self.status_label.setText(f"界面事件处理失败：{exc}")

    def _dispatch_event(self, event: RuntimeEvent) -> None:
        sid = event.session_id
        if event.kind == "assistant_delta" and sid == self._current_session_id:
            self._stream_turn_id = event.data.get("turn_id") or self._stream_turn_id
            self._stream_text += str(event.data.get("text") or "")
            self.chat.setHtml(self._render_messages(self.service.messages(sid), self._stream_text))
            self._scroll_bottom()
        elif event.kind == "message_added" and sid == self._current_session_id:
            self._stream_text = ""
            self._stream_turn_id = None
            self._load_messages()
            self._scroll_bottom()
        elif event.kind == "turn_started" and sid == self._current_session_id:
            self._set_busy(True)
            self.status_label.setText(f"执行中 · {event.data.get('trigger', '')}")
        elif event.kind == "turn_finished" and sid == self._current_session_id:
            self._set_busy(False)
            self.status_label.setText(f"本轮结束：{event.data.get('status')}")
            self._load_messages()
        elif event.kind == "session_status":
            self.status_label.setText(f"状态：{event.data.get('status')}")
            self._refresh_session_item(sid)
        elif event.kind == "tool_call" and sid == self._current_session_id:
            self._upsert_tool_from_dict(event.data.get("tool_call", {}))
            self._set_busy(True)
        elif event.kind == "tool_result" and sid == self._current_session_id:
            self._upsert_tool_from_dict(event.data.get("tool_call", {}))
        elif event.kind == "delivery" and sid == self._current_session_id:
            self._update_pending()
        elif event.kind == "collaboration" and sid == self._current_session_id:
            self.status_label.setText(f"协作：{event.data.get('status')}")
        elif event.kind == "error" and sid == self._current_session_id:
            self.status_label.setText(str(event.data.get("message") or "运行时错误"))

    def _upsert_tool_from_dict(self, data: dict[str, Any]) -> None:
        # The event carries a dict; reuse the table mapping without importing the entity.
        call_id = data.get("call_id")
        if not call_id:
            return
        row = self._tool_rows.get(call_id)
        if row is None:
            row = self.tools.rowCount()
            self.tools.insertRow(row)
            self._tool_rows[call_id] = row
        values = [
            data.get("tool_name", ""),
            data.get("status", ""),
            "" if data.get("exit_code") is None else str(data.get("exit_code")),
            "" if data.get("duration_ms") is None else f"{data.get('duration_ms')} ms",
            (data.get("result_text") or data.get("error") or "")[:600],
        ]
        for col, value in enumerate(values):
            self.tools.setItem(row, col, QTableWidgetItem(str(value)))

    def _refresh_session_item(self, session_id: str | None) -> None:
        if not session_id:
            return
        session = self.service.get_session(session_id)
        if session is None:
            return
        model = self.service.get_model(session.model_config_id)
        model_name = model.display_name if model else "模型缺失"
        labels = {
            "idle": "空闲", "running": "执行中", "tool": "调用工具",
            "queued": "排队", "paused": "已暂停", "failed": "失败", "ended": "已结束",
        }
        for row in range(self.session_list.count()):
            item = self.session_list.item(row)
            if item.data(Qt.ItemDataRole.UserRole) == session_id:
                item.setText(
                    f"{session.name}\n{labels.get(session.status, session.status)}  ·  {model_name}"
                )
                break

    def _scroll_bottom(self) -> None:
        # Let Qt finish the HTML layout before scrolling to the last block.
        def apply() -> None:
            bar = self.chat.verticalScrollBar()
            bar.setValue(bar.maximum())

        QTimer.singleShot(0, apply)

    # ---- window lifecycle ----------------------------------------------
    def eventFilter(self, obj, event):
        if obj is self.input and event.type() == QEvent.Type.KeyPress:
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not (
                event.modifiers() & Qt.KeyboardModifier.ShiftModifier
            ):
                self._send()
                return True
        return super().eventFilter(obj, event)

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._really_quit or not QSystemTrayIcon.isSystemTrayAvailable():
            event.accept()
            self.quit_requested.emit()
            return
        event.ignore()
        self.hide()
        if not self._tray_hint_shown:
            self._tray_hint_shown = True
            self.tray.showMessage("AgentWorkbench", "窗口已隐藏，后台会话继续运行。", QSystemTrayIcon.MessageIcon.Information, 2500)

    def _quit(self) -> None:
        self._really_quit = True
        self._close_session_windows()
        self.quit_requested.emit()
