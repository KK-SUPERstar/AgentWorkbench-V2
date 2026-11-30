from __future__ import annotations

import asyncio
import html
from datetime import datetime
from typing import Any

from PySide6.QtCore import QEvent, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QCloseEvent, QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from agent_workbench.application.service import AppService
from agent_workbench.runtime.events import RuntimeEvent
from agent_workbench.ui.bridge import UiBridge
from agent_workbench.ui.memory_dialog import MemoryDialog
from agent_workbench.ui.task_dialogs import BudgetRecoveryDialog


class SessionWindow(QMainWindow):
    """One independent chat/execution window for a single Agent session.

    It consumes the same in-process RuntimeEvent stream as the main window and
    never creates a second runtime, worker, or model binding.
    """

    closed = Signal(str)
    open_supervisor = Signal(str)

    def __init__(self, service: AppService, bridge: UiBridge, session_id: str):
        super().__init__()
        self.service = service
        self.bridge = bridge
        self.session_id = session_id
        self._stream_text = ""
        self._tool_rows: dict[str, int] = {}
        self._last_task_id: str | None = None
        self._closing = False
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.resize(1100, 760)
        self._build_ui()
        self.bridge.event_received.connect(self._on_event)
        self._timer = QTimer(self)
        self._timer.setInterval(2000)
        self._timer.timeout.connect(self._refresh_task)
        self._timer.start()
        self._reload()

    # ---- construction ---------------------------------------------------
    def _build_ui(self) -> None:
        self.header = QLabel("")
        self.header.setObjectName("sessionHeader")
        self.status_badge = QLabel("")
        self.status_badge.setStyleSheet(
            "background:#e8f0fe;color:#1a4d8f;border-radius:10px;padding:3px 10px;font-weight:600"
        )
        top = QHBoxLayout()
        top.addWidget(self.header, 1)
        top.addWidget(self.status_badge)

        self.chat = QTextBrowser()
        self.chat.setOpenExternalLinks(True)

        self.task_label = QLabel("暂无关联任务")
        self.task_label.setObjectName("taskCard")
        self.task_label.setWordWrap(True)
        self.tools = QTableWidget(0, 5)
        self.tools.setHorizontalHeaderLabels(["工具", "状态", "退出码", "耗时", "结果"])
        self.tools.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.tools.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tools.horizontalHeader().setStretchLastSection(True)
        self.tools.setAlternatingRowColors(True)
        self.tools.setMinimumHeight(160)
        self.event_log = QPlainTextEdit()
        self.event_log.setReadOnly(True)
        self.event_log.setPlaceholderText("实时执行事件：工具调用、文件变更、终端输出、任务与通信状态")
        self.event_log.setStyleSheet("font-family:Consolas,Microsoft YaHei;font-size:12px")
        self.event_log.setMinimumHeight(160)

        side = QWidget()
        side_layout = QVBoxLayout(side)
        side_layout.setContentsMargins(4, 4, 4, 4)
        side_layout.addWidget(QLabel("任务与预算"))
        side_layout.addWidget(self.task_label)
        side_layout.addWidget(QLabel("工具调用"))
        side_layout.addWidget(self.tools, 1)
        side_layout.addWidget(QLabel("实时事件"))
        side_layout.addWidget(self.event_log, 1)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(self.chat)
        splitter.addWidget(side)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)

        self.input = QPlainTextEdit()
        self.input.setPlaceholderText("输入任务，Enter 发送，Shift+Enter 换行")
        self.input.setFixedHeight(86)
        self.input.installEventFilter(self)
        self.send_button = QPushButton("发送")
        self.send_button.setObjectName("primary")
        self.send_button.clicked.connect(self._send)
        self.stop_button = QPushButton("停止本轮")
        self.stop_button.clicked.connect(self._stop)
        self.pause_button = QPushButton("暂停任务")
        self.pause_button.clicked.connect(self._pause_task)
        self.resume_button = QPushButton("恢复任务")
        self.resume_button.clicked.connect(self._resume_task)
        self.cancel_button = QPushButton("取消任务")
        self.cancel_button.setObjectName("danger")
        self.cancel_button.clicked.connect(self._cancel_task)
        self.supervisor_button = QPushButton("监督此 Agent")
        self.supervisor_button.clicked.connect(
            lambda: self.open_supervisor.emit(self.session_id)
        )
        self.memory_button = QPushButton("记忆")
        self.memory_button.clicked.connect(self._open_memory)
        self.folder_button = QPushButton("打开目录")
        self.folder_button.clicked.connect(self._open_workspace)

        controls = QHBoxLayout()
        controls.addWidget(self.send_button)
        controls.addWidget(self.stop_button)
        controls.addWidget(self.pause_button)
        controls.addWidget(self.resume_button)
        controls.addWidget(self.cancel_button)
        controls.addStretch(1)
        controls.addWidget(self.memory_button)
        controls.addWidget(self.folder_button)
        controls.addWidget(self.supervisor_button)

        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.addLayout(top)
        layout.addWidget(splitter, 1)
        layout.addWidget(self.input)
        layout.addLayout(controls)
        self.setCentralWidget(central)
        self.statusBar().showMessage("就绪")

    # ---- data -----------------------------------------------------------
    def _reload(self) -> None:
        session = self.service.get_session(self.session_id)
        if session is None:
            self.header.setText("会话不存在")
            return
        model = self.service.get_model(session.model_config_id)
        self.setWindowTitle(f"{session.name} · AgentWorkbench")
        workspace = session.workspace_path or "未绑定工作目录"
        self.header.setText(
            f"{session.name}  ·  {model.display_name if model else '模型缺失'}\n"
            f"工作目录：{workspace}"
        )
        self._set_status(session.status)
        self._load_messages()
        self._load_tools()
        self._refresh_task()
        self._update_buttons(session.status)

    def _open_memory(self) -> None:
        MemoryDialog(self.service, self).exec()

    def _open_workspace(self) -> None:
        session = self.service.get_session(self.session_id)
        path = session.workspace_path if session else None
        if not path:
            QMessageBox.information(self, "未绑定工作目录", "该 Agent 尚未绑定工作目录。")
            return
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(path)):
            QMessageBox.warning(self, "打开失败", f"无法打开目录：{path}")

    def _set_status(self, status: str) -> None:
        labels = {
            "idle": "空闲", "running": "执行中", "tool": "调用工具",
            "queued": "排队", "paused": "已暂停", "failed": "失败", "ended": "已结束",
        }
        self.status_badge.setText(labels.get(status, status or "未知"))
        colors = {
            "running": ("#fff3cd", "#8a5a00"), "tool": ("#e8f0fe", "#1a4d8f"),
            "paused": ("#f3e8ff", "#6b21a8"), "failed": ("#fde8e8", "#a40000"),
            "idle": ("#e8f5e9", "#1b5e20"),
        }
        bg, fg = colors.get(status, ("#eeeeee", "#333333"))
        self.status_badge.setStyleSheet(
            f"background:{bg};color:{fg};border-radius:10px;padding:3px 10px;font-weight:600"
        )

    def _load_messages(self) -> None:
        self.chat.setHtml(self._render_messages(self.service.messages(self.session_id)))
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
            parts.append(
                f'<div class="msg {cls}"><div class="role">{html.escape(label)}</div>'
                f"<pre>{html.escape(message.content or '')}</pre></div>"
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
        for call in self.service.tool_calls(self.session_id):
            self._upsert_tool(call)

    def _upsert_tool(self, call) -> None:
        row = self._tool_rows.get(call.call_id)
        if row is None:
            row = self.tools.rowCount()
            self.tools.insertRow(row)
            self._tool_rows[call.call_id] = row
        values = [
            call.tool_name, call.status,
            "" if call.exit_code is None else str(call.exit_code),
            "" if call.duration_ms is None else f"{call.duration_ms} ms",
            (call.result_text or call.error or "")[:800],
        ]
        for col, value in enumerate(values):
            self.tools.setItem(row, col, QTableWidgetItem(str(value)))

    def _upsert_tool_dict(self, data: dict[str, Any]) -> None:
        call_id = data.get("call_id")
        if not call_id:
            return
        row = self._tool_rows.get(call_id)
        if row is None:
            row = self.tools.rowCount()
            self.tools.insertRow(row)
            self._tool_rows[call_id] = row
        values = [
            data.get("tool_name", ""), data.get("status", ""),
            "" if data.get("exit_code") is None else str(data.get("exit_code")),
            "" if data.get("duration_ms") is None else f"{data.get('duration_ms')} ms",
            (data.get("result_text") or data.get("error") or "")[:800],
        ]
        for col, value in enumerate(values):
            self.tools.setItem(row, col, QTableWidgetItem(str(value)))

    def _refresh_task(self) -> None:
        tasks = self.service.list_tasks(session_id=self.session_id)
        if not tasks:
            self.task_label.setText("暂无关联任务")
            self._last_task_id = None
            return
        task = tasks[0]
        self._last_task_id = task.id
        budget = self.service.task_budget(task.id)
        usage = budget.usage if budget else {}
        bits = [
            f"<b>{html.escape(task.title)}</b>",
            f"状态：{html.escape(task.status)}",
            f"任务：{html.escape(task.id)}",
            f"工具 {usage.get('tool_calls', 0)} · 模型 {usage.get('model_calls', 0)} · "
            f"Token {usage.get('total_tokens', 0)} · {usage.get('wall_seconds', 0)}s",
        ]
        if budget and budget.blocked:
            bits.append(f"<span style='color:#a40000'>预算阻断：{html.escape(budget.reason())}</span>")
        if task.progress.get("recovery_required"):
            bits.append("<span style='color:#a05a00'>需要人工恢复</span>")
        self.task_label.setText("<br>".join(bits))

    def _update_buttons(self, status: str) -> None:
        busy = status in ("running", "tool", "queued")
        self.send_button.setEnabled(not busy)
        self.stop_button.setEnabled(busy)
        self.pause_button.setEnabled(bool(self._last_task_id) and not busy)
        self.resume_button.setEnabled(bool(self._last_task_id) and status != "running")

    def _append_log(self, text: str) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        self.event_log.appendPlainText(f"[{stamp}] {text}")
        bar = self.event_log.verticalScrollBar()
        bar.setValue(bar.maximum())

    # ---- actions --------------------------------------------------------
    def _send(self) -> None:
        text = self.input.toPlainText().strip()
        if not text:
            return
        try:
            if self.service.is_supervisor_session(self.session_id):
                self.service.send_supervisor_question(self.session_id, text)
            else:
                self.service.send_message(self.session_id, text)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "发送失败", str(exc))
            return
        self.input.clear()
        self._stream_text = ""
        self._set_status("running")
        self._update_buttons("running")
        self.statusBar().showMessage("已提交，等待模型…")

    def _stop(self) -> None:
        if self.service.stop_session(self.session_id):
            self.statusBar().showMessage("已请求停止当前轮次")
            self._append_log("用户请求停止当前轮次")

    def _pause_task(self) -> None:
        if not self._last_task_id:
            return
        try:
            self.service.pause_task(self._last_task_id, "用户从独立会话窗口暂停")
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "暂停失败", str(exc))
            return
        self._append_log(f"任务已暂停：{self._last_task_id}")
        self._refresh_task()

    def _resume_task(self) -> None:
        if not self._last_task_id:
            return
        task = self.service.get_task(self._last_task_id)
        action = None
        percent = 50
        if task is not None and task.progress.get("budget_blocked"):
            dialog = BudgetRecoveryDialog(
                str(task.progress.get("budget_block_reason") or "该任务已达到预算上限。"),
                self,
            )
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            action, percent = dialog.choice()

        async def run() -> None:
            try:
                await self.service.resume_task(
                    self._last_task_id, budget_action=action, budget_percent=percent,
                )
                self._append_log(f"任务已恢复：{self._last_task_id}")
            except Exception as exc:  # noqa: BLE001
                QMessageBox.warning(self, "恢复失败", str(exc))
            self._refresh_task()
        asyncio.create_task(run())

    def _cancel_task(self) -> None:
        if not self._last_task_id:
            return
        if QMessageBox.question(self, "取消任务", "取消该任务并停止相关协作？") != QMessageBox.StandardButton.Yes:
            return
        self.service.cancel_task(self._last_task_id, "用户从独立会话窗口取消")
        self._append_log(f"任务已取消：{self._last_task_id}")
        self._refresh_task()

    # ---- events ---------------------------------------------------------
    def _on_event(self, event: RuntimeEvent) -> None:
        if event.session_id != self.session_id:
            return
        try:
            self._dispatch_event(event)
        except Exception as exc:  # noqa: BLE001
            self.statusBar().showMessage(f"事件处理失败：{exc}")

    def _dispatch_event(self, event: RuntimeEvent) -> None:
        kind = event.kind
        data = event.data
        if kind == "assistant_delta":
            self._stream_text += str(data.get("text") or "")
            self.chat.setHtml(self._render_messages(self.service.messages(self.session_id), self._stream_text))
            self._scroll_bottom()
        elif kind == "message_added":
            self._stream_text = ""
            self._load_messages()
            self._scroll_bottom()
        elif kind == "turn_started":
            self._set_status("running")
            self._update_buttons("running")
            self._append_log(f"轮次开始：{data.get('trigger', '')}")
        elif kind == "turn_finished":
            status = str(data.get("status") or "")
            self._set_status("paused" if data.get("budget_stop") else "idle")
            self._update_buttons("paused" if data.get("budget_stop") else "idle")
            self._append_log(f"轮次结束：{status}" + ("（预算暂停）" if data.get("budget_stop") else ""))
            self._load_messages()
            self._refresh_task()
        elif kind == "session_status":
            status = str(data.get("status") or "")
            self._set_status(status)
            self._update_buttons(status)
        elif kind == "tool_call":
            self._upsert_tool_dict(data.get("tool_call", {}))
            call = data.get("tool_call", {})
            self._append_log(f"调用工具 {call.get('tool_name')}：{self._brief_args(call.get('args'))}")
            self._set_status("tool")
        elif kind == "tool_result":
            call = data.get("tool_call", {})
            self._upsert_tool_dict(call)
            self._append_log(
                f"工具 {call.get('tool_name')} → {call.get('status')} "
                f"exit={call.get('exit_code')} {str(call.get('result_text') or call.get('error') or '')[:300]}"
            )
        elif kind == "delivery":
            self._append_log(f"投递 {data.get('status')}：{data.get('delivery_id')}")
        elif kind == "collaboration":
            self._append_log(f"协作 {data.get('status')}")
        elif kind == "task":
            self._append_log(f"任务状态：{data.get('status')} {data.get('reason', '')}")
            self._refresh_task()
        elif kind == "tool_effect":
            self._append_log(f"副作用审计：{data.get('tool_name')} {data.get('status')}")
        elif kind == "error":
            self._append_log(f"错误：{data.get('message')}")
            self.statusBar().showMessage(str(data.get("message") or "运行时错误"))

    @staticmethod
    def _brief_args(args: Any) -> str:
        if not isinstance(args, dict):
            return str(args)[:200]
        for key in ("command", "path", "query"):
            if args.get(key):
                return str(args[key])[:200]
        return str(args)[:200]

    def _scroll_bottom(self) -> None:
        # Defer one event-loop tick: after setHtml the viewport layout is not
        # final yet, and setting maximum immediately can leave the latest
        # message just below the visible area.
        def apply() -> None:
            bar = self.chat.verticalScrollBar()
            bar.setValue(bar.maximum())

        QTimer.singleShot(0, apply)

    # ---- lifecycle ------------------------------------------------------
    def eventFilter(self, obj, event):
        if obj is self.input and event.type() == QEvent.Type.KeyPress:
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not (
                event.modifiers() & Qt.KeyboardModifier.ShiftModifier
            ):
                self._send()
                return True
        return super().eventFilter(obj, event)

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self._closing:
            self._closing = True
            self._timer.stop()
            try:
                self.bridge.event_received.disconnect(self._on_event)
            except (RuntimeError, TypeError):
                pass
            self.closed.emit(self.session_id)
        event.accept()
