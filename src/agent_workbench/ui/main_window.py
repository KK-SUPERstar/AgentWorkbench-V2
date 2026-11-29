from __future__ import annotations

import html
from typing import Any

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QAction, QCloseEvent
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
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
from agent_workbench.ui.dialogs import ModelManagerDialog, SessionDialog
from agent_workbench.ui.memory_dialog import MemoryDialog
from agent_workbench.ui.session_window import SessionWindow
from agent_workbench.ui.supervisor_dialog import SupervisorDialog
from agent_workbench.ui.task_dialogs import RecoveryDialog, TaskManagerDialog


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
        for action in (new_session, open_window, models, collab, tasks, supervisor, recovery, memory, refresh):
            bar.addAction(action)

    def _build_ui(self) -> None:
        self.session_list = QListWidget()
        self.session_list.setMinimumWidth(230)
        self.session_list.currentItemChanged.connect(self._select_session)
        self.session_list.itemDoubleClicked.connect(self._open_item_window)
        self.session_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.session_list.customContextMenuRequested.connect(self._session_context_menu)

        self.header = QLabel("未选择会话")
        self.header.setStyleSheet("font-size:16px;font-weight:600;padding:6px")
        self.chat = QTextBrowser()
        self.chat.setOpenExternalLinks(True)
        self.chat.setStyleSheet("QTextBrowser{font-size:14px;padding:8px}")
        self.tools = QTableWidget(0, 5)
        self.tools.setHorizontalHeaderLabels(["工具", "状态", "退出码", "耗时", "结果"])
        self.tools.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.tools.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tools.horizontalHeader().setStretchLastSection(True)
        self.tools.setMaximumHeight(190)

        self.input = QPlainTextEdit()
        self.input.setPlaceholderText("输入任务，Enter 发送，Shift+Enter 换行")
        self.input.setFixedHeight(92)
        self.input.installEventFilter(self)
        self.send_button = QPushButton("发送")
        self.send_button.clicked.connect(self._send)
        self.stop_button = QPushButton("停止")
        self.stop_button.clicked.connect(self._stop)
        self.stop_button.setEnabled(False)

        input_row = QHBoxLayout()
        input_row.addWidget(self.input, 1)
        buttons = QVBoxLayout()
        buttons.addWidget(self.send_button)
        buttons.addWidget(self.stop_button)
        input_row.addLayout(buttons)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(6, 6, 6, 6)
        right_layout.addWidget(self.header)
        right_layout.addWidget(self.chat, 1)
        right_layout.addWidget(QLabel("工具调用"))
        right_layout.addWidget(self.tools)
        right_layout.addLayout(input_row)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(self.session_list)
        splitter.addWidget(right)
        splitter.setStretchFactor(1, 1)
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
        for session in self.service.list_sessions():
            item = QListWidgetItem(f"{session.name}\n{session.status}  ·  {session.adapter_type}")
            item.setData(Qt.ItemDataRole.UserRole, session.id)
            item.setToolTip(
                f"工作目录：{session.workspace_path or '未绑定'}\n会话 ID：{session.id}"
            )
            self.session_list.addItem(item)
            if session.id == current:
                self.session_list.setCurrentItem(item)
        self.session_list.blockSignals(False)
        self._update_recovery_notice()
        if self._current_session_id is None and self.session_list.count():
            self.session_list.setCurrentRow(0)
        elif self._current_session_id:
            self._select_session(self.session_list.currentItem(), None)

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
        self._load_messages()
        self._load_tools()
        self._set_busy(session.status in ("running", "tool", "queued"))
        self._update_pending()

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

    def _render_messages(self, messages, stream: str = "") -> str:
        parts = [
            "<style>body{font-family:Segoe UI,Microsoft YaHei;}"
            ".msg{margin:0 0 14px 0;padding:8px 10px;border-radius:6px;}"
            ".user{background:#eef4ff;border-left:3px solid #4a7bd0;}"
            ".assistant{background:#f5f5f5;border-left:3px solid #6b6b6b;}"
            ".system{background:#fff7e0;border-left:3px solid #c49a00;color:#555;}"
            ".role{font-weight:600;font-size:12px;color:#444;margin-bottom:4px;}"
            "pre{white-space:pre-wrap;word-wrap:break-word;margin:0;font-family:Consolas,Microsoft YaHei;}"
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
        for row in range(self.session_list.count()):
            item = self.session_list.item(row)
            if item.data(Qt.ItemDataRole.UserRole) == session_id:
                item.setText(f"{session.name}\n{session.status}  ·  {session.adapter_type}")
                break

    def _scroll_bottom(self) -> None:
        bar = self.chat.verticalScrollBar()
        bar.setValue(bar.maximum())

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
