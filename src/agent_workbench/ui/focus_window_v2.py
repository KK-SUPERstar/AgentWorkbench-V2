from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from agent_workbench.application.service import AppService
from agent_workbench.runtime.events import RuntimeEvent
from agent_workbench.ui.bridge import UiBridge
from agent_workbench.ui.components import (
    ChatView,
    Composer,
    PEER_SIGNAL_EVENTS,
    PeerStatusPill,
    Pill,
    RouteBadge,
    RunInspector,
    SectionLabel,
)
from agent_workbench.ui.design import colors, connect_theme, theme_bus
from agent_workbench.ui.i18n import status_text, t
from agent_workbench.ui.icons import icon


class FocusWindowV2(QWidget):
    closed = Signal(str)
    open_supervisor = Signal(str)

    def __init__(self, service: AppService, bridge: UiBridge, session_id: str):
        super().__init__()
        self.service = service
        self.bridge = bridge
        self.session_id = session_id
        self._stream_text = ""
        self._peer_ids: set[str] = set()
        self.setWindowTitle(t("会话", "Session"))
        self.resize(1180, 820)
        self.setMinimumSize(980, 660)
        self._build()
        self.bridge.event_received.connect(self._on_event)
        connect_theme(self, self._restyle)
        self.refresh()

    def _build(self) -> None:
        self.setObjectName("AppRoot")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.left = QWidget()
        self.left.setObjectName("Sidebar")
        self.left.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.left.setFixedWidth(248)
        ll = QVBoxLayout(self.left)
        ll.setContentsMargins(14, 14, 14, 12)
        ll.setSpacing(9)
        top = QHBoxLayout()
        self.avatar = QLabel("--")
        self.avatar.setFixedSize(42, 42)
        self.avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        top.addWidget(self.avatar)
        name_col = QVBoxLayout()
        name_col.setSpacing(1)
        self.name = QLabel("—")
        self.name.setStyleSheet("font-size:13px;font-weight:700;")
        self.sub = QLabel("—")
        self.sub.setStyleSheet(f"color:{colors()['text_3']};font-size:9px;")
        name_col.addWidget(self.name)
        name_col.addWidget(self.sub)
        top.addLayout(name_col, 1)
        ll.addLayout(top)
        self.route = RouteBadge("pydantic_ai")
        ll.addWidget(self.route)
        self.status = Pill(status_text("idle"), "idle")
        ll.addWidget(self.status)
        ll.addSpacing(4)
        ll.addWidget(SectionLabel(t("当前任务", "Current task")))
        self.task = QLabel(t("暂无关联任务", "No linked task"))
        self.task.setWordWrap(True)
        self.task.setStyleSheet(f"color:{colors()['text_2']};font-size:10px;")
        ll.addWidget(self.task)
        ll.addWidget(SectionLabel(t("会话", "Sessions")))
        self.session_note = QLabel("")
        self.session_note.setWordWrap(True)
        self.session_note.setStyleSheet(f"color:{colors()['text_3']};font-size:9px;")
        ll.addWidget(self.session_note)
        ll.addStretch(1)
        ll.addWidget(SectionLabel(t("权限", "Permissions")))
        self.perms = QLabel("—")
        self.perms.setWordWrap(True)
        self.perms.setStyleSheet(f"color:{colors()['text_2']};font-size:9px;")
        ll.addWidget(self.perms)
        self.supervise = QPushButton(t("监督此会话", "Supervise this session"))
        self.supervise.clicked.connect(lambda: self.open_supervisor.emit(self.session_id))
        ll.addWidget(self.supervise)
        root.addWidget(self.left)

        center = QWidget()
        cl = QVBoxLayout(center)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        head = QWidget()
        head.setFixedHeight(54)
        head.setStyleSheet(f"border-bottom:1px solid {colors()['line_soft']};")
        hl = QHBoxLayout(head)
        hl.setContentsMargins(20, 0, 16, 0)
        self.thread = QLabel("—")
        self.thread.setStyleSheet("font-size:12px;font-weight:650;")
        self.thread_meta = QLabel("")
        self.thread_meta.setStyleSheet(f"color:{colors()['text_3']};font-size:9.5px;")
        hl.addWidget(self.thread)
        hl.addWidget(self.thread_meta)
        hl.addStretch(1)
        self.peer = PeerStatusPill()
        hl.addWidget(self.peer)
        self.pin = Pill(t("本地执行", "Local"), "idle")
        hl.addWidget(self.pin)
        cl.addWidget(head)
        self.chat = ChatView()
        cl.addWidget(self.chat, 1)
        wrap = QWidget()
        wl = QVBoxLayout(wrap)
        wl.setContentsMargins(18, 2, 18, 10)
        wl.setSpacing(3)
        self.composer = Composer()
        self.composer.setMaximumWidth(820)
        self.composer.submitted.connect(self._send)
        self.composer.bind_stop(self.bridge, self.service.stop_session)
        crow = QHBoxLayout()
        crow.setContentsMargins(0, 0, 0, 0)
        crow.addStretch(1)
        crow.addWidget(self.composer, 20)
        crow.addStretch(1)
        wl.addLayout(crow)
        hint = QLabel(t("独立窗口 focus 模式 · 关闭窗口不停止任务", "Focus mode · closing the window does not stop the task"))
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hint.setStyleSheet(f"color:{colors()['text_3']};font-size:9px;")
        wl.addWidget(hint)
        cl.addWidget(wrap)
        root.addWidget(center, 1)

        self.inspector = RunInspector()
        self.inspector.setFixedWidth(300)
        self.inspector.close_btn.setVisible(False)
        self.inspector.pause.clicked.connect(self._pause)
        self.inspector.stop.clicked.connect(self._stop)
        root.addWidget(self.inspector)

    def _restyle(self) -> None:
        c = colors()
        self.avatar.setStyleSheet(f"background:{c['purple_soft']};color:{c['purple']};border-radius:21px;font-weight:700;font-size:12px;")

    def refresh(self) -> None:
        session = self.service.get_session(self.session_id)
        if session is None:
            self.close()
            return
        self.setWindowTitle(f"{session.name} · AgentWorkbench")
        self.name.setText(session.name)
        self.sub.setText(session.model_display_name)
        initials = "".join([p[:1] for p in session.name.replace("_", " ").split()[:2]]).upper() or "A"
        self.avatar.setText(initials[:2])
        self.avatar.setStyleSheet(
            f"background:{colors()['purple_soft']};color:{colors()['purple']};border-radius:21px;font-weight:700;font-size:12px;"
        )
        self.route.adapter_type = session.adapter_type
        self.route.refresh()
        tone = {"running": "live", "tool": "live", "failed": "error", "paused": "warning"}.get(session.status, "idle")
        self.status.set_tone(tone, status_text(session.status))
        self._refresh_peer_status()
        self.thread.setText(session.name)
        self.thread_meta.setText(f"· {session.adapter_type} · {session.model_display_name}")
        self.task.setText(self._task_text(session.id))
        self.session_note.setText(
            t("消息与工具调用按 Turn 归组；关闭后任务继续在后台执行。", "Messages and tool calls are grouped by turn; closing keeps the task running.")
        )
        perms = session.permissions or {}
        enabled = [k for k in ("read", "write", "terminal", "dangerous") if perms.get(k)]
        self.perms.setText("  ·  ".join(enabled) if enabled else "read-only")
        task = self._task_for(session.id)
        budget = self.service.task_budget(task.id) if task else None
        self.inspector.set_session(session)
        self.inspector.set_task(task, budget)
        self.composer.set_context(session.model_display_name, session.workspace_path or "", session.permissions or {})
        self.composer.set_activity(session.id, session.status in ("running", "tool", "queued"))
        self._load_chat()

    def _task_for(self, session_id: str):
        tasks = self.service.list_tasks(session_id=session_id)
        return tasks[0] if tasks else None

    def _refresh_peer_status(self) -> None:
        try:
            signals = self.service.peer_signals(self.session_id)
        except Exception:
            signals = []
        self._peer_ids = {str(item.get("session_id")) for item in signals if item.get("session_id")}
        self.peer.set_signals(signals)

    def _task_text(self, session_id: str) -> str:
        task = self._task_for(session_id)
        if task is None:
            return t("暂无关联任务", "No linked task")
        return f"{task.title}\n{status_text(task.status)} · {(task.goal or '')[:120]}"

    def _load_chat(self) -> None:
        messages = self.service.messages(self.session_id)
        tools = self.service.tool_calls(self.session_id)
        self.chat.set_data(messages, tools, self._stream_text)
        self.chat.scroll_bottom()

    def _send(self, text: str) -> None:
        if not text.strip():
            return
        try:
            self.service.send_message(self.session_id, text)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, t("发送失败", "Send failed"), str(exc))
            return
        self._stream_text = ""
        self.composer.set_activity(self.session_id, True)

    def _pause(self) -> None:
        task = self._task_for(self.session_id)
        if task:
            try:
                self.service.pause_task(task.id, t("用户从独立窗口暂停", "Paused from focus window"))
            except Exception as exc:  # noqa: BLE001
                QMessageBox.critical(self, t("暂停失败", "Pause failed"), str(exc))
            self.refresh()

    def _stop(self) -> None:
        self.service.stop_session(self.session_id)
        self.refresh()

    def _on_event(self, event: RuntimeEvent) -> None:
        if event.session_id != self.session_id:
            if event.kind in PEER_SIGNAL_EVENTS and event.session_id in self._peer_ids:
                self._refresh_peer_status()
            return
        if event.kind == "assistant_delta":
            self._stream_text += str(event.data.get("text") or "")
            self.chat.update_stream(self._stream_text)
        elif event.kind in ("message_added", "tool_call", "tool_result", "turn_finished"):
            self._stream_text = ""
            self.refresh()
        elif event.kind == "session_status":
            self.refresh()
        if event.kind in PEER_SIGNAL_EVENTS:
            self._refresh_peer_status()

    def closeEvent(self, event: QCloseEvent) -> None:
        try:
            self.bridge.event_received.disconnect(self._on_event)
        except Exception:
            pass
        self.closed.emit(self.session_id)
        super().closeEvent(event)
