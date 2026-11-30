"""FloatingExecutionStatusBar — 运行状态悬浮条（主工作台 / FocusWindow 共用同一类）。

边界（见 ``docs/design/ui-v3-chat/status-bar/DESIGN.md``）：
- 只做运行状态 UI；不订阅总线、不新建停止/会话状态机；
- 停止态复用 ``UiBridge.is_stopping`` / ``stop_state_changed``；
- 状态缓存仅内存（``_states`` 按 session_id 有界），不持久化；
- 不伪造进度百分比、不渲染等待授权态（无真实事件来源）。
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from agent_workbench.domain.entities import Session
from agent_workbench.runtime.events import RuntimeEvent
from agent_workbench.ui.i18n import t
from agent_workbench.ui.icons import icon

# ---- UI 状态（与 DESIGN.md §3 映射表对应；WAITING_APPROVAL / INTERRUPTED 预留） ----
IDLE = "idle"
THINKING = "thinking"
GENERATING = "generating"
TOOL_RUNNING = "tool_running"
STOPPING = "stopping"
COMPLETED = "completed"
FAILED = "failed"
INTERRUPTED = "interrupted"  # 预留：worker 当前无 emitter
WAITING_APPROVAL = "waiting_approval"  # 预留：本轮永不进入

_ACTIVE_STATES = {THINKING, GENERATING, TOOL_RUNNING, STOPPING}

# ---- DESIGN.md §6 固定浅色卡配色（不跟随工作台深色主题） ----
CARD_BG = "#FFFFFF"
TEXT_MAIN = "#202124"
TEXT_AUX = "#777777"
BORDER = "#E8EAED"
SUCCESS = "#679900"
RUN_ICON_BG = "#EDF4E2"
ERROR = "#D93025"
WAITING = "#D97706"
NEUTRAL_BG = "#F1F3F6"
STOP_BG = "#FDF3E7"
ERROR_BG = "#FCEBEA"
PULSE_BG = "#F7FAF1"

_ROUTE_NAMES = {
    "pydantic_ai": "API Agent",
    "web_playwright": "Web Agent",
    "codex": "Codex Agent",
    "a2a": "A2A Agent",
}

# state -> (icon name, icon color, icon badge bg)
_STATE_META: dict[str, tuple[str, str, str]] = {
    THINKING: ("brain", "#4E5866", NEUTRAL_BG),
    GENERATING: ("zap", SUCCESS, RUN_ICON_BG),
    TOOL_RUNNING: ("terminal", "#4E5866", NEUTRAL_BG),
    STOPPING: ("stop", WAITING, STOP_BG),
    COMPLETED: ("check", SUCCESS, RUN_ICON_BG),
    FAILED: ("alert", ERROR, ERROR_BG),
    INTERRUPTED: ("clock", TEXT_AUX, NEUTRAL_BG),
    IDLE: ("clock", TEXT_AUX, NEUTRAL_BG),
}

_BADGE_TEXT: dict[str, str] = {
    THINKING: t("思考", "Thinking"),
    GENERATING: t("生成", "Generating"),
    TOOL_RUNNING: t("工具", "Tool"),
    STOPPING: t("停止中", "Stopping"),
    COMPLETED: t("完成", "Done"),
    FAILED: t("失败", "Failed"),
    INTERRUPTED: t("中断", "Interrupted"),
}

_TITLE: dict[str, str] = {
    THINKING: t("思考中…", "Thinking…"),
    GENERATING: t("正在生成回复", "Generating reply"),
    TOOL_RUNNING: t("执行工具", "Running tool"),
    STOPPING: t("正在停止", "Stopping"),
    COMPLETED: t("已完成", "Completed"),
    FAILED: t("执行失败", "Failed"),
}

_MAX_CACHE = 32
_COMPLETED_HIDE_MS = 2500


def _empty_state() -> dict[str, Any]:
    return {
        "state": IDLE,
        "title": "",
        "detail": "",
        "agent": "",
        "tool_name": "",
        "tool_args": "",
        "paused": False,
        "has_delta": False,
        "open_tools": {},  # call_id -> {"tool_name": str, "args": str}
        "error": None,
        "updated_at": "",
    }


def _args_summary(args: Any, *, truncate: bool = True) -> str:
    if not isinstance(args, dict):
        return ""
    parts: list[str] = []
    for key, value in list(args.items())[:2]:
        raw = str(value)
        if truncate and len(raw) > 20:
            raw = raw[:20] + "…"
        parts.append(f"{key}={raw}")
    summary = " ".join(parts)
    return summary[:48] if truncate else summary[:200]


def _elide(text: str, limit: int) -> str:
    if not text or len(text) <= limit:
        return text or ""
    return text[: limit - 1] + "…"


class FloatingExecutionStatusBar(QFrame):
    """会话执行状态悬浮条；由窗口转发事件，自身不订阅总线。"""

    open_details_requested = Signal(str)  # 携带 session_id；点击触发，不做停止/暂停

    def __init__(self, bridge: Any = None, parent: QWidget | None = None):
        super().__init__(parent)
        self._bridge = bridge
        self._states: dict[str, dict[str, Any]] = {}
        self._session_id: str | None = None
        self._session: Session | None = None
        self._shown = False
        self._pulse_on = False
        self._state_meta = _STATE_META[IDLE]

        self._done_timer = QTimer(self)
        self._done_timer.setSingleShot(True)
        self._done_timer.setInterval(_COMPLETED_HIDE_MS)
        self._done_timer.timeout.connect(self._on_done_timer)

        self._pulse_timer = QTimer(self)
        self._pulse_timer.setInterval(1200)
        self._pulse_timer.timeout.connect(self._pulse_tick)

        self.setObjectName("ExecutionStatusBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._build_ui()
        self.setMinimumWidth(320)
        self.setFixedHeight(60)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.installEventFilter(self)
        self.setVisible(False)

        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(14)
        shadow.setOffset(0, 1)
        shadow.setColor(QColor(60, 64, 67, 32))
        self.setGraphicsEffect(shadow)

        if bridge is not None:
            bridge.stop_state_changed.connect(self._on_stop_changed)

    # ---- 公开 API -------------------------------------------------------

    def set_maximum_width(self, w: int) -> None:
        """由窗口接线传入宽度上限；组件本身不写死 920/820。"""
        self.setMaximumWidth(w)

    def feed(self, event: RuntimeEvent) -> None:
        """窗口转发事件；先写缓存，再决定是否渲染当前绑定会话。"""
        sid = event.session_id
        if not sid:
            return
        entry = self._states.setdefault(sid, _empty_state())
        entry["updated_at"] = event.timestamp or ""
        self._apply_event(entry, event)
        self._evict()
        if sid == self._session_id:
            self._sync_timers(entry)
            self._render()

    def set_session(self, session: Session | None) -> None:
        """切会话：刷新绑定并从内存缓存恢复；无缓存按 session.status 归一。"""
        self._session = session
        self._session_id = session.id if session is not None else None
        self._done_timer.stop()
        if session is None:
            self._render()
            return
        entry = self._states.setdefault(session.id, _empty_state())
        entry["agent"] = self._resolve_agent(session)
        if entry["state"] in (IDLE, ""):
            self.refresh_from_session(session)
        self._render()

    def forget_session(self, session_id: str) -> None:
        """会话删除时清除其内存缓存；不影响当前条。"""
        self._states.pop(session_id, None)
        if self._session_id == session_id:
            self._session_id = None
            self._render()

    def current_state(self) -> str:
        """当前绑定会话的可视化状态（IDLE 表示隐藏）。"""
        entry = self._states.get(self._session_id) if self._session_id else None
        if entry is None:
            return IDLE
        return self._visual_state(entry)

    def is_shown(self) -> bool:
        """状态条当前是否按状态应显示（与 Qt 离屏可见性无关）。"""
        return self._shown

    def settle(self) -> None:
        """停止呼吸动画并复位图标底色（截图、验收用；不改变状态）。"""
        self._pulse_timer.stop()
        self._pulse_on = False
        self._apply_icon_badge()

    def refresh_from_session(self, session: Session) -> None:
        """按 session.status 归一当前缓存态。"""
        entry = self._states.setdefault(session.id, _empty_state())
        entry["agent"] = self._resolve_agent(session)
        status = str(session.status or "")
        entry["paused"] = status == "paused"
        if status in ("running", "tool", "queued"):
            entry["state"] = THINKING
            entry["title"] = _TITLE[THINKING]
            entry["detail"] = ""
        elif status == "failed":
            entry["state"] = FAILED
            entry["title"] = _TITLE[FAILED]
        elif status == "paused":
            entry["state"] = THINKING
        else:
            entry["state"] = IDLE

    # ---- 内部：事件归一 ---------------------------------------------------

    def _apply_event(self, entry: dict[str, Any], event: RuntimeEvent) -> None:
        kind = event.kind
        data = event.data or {}

        if kind == "turn_started":
            entry["state"] = THINKING
            entry["title"] = _TITLE[THINKING]
            entry["detail"] = ""
            entry["has_delta"] = False
            entry["open_tools"] = {}
            entry["tool_name"] = ""
            entry["tool_args"] = ""
            entry["error"] = None
            entry["paused"] = False
            return

        if kind == "assistant_delta":
            entry["has_delta"] = True
            if entry["state"] in (THINKING, TOOL_RUNNING):
                entry["state"] = GENERATING
                entry["title"] = _TITLE[GENERATING]
                entry["detail"] = ""
            return

        if kind == "tool_call":
            call = data.get("tool_call") or {}
            call_id = str(call.get("call_id") or data.get("call_id") or "")
            tool_name = str(call.get("tool_name") or "")
            args = call.get("args")
            arg_text = _args_summary(args, truncate=False)
            arg_short = _args_summary(args, truncate=True)
            if call_id:
                entry["open_tools"][call_id] = {"tool_name": tool_name, "args": arg_short}
            entry["state"] = TOOL_RUNNING
            entry["tool_name"] = tool_name
            entry["tool_args"] = arg_short
            entry["title"] = _TITLE[TOOL_RUNNING]
            entry["detail"] = " · ".join(part for part in (tool_name, arg_text) if part)
            return

        if kind == "tool_result":
            call = data.get("tool_call") or {}
            call_id = str(call.get("call_id") or data.get("call_id") or "")
            if call_id:
                entry["open_tools"].pop(call_id, None)
            if not entry["open_tools"]:
                entry["state"] = GENERATING if entry["has_delta"] else THINKING
                entry["title"] = _TITLE[entry["state"]]
                entry["detail"] = ""
                entry["tool_name"] = ""
                entry["tool_args"] = ""
            return

        if kind == "turn_finished":
            status = str(data.get("status") or "")
            if status == "completed":
                entry["state"] = COMPLETED
                entry["title"] = _TITLE[COMPLETED]
                entry["detail"] = ""
                entry["error"] = None
            elif status == "failed":
                entry["state"] = FAILED
                entry["title"] = _TITLE[FAILED]
                error = str(data.get("error") or "")
                entry["detail"] = error.splitlines()[0] if error else ""
                entry["error"] = error
            elif status == "interrupted":
                entry["state"] = INTERRUPTED  # 预留；当前无 emitter
            else:
                # cancelled：用户停止 / 预算暂停；不映射 INTERRUPTED。
                # 停止确认由 bridge 清除 _stopping 后按终态收敛。
                entry["paused"] = bool(data.get("budget_stop"))
                entry["state"] = IDLE
            entry["open_tools"] = {}
            return

        if kind == "session_status":
            status = str(data.get("status") or "")
            if status == "paused":
                entry["paused"] = True
            elif status in ("idle", "ended"):
                if entry["state"] not in (FAILED, COMPLETED):
                    entry["state"] = IDLE
                entry["paused"] = False
            elif status == "failed":
                if entry["state"] != FAILED:
                    entry["state"] = FAILED
            elif status in ("running", "tool", "queued"):
                if entry["state"] == IDLE:
                    entry["state"] = THINKING
                    entry["title"] = _TITLE[THINKING]
            return

        if kind == "codex_approval":
            # 审批结果通知，不是阻塞等待态；不进入等待授权 UI（DESIGN §7.1）。
            return

        if kind == "adapter_retry":
            attempt = data.get("attempt")
            delay = data.get("delay_s")
            message_zh = str(data.get("message_zh") or "")
            parts: list[str] = []
            if attempt is not None:
                parts.append(t(f"第 {attempt} 次重试", f"Retry {attempt}"))
            if message_zh:
                parts.append(message_zh)
            entry["state"] = THINKING
            entry["title"] = " · ".join(parts) or t("重试中", "Retrying")
            if delay is not None:
                try:
                    seconds = int(round(float(delay)))
                except (TypeError, ValueError):
                    seconds = None
                entry["detail"] = t(f"等待 {seconds} 秒", f"waiting {seconds}s") if seconds is not None else ""
            else:
                entry["detail"] = ""
            entry["error"] = None
            return

        if kind == "error":
            message = str(data.get("message") or "")
            entry["error"] = message
            if entry["state"] in _ACTIVE_STATES:
                entry["detail"] = message
            return

        # assistant_done / session_connection / message_added 等：不改状态。

    def _resolve_agent(self, session: Session) -> str:
        snap = getattr(session, "agent_snapshot", None) or {}
        name = str(snap.get("name") or "").strip()
        if name:
            return name
        session_name = str(getattr(session, "name", "") or "").strip()
        if session_name:
            return session_name
        adapter = str(getattr(session, "adapter_type", "") or "")
        return _ROUTE_NAMES.get(adapter, adapter or "Agent")

    def _evict(self) -> None:
        if len(self._states) <= _MAX_CACHE:
            return
        oldest = sorted(self._states.items(), key=lambda kv: kv[1].get("updated_at") or "")
        for sid, _ in oldest[: len(self._states) - _MAX_CACHE]:
            self._states.pop(sid, None)

    # ---- 内部：停止态 / 定时器 ---------------------------------------------

    def _on_stop_changed(self, session_id: str) -> None:
        if session_id == self._session_id:
            self._render()

    def _sync_timers(self, entry: dict[str, Any]) -> None:
        if entry["state"] == COMPLETED and self._session_id:
            self._done_timer.start()
        else:
            self._done_timer.stop()

    def _on_done_timer(self) -> None:
        # COMPLETED 约 2.5s 后隐藏；缓存态保留，新事件到来时重新显示。
        self._done_timer.stop()
        self._hide_bar()

    # ---- 内部：渲染 --------------------------------------------------------

    def _build_ui(self) -> None:
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(10)

        self.icon_badge = QLabel()
        self.icon_badge.setFixedSize(36, 36)
        self.icon_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.icon_badge, 0, Qt.AlignmentFlag.AlignVCenter)

        mid = QVBoxLayout()
        mid.setContentsMargins(0, 0, 0, 0)
        mid.setSpacing(1)

        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(8)
        self.agent_label = QLabel()
        self.agent_label.setStyleSheet(f"color:{TEXT_MAIN};font-size:12.5px;font-weight:700;")
        self.title_label = QLabel()
        self.title_label.setStyleSheet(f"color:{TEXT_MAIN};font-size:13.5px;font-weight:600;")
        top_row.addWidget(self.agent_label)
        top_row.addWidget(self.title_label)
        top_row.addStretch(1)
        mid.addLayout(top_row)

        self.detail_label = QLabel()
        self.detail_label.setStyleSheet(f"color:{TEXT_AUX};font-size:11.5px;")
        mid.addWidget(self.detail_label)
        lay.addLayout(mid, 1)

        self.badge = QLabel()
        self.badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.badge.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        lay.addWidget(self.badge, 0, Qt.AlignmentFlag.AlignVCenter)

        self._apply_card_style()

    def _apply_card_style(self) -> None:
        # 注意：此 PySide6 版本上 `#id`/`QFrame#id` 选择器不绘制卡片背景，
        # 使用挂在控件上的无选择器属性块（与渲染实测一致）。
        self.setStyleSheet(
            f"background:{CARD_BG};border:1px solid {BORDER};border-radius:12px;"
        )

    def _visual_state(self, entry: dict[str, Any]) -> str:
        state = entry["state"]
        if self._bridge is not None and self._session_id:
            if self._bridge.is_stopping(self._session_id) and state in (
                THINKING,
                GENERATING,
                TOOL_RUNNING,
                COMPLETED,
            ):
                return STOPPING
        return state

    def _render(self) -> None:
        sid = self._session_id
        entry = self._states.get(sid) if sid else None
        if entry is None:
            self._hide_bar()
            return

        state = self._visual_state(entry)
        if state == IDLE:
            self._hide_bar()
            return

        agent = str(entry.get("agent") or "")
        title = str(entry.get("title") or _TITLE.get(state, ""))
        detail = str(entry.get("detail") or "")
        if state == STOPPING:
            title = _TITLE[STOPPING]
            detail = ""

        self.agent_label.setText(agent)
        self.title_label.setText(_elide(title, 32))
        self.detail_label.setText(_elide(detail, 56))

        self._state_meta = _STATE_META.get(state, _STATE_META[IDLE])
        self._apply_icon_badge()

        badge_text = _BADGE_TEXT.get(state, "")
        if entry.get("paused"):
            badge_text = (badge_text + " · " if badge_text else "") + t("已暂停", "Paused")
        self.badge.setText(badge_text)
        self.badge.setStyleSheet(
            f"color:{WAITING if entry.get('paused') else self._state_meta[1]};"
            f"background:{NEUTRAL_BG if not entry.get('paused') else STOP_BG};"
            "border-radius:9px;padding:3px 9px;font-size:10.5px;font-weight:650;"
        )

        tooltip = "\n".join(part for part in (agent, title, detail) if part)
        self.setToolTip(tooltip)
        self.detail_label.setToolTip(detail)

        if not self.isVisible():
            self._show_bar()
        self._update_pulse(state)

    def _apply_icon_badge(self) -> None:
        icon_name, icon_color, badge_bg = self._state_meta
        bg = PULSE_BG if self._pulse_on else badge_bg
        self.icon_badge.setPixmap(icon(icon_name, icon_color, 19).pixmap(19, 19))
        self.icon_badge.setStyleSheet(f"background:{bg};border-radius:18px;color:{icon_color};")

    def _hide_bar(self) -> None:
        self._pulse_timer.stop()
        self._pulse_on = False
        self._shown = False
        self.setVisible(False)

    def _show_bar(self) -> None:
        self._shown = True
        self.setVisible(True)

    def _update_pulse(self, state: str) -> None:
        if state in (THINKING, GENERATING, TOOL_RUNNING) and self._animations_enabled():
            if not self._pulse_timer.isActive():
                self._pulse_timer.start()
        else:
            self._pulse_timer.stop()
            self._pulse_on = False
            self._apply_icon_badge()

    def _pulse_tick(self) -> None:
        self._pulse_on = not self._pulse_on
        self._apply_icon_badge()

    @staticmethod
    def _animations_enabled() -> bool:
        try:
            hints = QGuiApplication.styleHints()
            enabled = getattr(hints, "animationEnabled", None)
            if callable(enabled):
                return bool(enabled())
            hover = getattr(hints, "useHoverEffects", None)
            if callable(hover):
                return bool(hover())
        except Exception:  # noqa: BLE001
            pass
        return True

    # ---- 点击：复用现有详情入口，状态条本身不做停止/暂停 --------------------

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:  # type: ignore[override]
        if event.type() == QEvent.Type.MouseButtonRelease and obj is self:
            if self._session_id:
                self.open_details_requested.emit(self._session_id)
        return super().eventFilter(obj, event)
