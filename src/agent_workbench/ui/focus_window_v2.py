from __future__ import annotations

import logging
import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QCloseEvent, QGuiApplication
from PySide6.QtWidgets import (
    QFileDialog,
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
from agent_workbench.ui.execution_status_bar import FloatingExecutionStatusBar
from agent_workbench.ui.i18n import status_text, t
from agent_workbench.ui.icons import icon


class FocusWindowV2(QWidget):
    closed = Signal(str)
    open_supervisor = Signal(str)
    open_memory_center = Signal(str)

    def __init__(self, service: AppService, bridge: UiBridge, session_id: str):
        super().__init__()
        self.service = service
        self.bridge = bridge
        self.session_id = session_id
        self._stream_text = ""
        self._peer_ids: set[str] = set()
        self._workspace_required_at: dict[str, float] = {}
        self.setWindowTitle(t("会话", "Session"))
        self.resize(1180, 820)
        self.setMinimumSize(980, 660)
        # The shell is zoomed, so the design height (820) can exceed the usable
        # desktop; shrink the client area instead of hiding the composer.
        screen = self.screen() or QGuiApplication.primaryScreen()
        if screen is not None:
            available = screen.availableGeometry()
            self.resize(
                min(1180, available.width()),
                min(820, max(660, available.height() - 48)),
            )
        self._build()
        self.bridge.event_received.connect(self._on_event)
        self.status_bar.open_details_requested.connect(self._open_inspector)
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
        self.chat.error_action_requested.connect(self._on_error_action)
        self.chat.continue_requested.connect(self._on_bubble_continue)
        self.status_bar = FloatingExecutionStatusBar(self.bridge, self)
        self.status_bar.set_maximum_width(820)
        srow = QHBoxLayout()
        srow.setContentsMargins(18, 2, 18, 0)
        srow.addStretch(1)
        srow.addWidget(self.status_bar, 20)
        srow.addStretch(1)
        cl.addLayout(srow)
        wrap = QWidget()
        wl = QVBoxLayout(wrap)
        wl.setContentsMargins(18, 2, 18, 10)
        wl.setSpacing(3)
        self.composer = Composer()
        self.composer.setMaximumWidth(820)
        self.composer.submitted.connect(self._send)
        self.composer.bind_stop(self.bridge, self.service.stop_session)
        self.composer.project_clicked.connect(self._on_project_clicked)
        self.composer.workspace_chosen.connect(self._on_workspace_chosen)
        self.composer.permission_action.connect(self._on_permission_action)
        self.composer.memory_grant_requested.connect(self._on_memory_grant_requested)
        self.composer.memory_center_requested.connect(self.open_memory_center.emit)
        self.composer.memory_settings_requested.connect(self._open_settings)
        self.composer.memory_inherit_requested.connect(self._on_memory_inherit_requested)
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
        grants = self.service.session_permission_grants(session.id)
        self.inspector.set_session(session, grants)
        self.inspector.set_task(task, budget)
        self.status_bar.set_session(session)
        self.composer.set_context(session.model_display_name, session.workspace_path or "", session.permissions or {})
        self.composer.set_project_context(session.workspace_path or "", session.permissions or {}, grants)
        self.composer.set_memory_context(**self._memory_context_for())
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
        self._restore_latest_error()

    def _restore_latest_error(self) -> None:
        getter = getattr(self.service, "latest_turn_error", None)
        if not callable(getter):
            logging.debug("service.latest_turn_error unavailable; skipping error card restore")
            return
        try:
            latest = getter(self.session_id)
        except Exception:  # noqa: BLE001
            logging.debug("latest_turn_error lookup failed", exc_info=True)
            return
        if not isinstance(latest, dict):
            return
        payload = latest.get("payload")
        if not isinstance(payload, dict):
            payload = dict(latest)
        self.chat.add_error_card(payload)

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

    # ---- error card recovery actions ------------------------------------

    def _on_error_action(self, action: str, context: dict) -> None:
        sid = context.get("session_id") or self.session_id
        turn_id = context.get("turn_id")
        try:
            if action in ("open_model_settings", "compress_or_switch"):
                # Focus window has no dedicated profile dialog; the real
                # settings entry it owns is the settings dialog.
                self._open_settings()
            elif action == "retry_turn":
                self._retry_turn(sid, turn_id)
            elif action == "continue_new_request":
                self._continue_new_request(sid, turn_id)
            elif action == "inspect_logs":
                # No standalone logs panel; the card already copied diagnostics.
                pass
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, t("操作失败", "Action failed"), str(exc))

    def _on_bubble_continue(self, metadata: dict) -> None:
        turn_id = metadata.get("turn_id") if isinstance(metadata, dict) else None
        self._continue_new_request(self.session_id, turn_id)

    def _find_user_text(self, sid: str, turn_id: str | None) -> str:
        try:
            messages = self.service.messages(sid)
        except Exception:  # noqa: BLE001
            return ""
        if turn_id:
            for msg in reversed(messages):
                if getattr(msg, "role", "") == "user" and str(getattr(msg, "turn_id", "") or "") == str(turn_id):
                    return str(getattr(msg, "content", "") or "")
        for msg in reversed(messages):
            if getattr(msg, "role", "") == "user":
                return str(getattr(msg, "content", "") or "")
        return ""

    def _retry_turn(self, sid: str | None, turn_id: str | None) -> None:
        if not sid:
            return
        lookup = getattr(self.service, "list_turn_errors", None)
        if callable(lookup):
            try:
                for err in lookup(sid):
                    if str(err.get("turn_id") or "") != str(turn_id or ""):
                        continue
                    payload = err.get("payload") or {}
                    if err.get("retryable") is False or payload.get("partial_text_saved"):
                        QMessageBox.warning(
                            self,
                            t("无法自动重试", "Cannot retry"),
                            t(
                                "本轮已保存部分输出，或错误不可重试；请发起新请求。",
                                "Partial output was saved or the error is not retryable; start a fresh request.",
                            ),
                        )
                        return
            except Exception:  # noqa: BLE001
                logging.debug("turn error lookup failed during retry", exc_info=True)
        text = self._find_user_text(sid, turn_id)
        if not text.strip():
            QMessageBox.warning(
                self,
                t("缺少原始请求", "Original prompt unavailable"),
                t("未找到该轮次的原始用户消息，无法自动重试。", "No original user message found for this turn."),
            )
            return
        self.service.send_message(sid, text)
        self._stream_text = ""
        self.composer.set_activity(sid, True)

    def _continue_new_request(self, sid: str | None, turn_id: str | None) -> None:
        if not sid:
            return
        # Fresh request, NOT a resume. The send path has no metadata parameter,
        # so ``continuation_of`` cannot be persisted; the button tooltip already
        # states this is a new request, not a breakpoint resume.
        self.service.send_message(sid, "继续")
        self._stream_text = ""
        self.composer.set_activity(sid, True)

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

    def _open_inspector(self, session_id: str) -> None:
        session = self.service.get_session(session_id)
        if session is not None:
            self.inspector.set_session(session, self.service.session_permission_grants(session_id))
        self.inspector.setVisible(True)

    # ---- workspace & permissions (window layer owns the AppService calls) ----
    def _on_project_clicked(self, session_id: str) -> None:
        session = self.service.get_session(session_id)
        if session is None:
            return
        grants = self.service.session_permission_grants(session.id)
        self.composer.set_project_context(session.workspace_path or "", session.permissions or {}, grants)
        btn = self.composer.project_btn
        pos = btn.mapToGlobal(QPoint(0, btn.height() + 6))
        self.composer.show_project_menu(pos)

    def _on_workspace_chosen(self, session_id: str, action: str) -> None:
        if not session_id:
            return
        if action == "browse":
            path = QFileDialog.getExistingDirectory(
                self, t("选择工作目录", "Choose workspace"), str(Path.home())
            )
            if not path:
                return
            self._apply_workspace(session_id, path)
        else:
            self._apply_workspace(session_id, None)

    def _apply_workspace(self, session_id: str, path: str | None) -> None:
        try:
            self.service.set_session_workspace(session_id, path)
        except ValueError as exc:
            QMessageBox.warning(self, t("无法切换工作目录", "Cannot switch workspace"), str(exc))
            return
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, t("无法切换工作目录", "Cannot switch workspace"), str(exc))
            return
        self.refresh()

    def _on_permission_action(self, session_id: str, permission: str, grant: bool) -> None:
        if not session_id:
            return
        try:
            if grant:
                self.service.authorize_session_permission(session_id, permission)
            else:
                self.service.revoke_session_permission(session_id, permission)
        except ValueError as exc:
            QMessageBox.warning(self, t("权限变更失败", "Permission change failed"), str(exc))
            return
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, t("权限变更失败", "Permission change failed"), str(exc))
            return
        self.refresh()

    # ---- long-term memory (M2) -----------------------------------------
    @staticmethod
    def _fmt_memory_time(value: str | None) -> str:
        if not value:
            return "—"
        try:
            dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            return dt.strftime("%m-%d %H:%M")
        except Exception:
            return str(value)[:16]

    def _memory_context_for(self) -> dict:
        sid = self.session_id
        settings = self.service.memory_settings()
        space = self.service.ensure_memory_space("session", owner_id=sid)
        entries = self.service.list_memory_entries(space["id"], include_deleted=False)
        grants = [
            g for g in self.service.list_memory_grants(session_id=sid, include_revoked=False)
            if g["permission"] == "read"
        ]
        last_updated = max((str(e.get("updated_at") or "") for e in entries), default="")
        return {
            "session_id": sid,
            "space_id": space["id"],
            "space_kind": "session",
            "space_name": self.name.text() or sid[:8],
            "auto_record": bool(settings.get("auto_record", True)),
            "authorized": self.service.memory_authorized(sid),
            "grants": grants,
            "entry_count": len(entries),
            "last_updated": self._fmt_memory_time(last_updated),
        }

    def _on_memory_grant_requested(self, session_id: str, space_id: str, mode: str) -> None:
        from agent_workbench.ui.memory_center import GrantDialog

        dialog = GrantDialog(
            self.service, self,
            preset_session_id=session_id, preset_space_id=space_id or None,
        )
        idx = dialog.mode.findData(mode)
        if idx >= 0:
            dialog.mode.setCurrentIndex(idx)
        if not dialog.exec():
            return
        values = dialog.values()
        try:
            self.service.grant_memory_access(
                values["session_id"], values["space_id"], values["permission"],
                values["mode"], ttl_seconds=values["ttl_seconds"], reason=values["reason"],
            )
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, t("授权失败", "Grant failed"), str(exc))
            return
        self.refresh()

    def _open_settings(self) -> None:
        from agent_workbench.ui.dialogs_v2 import SettingsDialog

        SettingsDialog(self.service, self).exec()

    def _on_memory_inherit_requested(self, session_id: str, space_id: str) -> None:
        from agent_workbench.ui.memory_center import InheritDialog

        source = self.service.get_memory_space(space_id) if space_id else None
        if source is None and session_id:
            source = self.service.ensure_memory_space("session", owner_id=session_id)
        if source is None:
            return
        ids = [e["id"] for e in self.service.list_memory_entries(source["id"], include_deleted=False)]
        if not ids:
            QMessageBox.information(
                self, t("无可迁移条目", "No entries"), t("该空间暂无条目。", "This space has no entries.")
            )
            return
        dialog = InheritDialog(self.service, source, ids, self)
        if not dialog.exec():
            return
        asyncio.create_task(self._run_inherit(dialog))

    async def _run_inherit(self, dialog) -> None:
        try:
            result = await self.service.inherit_memory_entries(
                dialog.source["id"], dialog.target_id,
                entry_ids=dialog.selected_ids, mode=str(dialog.mode.currentData()),
            )
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, t("迁移失败", "Migration failed"), str(exc))
            return
        QMessageBox.information(
            self, t("迁移完成", "Migration done"),
            t(
                f"新增 {result['copied']} 条 · 跳过 {result['skipped']} 条 · 转移 {result['transferred']} 条",
                f"Added {result['copied']} · skipped {result['skipped']} · transferred {result['transferred']}",
            ),
        )
        self.refresh()

    def _prompt_workspace_required(self, session_id: str) -> None:
        now = time.monotonic()
        last = self._workspace_required_at.get(session_id, 0.0)
        if now - last < 60:
            return
        self._workspace_required_at[session_id] = now
        box = QMessageBox(self)
        box.setWindowTitle(t("需要项目文件夹", "Project folder needed"))
        box.setText(t("该任务需要访问项目文件，请选择项目文件夹。", "This task needs access to project files. Choose a project folder."))
        choose = box.addButton(t("选择文件夹", "Choose folder"), QMessageBox.ButtonRole.AcceptRole)
        box.addButton(t("取消", "Cancel"), QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is not choose:
            return
        path = QFileDialog.getExistingDirectory(
            self, t("选择工作目录", "Choose workspace"), str(Path.home())
        )
        if not path:
            return
        try:
            self.service.set_session_workspace(session_id, path, reason="workspace_required prompt")
        except ValueError as exc:
            QMessageBox.warning(self, t("无法切换工作目录", "Cannot switch workspace"), str(exc))
            return
        QMessageBox.information(
            self, t("已选择", "Folder selected"), t("将在下一轮生效。", "It takes effect on the next turn.")
        )
        self.refresh()

    def _on_event(self, event: RuntimeEvent) -> None:
        self.status_bar.feed(event)
        if event.session_id != self.session_id:
            if event.kind in PEER_SIGNAL_EVENTS and event.session_id in self._peer_ids:
                self._refresh_peer_status()
            return
        if event.kind == "assistant_delta":
            self._stream_text += str(event.data.get("text") or "")
            self.chat.update_stream(self._stream_text)
        elif event.kind == "turn_error":
            payload = dict(event.data.get("payload") or event.data)
            payload.setdefault("turn_id", event.data.get("turn_id"))
            self.chat.add_error_card(payload)
        elif event.kind == "assistant_interrupted":
            # Partial output was persisted and rendered through message_added;
            # refresh the existing bubble badge, never insert a second message.
            self.refresh()
        elif event.kind in ("message_added", "tool_call", "tool_result", "turn_finished"):
            self._stream_text = ""
            self.refresh()
        elif event.kind == "session_status":
            self.refresh()
        elif event.kind in (
            "session_workspace_changed",
            "session_permission_granted",
            "session_permission_revoked",
        ):
            self.refresh()
        elif event.kind == "workspace_required":
            self._prompt_workspace_required(self.session_id)
        if event.kind in PEER_SIGNAL_EVENTS:
            self._refresh_peer_status()

    def closeEvent(self, event: QCloseEvent) -> None:
        try:
            self.bridge.event_received.disconnect(self._on_event)
        except Exception:
            pass
        for signal, slot in (
            (self.composer.memory_grant_requested, self._on_memory_grant_requested),
            (self.composer.memory_inherit_requested, self._on_memory_inherit_requested),
        ):
            try:
                signal.disconnect(slot)
            except Exception:
                pass
        self.closed.emit(self.session_id)
        super().closeEvent(event)
