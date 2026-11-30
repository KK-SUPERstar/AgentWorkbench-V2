from __future__ import annotations

import html
import re
from datetime import datetime
from typing import Any

from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QFont, QFontMetrics, QIcon, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStyledItemDelegate,
    QStyle,
    QStyleOptionViewItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from agent_workbench.ui.design import colors, connect_theme, theme_bus
from agent_workbench.ui.i18n import status_text, t, tool_status_text
from agent_workbench.ui.icons import icon
from agent_workbench.utils.redact import redact_error_payload


def _c(name: str) -> QColor:
    return QColor(colors()[name])


def _fmt_iso(value: str | None) -> str:
    if not value:
        return "—"
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt.strftime("%m-%d %H:%M")
    except Exception:
        return str(value)[:16]


def _route_info(adapter_type: str) -> tuple[str, str]:
    if adapter_type == "web_playwright":
        return "Web", "blue"
    if adapter_type == "codex":
        return "Native", "purple"
    if adapter_type == "a2a":
        return "A2A", "amber"
    return "API", "green"


def _initials(name: str) -> str:
    name = (name or "?").strip()
    if not name:
        return "?"
    parts = name.split()
    if len(parts) >= 2:
        return (parts[0][0] + parts[1][0]).upper()
    return name[:2].upper()


class ThemedWidget(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        connect_theme(self, self._theme_changed)

    def _theme_changed(self, _mode: str) -> None:
        self._apply_theme()
        self.update()

    def _apply_theme(self) -> None:
        pass


class Dot(QWidget):
    def __init__(self, tone: str = "idle", size: int = 6, parent=None):
        super().__init__(parent)
        self.tone = tone
        self._size = size
        self.setFixedSize(size, size)
        connect_theme(self, self.update)

    def set_tone(self, tone: str) -> None:
        self.tone = tone
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        tone = self.tone
        if tone in ("running", "live", "tool"):
            col = _c("lime")
        elif tone in ("failed", "error", "attention"):
            col = _c("red")
        elif tone in ("paused", "warning", "waiting"):
            col = _c("amber")
        elif tone in ("idle", "ended"):
            col = _c("green")
        else:
            col = _c("text_3")
        p.setBrush(col)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(0, 0, self._size, self._size)


class Pill(QLabel):
    TONES = {
        "live": ("lime", "lime_soft"),
        "running": ("lime", "lime_soft"),
        "error": ("red", "red_soft"),
        "attention": ("red", "red_soft"),
        "warning": ("amber", "amber_soft"),
        "idle": ("text_3", "surface_3"),
        "paused": ("amber", "amber_soft"),
        "info": ("blue", "blue_soft"),
    }

    def __init__(self, text: str = "", tone: str = "idle", parent=None):
        super().__init__(text, parent)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.tone = tone
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        connect_theme(self, self.apply_tone)
        self.apply_tone()

    def setText(self, text: str) -> None:  # noqa: N802
        super().setText(text)
        self.apply_tone()

    def set_tone(self, tone: str, text: str | None = None) -> None:
        self.tone = tone
        if text is not None:
            super().setText(text)
        self.apply_tone()

    def apply_tone(self) -> None:
        fg, bg = self.TONES.get(self.tone, ("text_3", "surface_3"))
        self.setStyleSheet(
            f"color:{colors()[fg]};background:{colors()[bg]};"
            "border-radius:9px;padding:2px 7px;font-size:9.5px;font-weight:650;"
        )


PEER_SIGNAL_EVENTS = frozenset({
    "session_status",
    "turn_started",
    "turn_finished",
    "delivery",
    "collaboration",
    "tool_call",
    "tool_result",
})


def peer_state_label(signal: dict[str, Any]) -> str:
    if signal.get("stale"):
        return t("状态未知", "Unknown")
    status = str(signal.get("status") or "idle")
    turn_status = str(signal.get("turn_status") or "")
    if status == "running":
        return t("正在生成", "Generating")
    if status == "tool":
        return t("正在执行工具", "Running tool")
    if status == "queued":
        return t("排队中", "Queued")
    if status == "paused":
        return t("已暂停", "Paused")
    if status == "failed" or turn_status == "failed":
        return t("失败", "Failed")
    if turn_status == "completed":
        return t("已完成", "Done")
    if status == "idle":
        return t("空闲", "Idle")
    return status_text(status)


class PeerStatusPill(Pill):
    """One compact status indicator for all authorized peers in a collaboration."""

    def __init__(self, parent=None):
        super().__init__("", "idle")
        self.setVisible(False)
        self.setMaximumWidth(310)

    def set_signals(self, signals: list[dict[str, Any]]) -> None:
        signals = [item for item in signals if item.get("session_id")]
        if not signals:
            self.setVisible(False)
            self.setToolTip("")
            return

        labels = [peer_state_label(item) for item in signals]
        if len(signals) == 1:
            name = str(signals[0].get("name") or signals[0].get("session_id"))
            text = f"{name} · {labels[0]}"
        else:
            active = sum(
                1 for item in signals
                if not item.get("stale") and item.get("status") in ("running", "tool")
            )
            text = t(
                f"{len(signals)} 个对端 · {active} 个生成中",
                f"{len(signals)} peers · {active} active",
            )

        if any(item.get("stale") for item in signals):
            tone = "warning"
        elif any(item.get("status") in ("running", "tool") for item in signals):
            tone = "live"
        elif any(item.get("status") == "failed" for item in signals):
            tone = "error"
        elif any(item.get("status") == "paused" for item in signals):
            tone = "warning"
        elif any(item.get("status") == "queued" for item in signals):
            tone = "info"
        else:
            tone = "idle"

        self.set_tone(tone, text)
        self.setVisible(True)
        self.setToolTip("\n".join(self._tooltip_line(item, label) for item, label in zip(signals, labels)))

    @staticmethod
    def _tooltip_line(signal: dict[str, Any], label: str) -> str:
        name = str(signal.get("name") or signal.get("session_id"))
        age = signal.get("last_event_age_s")
        pending = int(signal.get("pending_deliveries") or 0)
        suffix = t(
            f"{age:.1f}s 前更新 · 待处理投递 {pending}",
            f"updated {age:.1f}s ago · {pending} pending",
        ) if isinstance(age, (int, float)) else t(
            f"待处理投递 {pending}",
            f"{pending} pending",
        )
        return f"{name}: {label} · {suffix}"


class RouteBadge(QLabel):
    def __init__(self, adapter_type: str, parent=None):
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.adapter_type = adapter_type
        connect_theme(self, self.refresh)
        self.refresh()

    def refresh(self) -> None:
        label, tone = _route_info(self.adapter_type)
        self.setText(label)
        fg = colors()[tone]
        bg = colors()[f"{tone}_soft"]
        self.setStyleSheet(
            f"color:{fg};background:{bg};border-radius:4px;"
            "padding:1px 5px;font-size:8.5px;font-weight:700;letter-spacing:.5px;"
        )


class IconButton(QToolButton):
    def __init__(self, name: str, size: int = 30, tooltip: str = "", parent=None):
        super().__init__(parent)
        self._name = name
        self._icon_size = 18
        self.setFixedSize(size, size)
        self.setIconSize(QSize(self._icon_size, self._icon_size))
        self.setToolTip(tooltip)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        connect_theme(self, self.refresh)
        self.refresh()

    def set_icon_name(self, name: str) -> None:
        self._name = name
        self.refresh()

    def refresh(self) -> None:
        self.setIcon(icon(self._name, colors()["text_2"], self._icon_size))
        self.setStyleSheet("QToolButton{background:transparent;border:none;border-radius:6px;}"
                           f"QToolButton:hover{{background:{colors()['surface_3']};}}")


class ToggleSwitch(QAbstractButton):
    def __init__(self, checked: bool = False, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setFixedSize(34, 20)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toggled.connect(lambda _v: self.update())
        connect_theme(self, self.update)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        track = QRect(0, 2, 34, 16)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_c("lime") if self.isChecked() else _c("surface_4"))
        p.drawRoundedRect(track, 8, 8)
        x = 18 if self.isChecked() else 2
        p.setBrush(_c("primary_fg") if self.isChecked() else _c("text_2"))
        p.drawEllipse(x, 4, 12, 12)


class Card(QFrame):
    def __init__(self, parent=None, raised: bool = False):
        super().__init__(parent)
        self.setObjectName("RaisedCard" if raised else "Card")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)


class SectionLabel(QLabel):
    def __init__(self, text: str, parent=None):
        super().__init__(text.upper(), parent)
        self.setObjectName("Section")


class Field(QWidget):
    def __init__(
        self,
        label: str,
        editor: QWidget | None = None,
        hint: str = "",
        parent=None,
    ):
        super().__init__(parent)
        self.editor = editor
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(5)
        self.label = QLabel(label)
        self.label.setStyleSheet(f"color:{colors()['text_3']};font-size:10.5px;font-weight:600;")
        lay.addWidget(self.label)
        if editor is not None:
            lay.addWidget(editor)
        self.hint = QLabel(hint)
        self.hint.setObjectName("Muted")
        self.hint.setStyleSheet(f"color:{colors()['text_3']};font-size:9.5px;")
        self.hint.setWordWrap(True)
        if hint:
            lay.addWidget(self.hint)
        self.error = QLabel("")
        self.error.setObjectName("Error")
        self.error.setVisible(False)
        lay.addWidget(self.error)

    def set_error(self, text: str) -> None:
        self.error.setText(text)
        self.error.setVisible(bool(text))
        if self.editor is not None:
            self.editor.setProperty("invalid", bool(text))
            self.editor.style().unpolish(self.editor)
            self.editor.style().polish(self.editor)


class ToggleRow(QWidget):
    def __init__(
        self,
        icon_name: str,
        title: str,
        subtitle: str,
        checked: bool = False,
        parent=None,
    ):
        super().__init__(parent)
        self.setObjectName("Card")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(10)
        tile = QLabel()
        tile.setFixedSize(30, 30)
        tile.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tile.setPixmap(icon(icon_name, colors()["text_2"], 17).pixmap(17, 17))
        tile.setStyleSheet(f"background:{colors()['surface_3']};border-radius:7px;")
        lay.addWidget(tile)
        text = QVBoxLayout()
        text.setSpacing(1)
        name = QLabel(title)
        name.setStyleSheet(f"color:{colors()['text']};font-size:11.5px;font-weight:600;")
        desc = QLabel(subtitle)
        desc.setStyleSheet(f"color:{colors()['text_3']};font-size:9.5px;")
        text.addWidget(name)
        text.addWidget(desc)
        lay.addLayout(text, 1)
        self.switch = ToggleSwitch(checked)
        lay.addWidget(self.switch)

    def isChecked(self) -> bool:  # noqa: N802
        return self.switch.isChecked()

    def setChecked(self, checked: bool) -> None:  # noqa: N802
        self.switch.setChecked(bool(checked))


class AgentListDelegate(QStyledItemDelegate):
    def sizeHint(self, option, index) -> QSize:  # noqa: N802
        return QSize(260, 66)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:
        session = index.data(Qt.ItemDataRole.UserRole)
        if session is None:
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = option.rect.adjusted(2, 2, -2, -2)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hover = bool(option.state & QStyle.StateFlag.State_MouseOver)
        if selected or hover:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(_c("surface_3") if selected else _c("surface_2"))
            painter.drawRoundedRect(rect, 8, 8)
        if selected:
            painter.setBrush(_c("lime"))
            painter.drawRoundedRect(QRect(rect.left() + 1, rect.top() + 10, 2, rect.height() - 20), 1, 1)

        route, tone = _route_info(getattr(session, "adapter_type", "pydantic_ai"))
        avatar_col = _c(tone)
        painter.setBrush(QColor(avatar_col.red(), avatar_col.green(), avatar_col.blue(), 38))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(rect.left() + 12, rect.top() + 12, 28, 28)
        painter.setPen(avatar_col)
        f = QFont("Segoe UI Variable Text")
        f.setPixelSize(10)
        f.setBold(True)
        painter.setFont(f)
        painter.drawText(QRect(rect.left() + 12, rect.top() + 12, 28, 28), Qt.AlignmentFlag.AlignCenter, _initials(session.name))

        status = getattr(session, "status", "idle")
        dot_col = _c("lime") if status in ("running", "tool") else (
            _c("red") if status == "failed" else (_c("amber") if status == "paused" else _c("green"))
        )
        painter.setBrush(dot_col)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(rect.left() + 49, rect.top() + 17, 5, 5)

        painter.setPen(_c("text"))
        f = QFont("Segoe UI Variable Text")
        f.setPixelSize(11)
        f.setBold(True)
        painter.setFont(f)
        fm = QFontMetrics(f)
        name = fm.elidedText(session.name, Qt.TextElideMode.ElideRight, rect.width() - 84)
        painter.drawText(rect.left() + 58, rect.top() + 24, name)

        painter.setPen(_c(tone))
        f2 = QFont("Segoe UI Variable Text")
        f2.setPixelSize(8)
        f2.setBold(True)
        painter.setFont(f2)
        painter.drawText(rect.left() + 58, rect.top() + 38, route.upper())

        painter.setPen(_c("text_3"))
        f3 = QFont("Segoe UI Variable Text")
        f3.setPixelSize(9)
        painter.setFont(f3)
        model = getattr(session, "model_display_name", "")
        task = index.data(Qt.ItemDataRole.UserRole + 1) or status_text(getattr(session, "status", "idle"))
        task = QFontMetrics(f3).elidedText(task, Qt.TextElideMode.ElideRight, rect.width() - 108)
        painter.drawText(rect.left() + 94, rect.top() + 38, task)

        progress = int(index.data(Qt.ItemDataRole.UserRole + 2) or 0)
        if progress:
            bar = QRect(rect.left() + 12, rect.bottom() - 8, rect.width() - 24, 3)
            painter.setBrush(_c("line_soft"))
            painter.drawRoundedRect(bar, 1, 1)
            painter.setBrush(_c("lime"))
            painter.drawRoundedRect(QRect(bar.left(), bar.top(), int(bar.width() * progress / 100), 3), 1, 1)
        painter.restore()


class MessageWidget(QWidget):
    continue_requested = Signal()

    def __init__(
        self,
        role: str,
        text: str,
        created_at: str = "",
        metadata: dict[str, Any] | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.role = role
        self.metadata = dict(metadata or {})
        self.interrupted = role == "assistant" and bool(self.metadata.get("interrupted"))
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(10)
        if role == "user":
            outer.addStretch(1)
        self.card = QFrame()
        self.card.setObjectName("Card" if role == "user" else "PlainMessage")
        self.card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        lay = QVBoxLayout(self.card)
        lay.setContentsMargins(12, 9, 12, 10)
        lay.setSpacing(5)
        head = QHBoxLayout()
        head.setSpacing(6)
        who = QLabel({"user": t("你", "You"), "assistant": t("助手", "Assistant"), "system": t("系统", "System")}.get(role, role))
        who.setStyleSheet(
            f"color:{colors()['text_3']};font-size:9.5px;font-weight:600;"
        )
        head.addWidget(who)
        if created_at:
            stamp = QLabel(created_at[11:16] if len(created_at) > 16 else created_at)
            stamp.setStyleSheet(f"color:{colors()['text_3']};font-size:9px;")
            head.addWidget(stamp)
        head.addStretch(1)
        copy = QToolButton()
        copy.setText(t("复制", "Copy"))
        copy.setCursor(Qt.CursorShape.PointingHandCursor)
        copy.setStyleSheet(
            f"QToolButton{{border:none;background:transparent;color:{colors()['text_3']};font-size:9px;}}"
            f"QToolButton:hover{{color:{colors()['text_2']};}}"
        )
        copy.clicked.connect(lambda: self._copy(text))
        head.addWidget(copy)
        lay.addLayout(head)
        body = QLabel(text)
        body.setWordWrap(True)
        body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        body.setStyleSheet(
            f"color:{colors()['text_2'] if role != 'user' else colors()['text']};"
            "font-size:12.5px;line-height:1.65;background:transparent;"
        )
        lay.addWidget(body)

        if self.interrupted:
            badge_row = QHBoxLayout()
            badge_row.setSpacing(8)
            badge = Pill(t("已中断 · 未完成", "Interrupted · incomplete"), "warning")
            badge_row.addWidget(badge)
            self.continue_btn = QPushButton(t("继续（新请求）", "Continue (new request)"))
            self.continue_btn.setObjectName("Ghost")
            self.continue_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.continue_btn.setToolTip(
                t("将发送一条新的用户消息，非断点续传", "Sends a fresh user message; not a resume")
            )
            self.continue_btn.clicked.connect(lambda: self.continue_requested.emit())
            badge_row.addWidget(self.continue_btn)
            badge_row.addStretch(1)
            lay.addLayout(badge_row)

        if role == "user":
            self.card.setStyleSheet(
                f"QFrame#Card{{background:{colors()['surface_2']};border:1px solid {colors()['line_soft']};"
                "border-radius:10px;}"
            )
        else:
            self.card.setStyleSheet("QFrame#PlainMessage{background:transparent;border:none;}")
        outer.addWidget(self.card, 0 if role == "user" else 1)
        if role != "user":
            outer.addStretch(0)

    def _copy(self, text: str) -> None:
        from PySide6.QtWidgets import QApplication

        QApplication.clipboard().setText(text)


class ToolCard(QWidget):
    def __init__(self, call: Any, parent=None):
        super().__init__(parent)
        self.call = call
        self.expanded = str(getattr(call, "status", "")) in ("failed", "error")
        frame = QFrame(self)
        frame.setObjectName("ToolCard")
        frame.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        frame.setStyleSheet(
            f"QFrame#ToolCard{{background:{colors()['tool_bg']};border:1px solid {colors()['line_soft']};"
            "border-radius:8px;}"
        )
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(frame)
        inner = QVBoxLayout(frame)
        inner.setContentsMargins(0, 0, 0, 0)
        inner.setSpacing(0)
        self.head = QPushButton()
        self.head.setCursor(Qt.CursorShape.PointingHandCursor)
        self.head.setStyleSheet(
            f"QPushButton{{background:{colors()['tool_head']};border:none;border-bottom:1px solid {colors()['line_soft']};"
            "border-radius:0;padding:0 10px;text-align:left;min-height:32px;}"
        )
        hl = QHBoxLayout(self.head)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(7)
        status = str(getattr(call, "status", ""))
        tone = "red" if status in ("failed", "error") else "green"
        glyph = QLabel()
        glyph.setPixmap(icon("zap" if "patch" in str(getattr(call, "tool_name", "")) else "terminal", colors()["text_2"], 13).pixmap(13, 13))
        hl.addWidget(glyph)
        name = QLabel(str(getattr(call, "tool_name", "")))
        name.setStyleSheet(f"color:{colors()['text']};font-size:10.5px;font-weight:650;background:transparent;")
        hl.addWidget(name)
        args = getattr(call, "args", None) or {}
        detail = ""
        if isinstance(args, dict):
            for key in ("command", "path", "query"):
                if args.get(key):
                    detail = str(args[key])[:80]
                    break
        arg = QLabel(detail)
        arg.setStyleSheet(f"color:{colors()['text_3']};font-family:'Cascadia Code','Consolas';font-size:9.5px;background:transparent;")
        hl.addWidget(arg)
        hl.addStretch(1)
        status_text = QLabel(f"{tool_status_text(status)}" + (f" · exit {getattr(call, 'exit_code', '')}" if getattr(call, "exit_code", None) is not None else ""))
        status_text.setStyleSheet(f"color:{colors()[tone]};font-size:9px;font-weight:600;background:transparent;")
        hl.addWidget(status_text)
        dur = QLabel(f"{getattr(call, 'duration_ms', '') or ''}ms" if getattr(call, "duration_ms", None) is not None else "")
        dur.setStyleSheet(f"color:{colors()['text_3']};font-size:9px;background:transparent;")
        hl.addWidget(dur)
        chev = QLabel("▾" if self.expanded else "▸")
        chev.setStyleSheet(f"color:{colors()['text_3']};font-size:9px;background:transparent;")
        self.chev = chev
        hl.addWidget(chev)
        inner.addWidget(self.head)
        self.body = QPlainTextEdit()
        self.body.setReadOnly(True)
        self.body.setFrameShape(QFrame.Shape.NoFrame)
        output = self._output()
        self.body.setPlainText(output)
        line_count = max(1, output.count("\n") + 1)
        self.body.setFixedHeight(min(170, max(44, 20 + line_count * 16)))
        self.body.setStyleSheet(
            f"QPlainTextEdit{{background:{colors()['tool_bg']};color:{colors()['text_2']};"
            "font-family:'Cascadia Code','Consolas';font-size:10px;border:none;padding:6px 10px;}"
        )
        self.body.setVisible(self.expanded)
        inner.addWidget(self.body)
        self.head.clicked.connect(self._toggle)

    def _output(self) -> str:
        parts: list[str] = []
        for value in (
            getattr(self.call, "result_text", ""),
            getattr(self.call, "stdout", ""),
            getattr(self.call, "error", ""),
            getattr(self.call, "stderr", ""),
        ):
            text = str(value or "").strip()
            if text and text not in parts:
                parts.append(text)
        return "\n".join(parts)[:8000]

    def _toggle(self) -> None:
        self.expanded = not self.expanded
        self.body.setVisible(self.expanded)
        self.chev.setText("▾" if self.expanded else "▸")


class ErrorCard(QFrame):
    """Structured error card for a failed / interrupted turn.

    The card renders only the payload handed to it; it never calls the service
    or model layer. Recovery actions leave as ``action_requested`` signals and
    are wired by the host window. Every optional field degrades gracefully.
    """

    action_requested = Signal(str, dict)

    def __init__(self, payload: dict[str, Any] | None = None, parent=None):
        super().__init__(parent)
        self.setObjectName("Card")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._payload = redact_error_payload(payload or {})
        self._turn_callback = None
        self._logs_callback = None
        self._countdown_timer: QTimer | None = None
        self._countdown_left = 0
        self._rendered_actions: list[str] = []
        self._raw_visible = False
        self._diag_visible = False
        self._build()
        connect_theme(self, lambda _mode: self._apply_theme())

    # ---- public API -----------------------------------------------------

    def rendered_actions(self) -> list[str]:
        """Action kinds actually rendered on the card (for tests / hosts)."""
        return list(self._rendered_actions)

    def payload_dict(self) -> dict[str, Any]:
        return dict(self._payload)

    def set_turn_view_callback(self, callback) -> None:
        self._turn_callback = callback
        self._refresh_host_buttons()

    def set_logs_callback(self, callback) -> None:
        self._logs_callback = callback
        self._refresh_host_buttons()

    def countdown_seconds(self) -> int:
        return self._countdown_left

    # ---- helpers ---------------------------------------------------------

    def _g(self, key: str, default: Any = "") -> Any:
        value = self._payload.get(key)
        return default if value is None else value

    def _context_payload(self) -> dict[str, Any]:
        return {
            "session_id": self._g("session_id") or None,
            "turn_id": self._g("turn_id") or None,
            "provider": self._g("provider") or None,
            "model": self._g("model") or None,
            "category": self._g("category") or None,
        }

    def _apply_theme(self) -> None:
        c = colors()
        self.setStyleSheet(
            f"QFrame#Card{{background:{c['surface_2']};border:1px solid {c['line_soft']};"
            "border-radius:10px;}}"
        )

    def _action_button(self, label: str) -> QPushButton:
        btn = QPushButton(label)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setStyleSheet(
            f"QPushButton{{background:{colors()['surface_3']};color:{colors()['text']};"
            f"border:1px solid {colors()['line']};border-radius:6px;padding:6px 12px;}}"
            f"QPushButton:hover{{background:{colors()['surface_4']};}}"
        )
        return btn

    # ---- layout ----------------------------------------------------------

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        root.addLayout(self._build_header())
        root.addLayout(self._build_chinese_block())
        root.addWidget(self._build_raw_section())
        root.addWidget(self._build_diag_section())
        root.addLayout(self._build_action_row())

    def _build_header(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(8)
        interrupted = str(self._g("turn_status", "")) == "interrupted"
        badge = Pill(
            t("已中断", "Interrupted") if interrupted else t("失败", "Failed"),
            "warning" if interrupted else "error",
        )
        row.addWidget(badge)

        title = str(self._g("title_zh") or self._g("message_raw") or t("错误", "Error"))
        title_lbl = QLabel(title)
        title_lbl.setStyleSheet(
            f"color:{colors()['text']};font-size:13px;font-weight:700;"
        )
        row.addWidget(title_lbl)

        category = str(self._g("category") or "")
        if category:
            cat = Pill(category, "info")
            row.addWidget(cat)

        row.addStretch(1)

        self.raw_toggle = QPushButton(t("原始错误 ▸", "Raw error ▸"))
        self.raw_toggle.setObjectName("Ghost")
        self.raw_toggle.setCheckable(True)
        self.raw_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.raw_toggle.toggled.connect(self._toggle_raw)
        row.addWidget(self.raw_toggle)

        self.diag_toggle = QPushButton(t("诊断 ▸", "Diagnostics ▸"))
        self.diag_toggle.setObjectName("Ghost")
        self.diag_toggle.setCheckable(True)
        self.diag_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.diag_toggle.toggled.connect(self._toggle_diag)
        row.addWidget(self.diag_toggle)
        return row

    def _build_chinese_block(self) -> QVBoxLayout:
        block = QVBoxLayout()
        block.setSpacing(6)

        explanation = str(self._g("explanation_zh") or "")
        if explanation:
            lbl = QLabel(explanation)
            lbl.setWordWrap(True)
            lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            lbl.setStyleSheet(
                f"color:{colors()['text']};font-size:13px;line-height:1.6;"
            )
            block.addWidget(lbl)

        # Impact line.
        saved = bool(self._g("partial_text_saved"))
        chars = self._g("partial_chars")
        if saved:
            impact = t("本轮未完成，已保存 {n} 字", "Turn unfinished; {n} chars saved").format(
                n=chars if chars not in (None, "") else "0"
            )
        else:
            impact = t("本轮未产生可保存的输出", "No savable output was produced this turn")
        impact_lbl = QLabel(impact)
        impact_lbl.setStyleSheet(f"color:{colors()['text_2']};font-size:12px;")
        block.addWidget(impact_lbl)

        causes = [str(c) for c in (self._g("causes_zh") or []) if c]
        if causes:
            block.addWidget(self._mini_label(t("可能原因", "Possible causes")))
            for cause in causes:
                block.addWidget(self._bullet(cause))

        suggestions = [str(s) for s in (self._g("suggestions_zh") or []) if s]
        if suggestions:
            block.addWidget(self._mini_label(t("建议", "Suggestions")))
            for suggestion in suggestions:
                block.addWidget(self._bullet(suggestion))
        return block

    def _mini_label(self, text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet(
            f"color:{colors()['text_3']};font-size:10px;font-weight:700;"
            "letter-spacing:0.6px;"
        )
        return lbl

    def _bullet(self, text: str) -> QLabel:
        lbl = QLabel(f"· {text}")
        lbl.setWordWrap(True)
        lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lbl.setStyleSheet(f"color:{colors()['text_2']};font-size:12px;")
        return lbl

    def _build_raw_section(self) -> QWidget:
        self.raw_section = QWidget()
        layout = QVBoxLayout(self.raw_section)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(5)
        layout.addWidget(self._mini_label(t("原始错误（英文原文保留）", "Raw error (original English preserved)")))

        message_raw = str(self._g("message_raw") or "")
        if message_raw:
            msg = QPlainTextEdit()
            msg.setReadOnly(True)
            msg.setFrameShape(QFrame.Shape.NoFrame)
            msg.setPlainText(message_raw)
            msg.setMaximumHeight(110)
            msg.setStyleSheet(self._mono_style())
            layout.addWidget(msg)

        meta = QHBoxLayout()
        meta.setSpacing(14)
        for label, value in (
            (t("类型", "Type"), self._g("exception_type")),
            (t("供应商码", "Provider code"), self._g("provider_code")),
            (t("HTTP 状态", "HTTP status"), self._g("http_status")),
        ):
            if value not in (None, ""):
                meta.addWidget(self._meta_pill(label, str(value)))
        meta.addStretch(1)
        layout.addLayout(meta)
        self.raw_section.setVisible(False)
        return self.raw_section

    def _build_diag_section(self) -> QWidget:
        self.diag_section = QWidget()
        layout = QVBoxLayout(self.diag_section)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(5)
        layout.addWidget(self._mini_label(t("完整诊断", "Full diagnostics")))

        chain = [str(c) for c in (self._g("chain") or []) if c]
        if chain:
            chain_box = QPlainTextEdit()
            chain_box.setReadOnly(True)
            chain_box.setFrameShape(QFrame.Shape.NoFrame)
            chain_box.setPlainText("\n".join(chain))
            chain_box.setMaximumHeight(90)
            chain_box.setStyleSheet(self._mono_style())
            layout.addWidget(chain_box)

        traceback = str(self._g("traceback_text") or "")
        if traceback:
            tb = QPlainTextEdit()
            tb.setReadOnly(True)
            tb.setFrameShape(QFrame.Shape.NoFrame)
            tb.setPlainText(traceback)
            tb.setMaximumHeight(170)
            tb.setStyleSheet(self._mono_style())
            layout.addWidget(tb)

        meta = QHBoxLayout()
        meta.setSpacing(14)
        request_id = str(self._g("request_id") or "") or t("未提供", "not provided")
        meta.addWidget(self._meta_pill(t("Request ID", "Request ID"), request_id))
        for label, key in (
            ("Provider", "provider"),
            ("Model", "model"),
            ("Session", "session_id"),
            ("Turn", "turn_id"),
        ):
            value = self._g(key)
            if value not in (None, ""):
                meta.addWidget(self._meta_pill(label, str(value)))
        meta.addStretch(1)
        layout.addLayout(meta)
        self.diag_section.setVisible(False)
        return self.diag_section

    def _mono_style(self) -> str:
        return (
            f"QPlainTextEdit{{background:{colors()['tool_bg']};color:{colors()['text_2']};"
            "font-family:'Cascadia Code','Consolas',monospace;font-size:12px;border:none;"
            "padding:6px 8px;}}"
        )

    def _meta_pill(self, label: str, value: str) -> QLabel:
        lbl = QLabel(f"{label}: {value}")
        lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lbl.setStyleSheet(
            f"color:{colors()['text_3']};font-family:'Cascadia Code','Consolas',monospace;"
            "font-size:11px;"
        )
        return lbl

    def _build_action_row(self) -> QVBoxLayout:
        rows = QVBoxLayout()
        rows.setSpacing(8)
        rows.setContentsMargins(0, 2, 0, 0)

        row = QHBoxLayout()
        row.setSpacing(8)
        copy_zh = self._action_button(t("复制中文解释", "Copy explanation"))
        copy_zh.clicked.connect(lambda: self._copy(self._chinese_text()))
        row.addWidget(copy_zh)

        copy_raw = self._action_button(t("复制原始错误", "Copy raw error"))
        copy_raw.clicked.connect(lambda: self._copy(self._raw_text()))
        row.addWidget(copy_raw)

        copy_full = self._action_button(t("复制完整诊断", "Copy diagnostics"))
        copy_full.clicked.connect(lambda: self._copy(self._full_text()))
        row.addWidget(copy_full)

        row.addStretch(1)

        self.turn_btn = self._action_button(t("查看关联 Turn", "Open linked turn"))
        self.turn_btn.clicked.connect(self._open_turn)
        row.addWidget(self.turn_btn)

        self.logs_btn = self._action_button(t("查看运行日志", "Open logs"))
        self.logs_btn.clicked.connect(self._open_logs)
        row.addWidget(self.logs_btn)
        rows.addLayout(row)

        recovery = QHBoxLayout()
        recovery.setSpacing(8)
        self._add_recovery_actions(recovery)
        rows.addLayout(recovery)

        self._refresh_host_buttons()
        return rows

    # ---- recovery action dispatch ----------------------------------------

    def _add_recovery_actions(self, row: QHBoxLayout) -> None:
        for action in self._payload.get("recovery_actions") or []:
            if not isinstance(action, dict):
                continue
            kind = str(action.get("action") or "")
            label = str(action.get("label_zh") or action.get("label_en") or kind)
            detail = str(action.get("detail_zh") or "")

            if kind in ("reauthenticate", "open_settings"):
                btn = self._action_button(label)
                btn.clicked.connect(
                    lambda _=False, k=kind: self.action_requested.emit(
                        "open_model_settings", {"action": k}
                    )
                )
                row.addWidget(btn)
                self._rendered_actions.append(kind)

            elif kind == "retry":
                if not (bool(self._g("retryable")) and not bool(self._g("partial_text_saved"))):
                    continue
                btn = self._action_button(label)
                btn.clicked.connect(
                    lambda _=False: self.action_requested.emit(
                        "retry_turn", self._context_payload()
                    )
                )
                row.addWidget(btn)
                self._rendered_actions.append(kind)

            elif kind == "retry_after":
                self._build_retry_after(row, label, detail, action)

            elif kind in ("compress_context", "switch_model"):
                btn = self._action_button(label)
                btn.clicked.connect(
                    lambda _=False, k=kind: self.action_requested.emit(
                        "compress_or_switch", {"action": k, **self._context_payload()}
                    )
                )
                row.addWidget(btn)
                self._rendered_actions.append(kind)

            elif kind == "continue_stream":
                btn = self._action_button(label)
                btn.setToolTip(
                    t("将发送一条新的用户消息，非断点续传", "Sends a fresh user message; not a resume")
                )
                btn.clicked.connect(
                    lambda _=False: self.action_requested.emit(
                        "continue_new_request", self._context_payload()
                    )
                )
                row.addWidget(btn)
                self._rendered_actions.append(kind)

            elif kind in ("manual_recovery", "contact_admin", "inspect_logs"):
                btn = self._action_button(label)
                btn.clicked.connect(lambda _=False, k=kind: self._on_manual_action(k))
                row.addWidget(btn)
                self._rendered_actions.append(kind)

    def _build_retry_after(
        self, row: QHBoxLayout, label: str, detail: str, action: dict[str, Any]
    ) -> None:
        seconds = self._parse_retry_after(detail, action)
        btn = self._action_button(label)
        if seconds and seconds > 0:
            self._countdown_left = int(seconds)
            btn.setEnabled(False)
            btn.setText(f"{label} · {self._countdown_left}s")
            self._countdown_timer = QTimer(self)
            self._countdown_timer.setInterval(1000)
            self._countdown_timer.timeout.connect(
                lambda: self._tick_retry_after(btn, label)
            )
            self._countdown_timer.start()
        else:
            btn.setText(t("稍后重试", "Retry later"))
            btn.clicked.connect(
                lambda _=False: self.action_requested.emit(
                    "retry_turn", self._context_payload()
                )
            )
        row.addWidget(btn)
        self._rendered_actions.append("retry_after")

    def _parse_retry_after(self, detail: str, action: dict[str, Any]) -> int | None:
        for source in (self._g("retry_after_s"), action.get("retry_after_s"), detail):
            if source in (None, ""):
                continue
            if isinstance(source, (int, float)):
                return max(0, int(source))
            match = re.search(r"(\d+)", str(source))
            if match:
                return int(match.group(1))
        return None

    def _tick_retry_after(self, btn: QPushButton, label: str) -> None:
        self._countdown_left = max(0, self._countdown_left - 1)
        if self._countdown_left > 0:
            btn.setText(f"{label} · {self._countdown_left}s")
        else:
            if self._countdown_timer is not None:
                self._countdown_timer.stop()
            btn.setEnabled(True)
            btn.setText(label)

    def _on_manual_action(self, kind: str) -> None:
        # No standalone logs panel exists in this version: copy diagnostics so
        # the user can paste them into a report / ticket.
        self._copy(self._full_text())
        if kind == "inspect_logs" and self._logs_callback is not None:
            self._logs_callback()

    # ---- host-linked buttons --------------------------------------------

    def _refresh_host_buttons(self) -> None:
        has_turn = bool(self._g("turn_id")) and self._turn_callback is not None
        self.turn_btn.setEnabled(has_turn)
        if not has_turn:
            self.turn_btn.setToolTip(
                t("当前未提供可跳转的关联 Turn", "No linked turn available")
            )
        else:
            self.turn_btn.setToolTip("")

        has_logs = self._logs_callback is not None
        self.logs_btn.setEnabled(has_logs)
        if not has_logs:
            self.logs_btn.setToolTip(
                t("当前版本无独立日志面板，请用「复制完整诊断」",
                  "No standalone logs panel; use Copy diagnostics")
            )
        else:
            self.logs_btn.setToolTip("")

    def _open_turn(self) -> None:
        if self._turn_callback is not None and self._g("turn_id"):
            self._turn_callback(str(self._g("turn_id")))

    def _open_logs(self) -> None:
        if self._logs_callback is not None:
            self._logs_callback()

    # ---- toggles ----------------------------------------------------------

    def _toggle_raw(self, checked: bool) -> None:
        self._raw_visible = checked
        self.raw_section.setVisible(checked)
        self.raw_toggle.setText(
            t("原始错误 ▾", "Raw error ▾") if checked else t("原始错误 ▸", "Raw error ▸")
        )

    def _toggle_diag(self, checked: bool) -> None:
        self._diag_visible = checked
        self.diag_section.setVisible(checked)
        self.diag_toggle.setText(
            t("诊断 ▾", "Diagnostics ▾") if checked else t("诊断 ▸", "Diagnostics ▸")
        )

    # ---- clipboard text ---------------------------------------------------

    def _copy(self, text: str) -> None:
        from PySide6.QtWidgets import QApplication

        QApplication.clipboard().setText(text)

    def _chinese_text(self) -> str:
        parts: list[str] = []
        if self._g("title_zh"):
            parts.append(str(self._g("title_zh")))
        if self._g("explanation_zh"):
            parts.append(str(self._g("explanation_zh")))
        saved = bool(self._g("partial_text_saved"))
        chars = self._g("partial_chars")
        if saved:
            parts.append(t("本轮未完成，已保存 {n} 字", "Turn unfinished; {n} chars saved").format(
                n=chars if chars not in (None, "") else "0"
            ))
        else:
            parts.append(t("本轮未产生可保存的输出", "No savable output was produced this turn"))
        causes = [str(c) for c in (self._g("causes_zh") or []) if c]
        if causes:
            parts.append(t("可能原因：", "Possible causes:") + " " + "；".join(causes))
        suggestions = [str(s) for s in (self._g("suggestions_zh") or []) if s]
        if suggestions:
            parts.append(t("建议：", "Suggestions:") + " " + "；".join(suggestions))
        return "\n".join(parts)

    def _raw_text(self) -> str:
        parts: list[str] = []
        if self._g("message_raw"):
            parts.append(str(self._g("message_raw")))
        for label, key in (
            ("exception_type", "exception_type"),
            ("provider_code", "provider_code"),
            ("http_status", "http_status"),
        ):
            value = self._g(key)
            if value not in (None, ""):
                parts.append(f"{label}: {value}")
        request_id = self._g("request_id")
        request_id = request_id if request_id not in (None, "") else t("未提供", "not provided")
        parts.append(f"request_id: {request_id}")
        return "\n".join(parts)

    def _full_text(self) -> str:
        parts = [self._raw_text()]
        chain = [str(c) for c in (self._g("chain") or []) if c]
        if chain:
            parts.append("\n" + t("调用链：", "Chain:") + "\n" + "\n".join(chain))
        if self._g("traceback_text"):
            parts.append("\n" + t("堆栈：", "Traceback:") + "\n" + str(self._g("traceback_text")))
        for label, key in (
            ("Provider", "provider"),
            ("Model", "model"),
            ("Session", "session_id"),
            ("Turn", "turn_id"),
        ):
            value = self._g(key)
            if value not in (None, ""):
                parts.append(f"{label}: {value}")
        return "\n".join(parts)


class ChatView(QScrollArea):
    error_action_requested = Signal(str, dict)
    continue_requested = Signal(dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._error_cards: dict[str, ErrorCard] = {}
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.container = QWidget()
        outer = QVBoxLayout(self.container)
        outer.setContentsMargins(18, 12, 18, 8)
        outer.setSpacing(0)
        self.column = QWidget()
        self.column.setMaximumWidth(860)
        self.column.setMinimumWidth(520)
        self.column.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.layout = QVBoxLayout(self.column)
        self.layout.setContentsMargins(0, 0, 0, 0)
        self.layout.setSpacing(12)
        self.layout.addStretch(1)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.addStretch(1)
        row.addWidget(self.column, 20)
        row.addStretch(1)
        outer.addLayout(row)
        outer.addStretch(1)
        self.setWidget(self.container)
        self._stream_label: QLabel | None = None
        self._messages: list[Any] = []
        self._tools: list[Any] = []
        self._follow_latest = True
        self.latest_button = QPushButton(t("回到最新消息", "Jump to latest"), self.viewport())
        self.latest_button.adjustSize()
        self.latest_button.hide()
        self.latest_button.clicked.connect(self.scroll_bottom)
        bar = self.verticalScrollBar()
        bar.rangeChanged.connect(self._range_changed)
        bar.valueChanged.connect(self._position_changed)

    def clear(self) -> None:
        while self.layout.count() > 1:
            item = self.layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self._stream_label = None

    # ---- error cards -----------------------------------------------------

    def add_error_card(self, payload: dict[str, Any] | None) -> ErrorCard | None:
        """Append a structured error card; deduped by ``turn_id``.

        A card without a ``turn_id`` is kept under a unique key so a repeated
        event still does not stack a second widget for the same payload.
        """
        if not isinstance(payload, dict):
            return None
        turn_id = str(payload.get("turn_id") or "")
        key = turn_id or f"payload-{id(payload)}"
        existing = self._error_cards.get(key)
        if existing is not None:
            return existing
        card = ErrorCard(payload, self.column)
        card.action_requested.connect(
            lambda action, ctx: self.error_action_requested.emit(action, ctx)
        )
        self._add(card)
        self._error_cards[key] = card
        return card

    def clear_error_cards(self) -> None:
        for card in self._error_cards.values():
            card.setParent(None)
            card.deleteLater()
        self._error_cards.clear()

    def error_cards(self) -> list[ErrorCard]:
        return list(self._error_cards.values())

    def set_data(self, messages: list[Any], tools: list[Any], stream: str = "") -> None:
        self._messages = messages
        self._tools = tools
        self.clear()
        self.clear_error_cards()
        by_turn: dict[str, list[Any]] = {}
        for call in tools:
            by_turn.setdefault(str(getattr(call, "turn_id", "") or ""), []).append(call)
        used: set[str] = set()
        for message in messages:
            role = str(getattr(message, "role", "assistant"))
            kind = str(getattr(message, "kind", "text") or "text")
            if role == "tool" or kind in ("tool_call", "tool_result"):
                continue
            text = str(getattr(message, "content", "") or "")
            metadata = getattr(message, "metadata", None)
            widget = MessageWidget(
                role, text, str(getattr(message, "created_at", "") or ""), metadata=metadata
            )
            widget.continue_requested.connect(
                lambda m=dict(metadata or {}): self.continue_requested.emit(m)
            )
            self._add(widget)
            turn = str(getattr(message, "turn_id", "") or "")
            if role == "assistant" and turn and turn not in used:
                used.add(turn)
                for call in by_turn.get(turn, []):
                    self._add(ToolCard(call))
        for turn, calls in by_turn.items():
            if turn in used:
                continue
            for call in calls:
                self._add(ToolCard(call))
        if stream:
            self._stream_label = self._add_stream(stream)
        self.layout.activate()
        self.container.updateGeometry()

    def _add(self, widget: QWidget) -> None:
        self.layout.insertWidget(self.layout.count() - 1, widget)
        widget.show()

    def _add_stream(self, text: str) -> QLabel:
        card = QFrame()
        card.setStyleSheet("background:transparent;border:none;")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(0, 0, 0, 0)
        head = QLabel(t("助手 · 生成中", "Assistant · streaming"))
        head.setStyleSheet(f"color:{colors()['lime']};font-size:9.5px;font-weight:600;")
        body = QLabel(text)
        body.setWordWrap(True)
        body.setStyleSheet(f"color:{colors()['text_2']};font-size:12.5px;")
        lay.addWidget(head)
        lay.addWidget(body)
        self._add(card)
        return body

    def update_stream(self, text: str) -> None:
        if self._stream_label is not None:
            self._stream_label.setText(text)
        elif text:
            self._stream_label = self._add_stream(text)

    def scroll_bottom(self) -> None:
        self._follow_latest = True
        self.latest_button.hide()
        bar = self.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _range_changed(self, minimum: int, maximum: int) -> None:
        if self._follow_latest:
            self.verticalScrollBar().setValue(maximum)

    def _position_changed(self, value: int) -> None:
        self._follow_latest = value == self.verticalScrollBar().maximum()
        self.latest_button.setVisible(not self._follow_latest)
        if not self._follow_latest:
            self.latest_button.raise_()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.latest_button.move(
            self.viewport().width() - self.latest_button.width() - 16,
            self.viewport().height() - self.latest_button.height() - 12,
        )


class Composer(QFrame):
    submitted = Signal(str)
    stop_requested = Signal(str)
    project_clicked = Signal(str)
    workspace_chosen = Signal(str, str)
    permission_action = Signal(str, str, bool)
    memory_status_clicked = Signal(str)
    memory_grant_requested = Signal(str, str, str)
    memory_center_requested = Signal(str)
    memory_settings_requested = Signal()
    memory_inherit_requested = Signal(str, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("ComposerFrame")
        self._project_workspace = ""
        self._project_permissions: dict[str, bool] = {}
        self._project_grants: list[dict[str, Any]] = []
        self.project_menu: QMenu | None = None
        self._memory: dict[str, Any] = {}
        self.memory_menu: QMenu | None = None
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(480)
        self.setStyleSheet(
            f"QFrame#ComposerFrame{{background:{colors()['surface_2']};border:1px solid {colors()['line']};"
            "border-radius:14px;}"
        )
        self.input = QPlainTextEdit()
        self.input.setPlaceholderText(t("输入任务，Enter 发送，Shift+Enter 换行", "Ask the agent… Enter to send, Shift+Enter for a new line"))
        self.input.setFixedHeight(48)
        self.input.setFrameShape(QFrame.Shape.NoFrame)
        self.input.setStyleSheet(
            f"QPlainTextEdit{{background:transparent;border:none;padding:2px 2px;color:{colors()['text']};font-size:12.5px;}}"
        )
        self.input.installEventFilter(self)
        self.send = QPushButton()
        self._session_id = None
        self._busy = False
        self._bridge = None
        self._confirm_timer = QTimer(self)
        self._confirm_timer.setSingleShot(True)
        self._confirm_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._confirm_timer.setInterval(3000)
        self._confirm_timer.timeout.connect(self._render_action)
        self.send.setFixedSize(30, 30)
        self.send.setIcon(icon("arrow-up", colors()["primary_fg"], 16))
        self.send.setStyleSheet(
            f"QPushButton{{background:{colors()['lime']};border:none;border-radius:8px;}}"
            f"QPushButton:hover{{background:{colors()['green']};}}"
        )
        self._send_style = self.send.styleSheet()
        self.send.clicked.connect(self._click_action)
        top = QHBoxLayout()
        top.setContentsMargins(11, 8, 8, 0)
        top.addWidget(self.input, 1)
        top.addWidget(self.send, 0, Qt.AlignmentFlag.AlignBottom)
        row = QHBoxLayout()
        row.setContentsMargins(9, 2, 9, 7)
        row.setSpacing(6)
        attach = IconButton("paperclip", 26)
        row.addWidget(attach)
        self.project_btn = IconButton("folder", 26, t("项目", "Project"))
        self.project_btn.clicked.connect(self._project_clicked)
        row.addWidget(self.project_btn)
        self.memory_btn = QPushButton()
        self.memory_btn.setObjectName("Ghost")
        self.memory_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.memory_btn.setMaximumHeight(26)
        self.memory_btn.setToolTip(t("记忆状态", "Memory status"))
        self.memory_btn.clicked.connect(self._memory_clicked)
        row.addWidget(self.memory_btn)
        self.perm_chip = QLabel()
        self.path_chip = QLabel()
        self.agent_chip = QLabel()
        for chip in (self.perm_chip, self.path_chip, self.agent_chip):
            chip.setStyleSheet(
                f"color:{colors()['text_2']};border:1px solid {colors()['line']};border-radius:999px;"
                "padding:3px 8px;font-size:9px;"
            )
            row.addWidget(chip)
        row.addStretch(1)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addLayout(top)
        lay.addLayout(row)

    def set_context(self, model: str, workspace: str, permissions: dict[str, bool]) -> None:
        self._project_workspace = workspace or ""
        self._project_permissions = permissions or {}
        self.perm_chip.setText(t("只读", "Read-only") if not permissions.get("write") else t("读 + 写", "Read + Write"))
        self.path_chip.setText(workspace or t("未选择项目", "No project"))
        self.agent_chip.setText(model or t("未选择模型", "No model"))

    def set_project_context(
        self,
        workspace_path: str,
        permissions: dict[str, bool],
        grants: list[dict[str, Any]],
    ) -> None:
        self._project_workspace = workspace_path or ""
        self._project_permissions = permissions or {}
        self._project_grants = list(grants or [])

    # ---- long-term memory status (M2) ----------------------------------
    #
    # The Composer never touches AppService directly: the window layer builds
    # the snapshot through service APIs and injects it here. Grant / center /
    # settings actions leave the Composer as signals only.

    MEMORY_KIND_LABELS = {
        "session": t("会话记忆", "Session memory"),
        "project": t("项目记忆", "Project memory"),
        "workgroup": t("工作组记忆", "Workgroup memory"),
    }
    MEMORY_MODE_LABELS = {
        "once": t("单次", "Once"),
        "timed": t("限时", "Timed"),
        "persistent": t("持续", "Persistent"),
    }

    def set_memory_context(
        self,
        *,
        session_id: str | None,
        space_id: str | None = None,
        space_kind: str | None = None,
        space_name: str = "",
        auto_record: bool = False,
        authorized: bool = False,
        grants: list[dict[str, Any]] | None = None,
        entry_count: int = 0,
        last_updated: str = "",
    ) -> None:
        self._memory = {
            "session_id": session_id or "",
            "space_id": space_id or "",
            "space_kind": space_kind or "",
            "space_name": space_name or "",
            "auto_record": bool(auto_record),
            "authorized": bool(authorized),
            "grants": list(grants or []),
            "entry_count": int(entry_count or 0),
            "last_updated": last_updated or "",
        }
        self._render_memory_chip()

    def memory_context(self) -> dict[str, Any]:
        return dict(self._memory)

    def _latest_read_grant(self) -> dict[str, Any] | None:
        active = [g for g in self._memory.get("grants", []) if not g.get("revoked_at")]
        if not active:
            return None
        active.sort(key=lambda g: str(g.get("created_at") or ""), reverse=True)
        return active[0]

    def _grant_summary(self) -> str:
        grant = self._latest_read_grant()
        if grant is None:
            return t("无有效读取授权", "No active read grant")
        mode = str(grant.get("mode") or "persistent")
        label = self.MEMORY_MODE_LABELS.get(mode, mode)
        expires = grant.get("expires_at")
        if mode == "timed" and expires:
            return f"{label} · {_fmt_iso(expires)}"
        if mode == "once":
            return f"{label} · {t("用后即失效", "consumed on use")}"
        return f"{label} · {t("持续有效", "persistent")}"

    def memory_status_text(self) -> str:
        """Status line rendered in the panel; exposed for tests."""
        if self._memory.get("authorized"):
            return self._grant_summary()
        return t(
            "正在记录记忆，历史记忆读取未授权",
            "Recording memory; historical memory read is not authorized",
        )

    def _render_memory_chip(self) -> None:
        mem = self._memory
        if not mem.get("session_id"):
            self.memory_btn.setVisible(False)
            return
        self.memory_btn.setVisible(True)
        authorized = bool(mem.get("authorized"))
        text = t("记忆 · 已授权", "Memory · authorized") if authorized else t(
            "记忆 · 读取未授权", "Memory · read not authorized"
        )
        self.memory_btn.setText(text)
        c = colors()
        bg = c["green_soft"] if authorized else c["amber_soft"]
        fg = c["green"] if authorized else c["amber"]
        self.memory_btn.setStyleSheet(
            f"QPushButton{{background:{bg};color:{fg};border:1px solid transparent;"
            "border-radius:999px;padding:3px 9px;font-size:9px;font-weight:650;}}"
            f"QPushButton:hover{{background:{c['surface_3']};}}"
        )
        self.memory_btn.setIcon(icon("brain", fg, 13))
        self.memory_btn.setIconSize(QSize(13, 13))

    def _memory_clicked(self) -> None:
        sid = self._memory.get("session_id") or self._session_id or ""
        self.memory_status_clicked.emit(sid)
        btn = self.memory_btn
        pos = btn.mapToGlobal(QPoint(0, btn.height() + 6))
        self.show_memory_menu(pos)

    def show_memory_menu(self, pos: QPoint) -> None:
        menu = self.rebuild_memory_menu()
        menu.exec(pos)

    def rebuild_memory_menu(self) -> QMenu:
        if self.memory_menu is not None:
            self.memory_menu.deleteLater()
        menu = QMenu(self)
        self.memory_menu = menu

        c = colors()
        menu.setStyleSheet(
            f"QMenu {{ background:{c['surface_2']}; color:{c['text']}; "
            f"border:1px solid {c['line']}; border-radius:10px; padding:8px; }}"
            f"QMenu::item {{ padding:7px 18px 7px 10px; border-radius:6px; }}"
            f"QMenu::item:selected {{ background:{c['surface_4']}; }}"
            f"QMenu::item:disabled {{ color:{c['text_3']}; }}"
            f"QMenu::separator {{ height:1px; background:{c['line']}; margin:6px 10px; }}"
        )

        mem = self._memory
        kind_label = self.MEMORY_KIND_LABELS.get(str(mem.get("space_kind") or ""), t("记忆", "Memory"))
        space_label = str(mem.get("space_name") or "")
        header = menu.addAction(space_label and f"{kind_label} · {space_label}" or kind_label)
        header.setEnabled(False)
        menu.addSeparator()

        record_state = t("开", "On") if mem.get("auto_record") else t("关", "Off")
        record = menu.addAction(t(f"自动记录 {record_state}", f"Auto-record {record_state}"))
        record.setEnabled(False)

        updated = mem.get("last_updated") or "—"
        entries = menu.addAction(
            t(f"条目 {mem.get('entry_count', 0)} · 最近更新 {updated}",
              f"Entries {mem.get('entry_count', 0)} · updated {updated}")
        )
        entries.setEnabled(False)

        status = menu.addAction(self.memory_status_text())
        status.setEnabled(False)
        menu.addSeparator()

        sid = mem.get("session_id") or ""
        space_id = mem.get("space_id") or ""
        grant = menu.addMenu(t("授权读取…", "Grant read access…"))
        for mode, label in (
            ("once", t("单次", "Once")),
            ("timed", t("限时", "Timed")),
            ("persistent", t("持续", "Persistent")),
        ):
            action = grant.addAction(label)
            action.triggered.connect(
                lambda _c=False, m=mode: self.memory_grant_requested.emit(sid, space_id, m)
            )

        inherit = menu.addAction(t("继承 / 转移 / 合并…", "Inherit / transfer / merge…"))
        inherit.triggered.connect(lambda: self.memory_inherit_requested.emit(sid, space_id))
        center = menu.addAction(t("查看记忆中心", "Open memory center"))
        center.triggered.connect(lambda: self.memory_center_requested.emit(sid))
        settings = menu.addAction(t("打开设置", "Open settings"))
        settings.triggered.connect(self.memory_settings_requested.emit)
        return menu

    def _project_clicked(self) -> None:
        self.project_clicked.emit(self._session_id or "")

    def rebuild_project_menu(self) -> QMenu:
        """(Re)build the lightweight project panel. Composer only emits signals;
        the window layer owns the AppService calls."""
        if self.project_menu is not None:
            self.project_menu.deleteLater()
        menu = QMenu(self)
        self.project_menu = menu

        c = colors()
        menu.setStyleSheet(
            f"QMenu {{ background:{c['surface_2']}; color:{c['text']}; "
            f"border:1px solid {c['line']}; border-radius:10px; padding:8px; }}"
            f"QMenu::item {{ padding:7px 18px 7px 10px; border-radius:6px; }}"
            f"QMenu::item:selected {{ background:{c['surface_4']}; }}"
            f"QMenu::item:disabled {{ color:{c['text_3']}; }}"
            f"QMenu::separator {{ height:1px; background:{c['line']}; margin:6px 10px; }}"
        )

        ws = self._project_workspace
        # 当前目录一行 ---------------------------------------------------------
        header = menu.addAction(ws or t("未选择项目", "No project"))
        header.setEnabled(False)
        menu.addSeparator()

        # 动作组 ---------------------------------------------------------------
        choose_label = (
            t("切换工作目录…", "Switch folder…") if ws else t("选择项目文件夹…", "Choose project folder…")
        )
        act_choose = menu.addAction(choose_label)
        act_choose.triggered.connect(
            lambda: self.workspace_chosen.emit(self._session_id or "", "browse")
        )
        act_remove = menu.addAction(t("移除当前工作目录", "Remove workspace"))
        act_remove.setEnabled(bool(ws))
        act_remove.triggered.connect(
            lambda: self.workspace_chosen.emit(self._session_id or "", "")
        )
        menu.addSeparator()

        # 提示组 ---------------------------------------------------------------
        hint = menu.addAction(
            t(
                "切换工作目录会撤销写/终端授权，需重新确认",
                "Switching workspace revokes write/terminal grants; re-confirm",
            )
        )
        hint.setEnabled(False)
        menu.addSeparator()

        # 授权状态组 -----------------------------------------------------------
        grant_head = menu.addAction(t("授权状态", "Permissions"))
        grant_head.setEnabled(False)
        active_grants = {g["permission"]: g for g in self._project_grants if not g.get("revoked_at")}
        for key, label in (
            ("read", t("读取", "Read")),
            ("write", t("写入", "Write")),
            ("terminal", t("Shell", "Shell")),
            ("dangerous", t("危险命令", "Dangerous")),
        ):
            enabled = bool(self._project_permissions.get(key))
            granted = key in active_grants
            state = t("已开启", "On") if enabled else t("关闭", "Off")
            if granted:
                state += t(" · 用户授权", " · user-granted")
            state_act = menu.addAction(f"{label} · {state}")
            state_act.setEnabled(False)
            if key in ("write", "terminal"):
                if enabled:
                    toggle = menu.addAction(t(f"撤销 {label}", f"Revoke {label}"))
                    toggle.triggered.connect(
                        lambda _c=False, k=key: self.permission_action.emit(self._session_id or "", k, False)
                    )
                else:
                    toggle = menu.addAction(t(f"授权 {label}", f"Grant {label}"))
                    toggle.setEnabled(bool(ws))
                    if not ws:
                        toggle.setToolTip(t("请先选择项目工作区", "Pick a workspace first"))
                    toggle.triggered.connect(
                        lambda _c=False, k=key: self.permission_action.emit(self._session_id or "", k, True)
                    )
        return menu

    def show_project_menu(self, pos: QPoint) -> None:
        menu = self.rebuild_project_menu()
        menu.exec(pos)

    def project_actions(self) -> list[QAction]:
        if self.project_menu is None:
            self.rebuild_project_menu()
        return list(self.project_menu.actions())

    def bind_stop(self, bridge, stop_session) -> None:
        self._bridge = bridge
        bridge.stop_state_changed.connect(self._stop_changed)
        self.stop_requested.connect(lambda sid: bridge.request_stop(sid, stop_session))

    def _stop_changed(self, session_id: str) -> None:
        if self._session_id == session_id:
            self._confirm_timer.stop()
            self._render_action()

    def set_activity(self, session_id: str, busy: bool) -> None:
        if (session_id, busy) == (self._session_id, self._busy):
            return
        self._confirm_timer.stop()
        self._session_id = session_id
        self._busy = busy
        self._render_action()

    def _render_action(self) -> None:
        stopping = self._busy and self._bridge and self._bridge.is_stopping(self._session_id)
        self.send.setEnabled(not stopping)
        if self._busy:
            label = t("停止", "Stop")
            if stopping:
                label = t("停止中", "Stopping")
            elif self._confirm_timer.isActive():
                label = t("确认停止？", "Confirm stop?")
            self.send.setText(label)
            self.send.setIcon(QIcon())
            self.send.setFixedWidth(self.send.fontMetrics().horizontalAdvance(label) + 24)
            self.send.setStyleSheet(
                f"QPushButton{{background:{colors()['surface_2']};color:{colors()['text_2']};"
                f"border:1px solid {colors()['line']};border-radius:8px;}}"
            )
        else:
            self.send.setText("")
            self.send.setFixedWidth(30)
            self.send.setIcon(icon("arrow-up", colors()["primary_fg"], 16))
            self.send.setStyleSheet(self._send_style)

    def _click_action(self) -> None:
        if not self._busy:
            self._submit()
        elif self._confirm_timer.remainingTime() > 0:
            self._confirm_timer.stop()
            self.stop_requested.emit(self._session_id)
        else:
            self._confirm_timer.start()
            self._render_action()

    def _submit(self) -> None:
        if self._busy:
            return
        text = self.input.toPlainText().strip()
        if not text:
            return
        self.input.clear()
        self.submitted.emit(text)

    def eventFilter(self, obj, event):
        if obj is self.input and event.type() == QEvent.Type.KeyPress:
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not (
                event.modifiers() & Qt.KeyboardModifier.ShiftModifier
            ):
                self._submit()
                return True
        return super().eventFilter(obj, event)


class Section(QWidget):
    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(7)
        head = QHBoxLayout()
        label = SectionLabel(title)
        head.addWidget(label)
        head.addStretch(1)
        self.head = head
        self.lay.addLayout(head)
        self.body = QVBoxLayout()
        self.body.setSpacing(5)
        self.lay.addLayout(self.body)

    def add(self, widget: QWidget) -> None:
        self.body.addWidget(widget)


class KeyValue(QWidget):
    def __init__(self, key: str, value: str = "", parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 3, 0, 3)
        self.k = QLabel(key)
        self.k.setStyleSheet(f"color:{colors()['text_3']};font-size:10px;")
        self.v = QLabel(value)
        self.v.setStyleSheet(f"color:{colors()['text_2']};font-size:10px;")
        self.v.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.v.setWordWrap(False)
        lay.addWidget(self.k)
        lay.addStretch(1)
        lay.addWidget(self.v)

    def set_value(self, value: str) -> None:
        self.v.setText(value)


class RunInspector(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Inspector")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setMinimumWidth(260)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 12)
        lay.setSpacing(13)
        head = QHBoxLayout()
        title = QLabel(t("运行检查器", "Run inspector").upper())
        title.setStyleSheet(f"color:{colors()['text_3']};font-size:9px;font-weight:700;letter-spacing:1px;")
        head.addWidget(title)
        head.addStretch(1)
        self.close_btn = IconButton("x", 24)
        head.addWidget(self.close_btn)
        lay.addLayout(head)
        self.agent_card = Card()
        ac = QHBoxLayout(self.agent_card)
        ac.setContentsMargins(10, 9, 10, 9)
        ac.setSpacing(8)
        self.avatar = QLabel("--")
        self.avatar.setFixedSize(32, 32)
        self.avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.avatar.setStyleSheet(
            f"background:{colors()['purple_soft']};color:{colors()['purple']};border-radius:16px;font-weight:700;font-size:10px;"
        )
        ac.addWidget(self.avatar)
        ident = QVBoxLayout()
        ident.setSpacing(1)
        self.agent_name = QLabel("—")
        self.agent_name.setStyleSheet(f"font-size:11.5px;font-weight:650;color:{colors()['text']};")
        self.agent_sub = QLabel("—")
        self.agent_sub.setStyleSheet(f"font-size:9px;color:{colors()['text_3']};")
        ident.addWidget(self.agent_name)
        ident.addWidget(self.agent_sub)
        ac.addLayout(ident, 1)
        self.status_pill = Pill(status_text("idle"), "idle")
        ac.addWidget(self.status_pill)
        lay.addWidget(self.agent_card)

        self.task_section = Section(t("当前任务", "Current task"))
        self.task_title = QLabel(t("暂无关联任务", "No linked task"))
        self.task_title.setWordWrap(True)
        self.task_title.setStyleSheet(f"font-size:11px;font-weight:600;color:{colors()['text']};")
        self.task_meta = QLabel("—")
        self.task_meta.setStyleSheet(f"font-size:9px;color:{colors()['text_3']};")
        self.progress = QFrame()
        self.progress.setFixedHeight(4)
        self.progress.setStyleSheet(f"background:{colors()['line_soft']};border-radius:2px;")
        self.progress_inner = QFrame(self.progress)
        self.progress_inner.setStyleSheet(f"background:{colors()['lime']};border-radius:2px;")
        self.task_section.body.addWidget(self.task_title)
        self.task_section.body.addWidget(self.task_meta)
        self.task_section.body.addWidget(self.progress)
        lay.addWidget(self.task_section)

        self.runtime = Section(t("运行时", "Runtime"))
        self.kv_model = KeyValue("Model", "—")
        self.kv_workspace = KeyValue(t("工作目录", "Workspace"), "—")
        self.kv_thread = KeyValue("Thread", "—")
        self.kv_elapsed = KeyValue(t("已运行", "Elapsed"), "—")
        for kv in (self.kv_model, self.kv_workspace, self.kv_thread, self.kv_elapsed):
            self.runtime.add(kv)
        lay.addWidget(self.runtime)

        self.perms = Section(t("权限", "Permissions"))
        self.perm_row = QHBoxLayout()
        self.perm_row.setSpacing(4)
        self.perms.body.addLayout(self.perm_row)
        lay.addWidget(self.perms)

        self.grants = Section(t("授权", "Grants"))
        self.grant_rows = QVBoxLayout()
        self.grant_rows.setSpacing(3)
        self.grants.body.addLayout(self.grant_rows)
        lay.addWidget(self.grants)

        self.context = Section(t("上下文", "Context"))
        self.ctx_label = QLabel("—")
        self.ctx_label.setStyleSheet(f"color:{colors()['text_2']};font-size:9.5px;")
        self.ctx_label.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.context.head.insertWidget(1, self.ctx_label)
        self.ctx_bar = QFrame()
        self.ctx_bar.setFixedHeight(4)
        self.ctx_bar.setStyleSheet(f"background:{colors()['line_soft']};border-radius:2px;")
        self.ctx_inner = QFrame(self.ctx_bar)
        self.ctx_inner.setStyleSheet(f"background:{colors()['blue']};border-radius:2px;")
        self.context.body.addWidget(self.ctx_bar)
        self.ctx_bar.setVisible(False)
        lay.addWidget(self.context)

        lay.addStretch(1)
        actions = QHBoxLayout()
        self.pause = QPushButton(t("暂停", "Pause"))
        self.pause.setIcon(icon("pause", colors()["text_2"], 14))
        self.stop = QPushButton(t("停止", "Stop"))
        self.stop.setObjectName("Danger")
        self.stop.setIcon(icon("stop", colors()["red"], 14))
        actions.addWidget(self.pause)
        actions.addWidget(self.stop)
        lay.addLayout(actions)
        self.set_session(None)

    def set_session(self, session, grants: list[dict[str, Any]] | None = None) -> None:
        if session is None:
            self.agent_name.setText("—")
            self.agent_sub.setText("—")
            self.status_pill.set_tone("idle", status_text("idle"))
            self.avatar.setText("--")
            self.kv_workspace.set_value("—")
            self._clear_grant_rows()
            return
        self.agent_name.setText(session.name)
        self.agent_sub.setText(session.model_display_name)
        self.avatar.setText(_initials(session.name))
        status = str(session.status)
        tone = {"running": "running", "tool": "running", "failed": "error", "paused": "paused"}.get(status, "idle")
        self.status_pill.set_tone(tone, status_text(status))
        self.kv_model.set_value(session.model_display_name)
        self.kv_workspace.set_value(
            session.workspace_path or t("未选择项目（仅聊天）", "No project (chat only)")
        )
        route, _ = _route_info(session.adapter_type)
        self.kv_thread.set_value(f"{route} · {session.id[:8]}")
        for i in reversed(range(self.perm_row.count())):
            item = self.perm_row.takeAt(i)
            if item.widget():
                item.widget().deleteLater()
        for key, label in (("read", "Read"), ("write", "Write"), ("terminal", "Terminal"), ("dangerous", "Dangerous")):
            enabled = bool((session.permissions or {}).get(key))
            chip = QLabel(label)
            chip.setStyleSheet(
                f"color:{colors()['lime'] if enabled else colors()['text_3']};"
                f"border:1px solid {colors()['line']};border-radius:4px;padding:2px 5px;font-size:8.5px;"
            )
            self.perm_row.addWidget(chip)
        self.perm_row.addStretch(1)
        self._render_grants(session.permissions or {}, grants or [])

    def _clear_grant_rows(self) -> None:
        for i in reversed(range(self.grant_rows.count())):
            item = self.grant_rows.takeAt(i)
            if item.widget():
                item.widget().deleteLater()

    def _render_grants(self, permissions: dict[str, bool], grants: list[dict[str, Any]]) -> None:
        self._clear_grant_rows()
        active = {g["permission"]: g for g in grants if not g.get("revoked_at")}
        for key, label in (
            ("read", t("读取", "Read")),
            ("write", t("写入", "Write")),
            ("terminal", t("Shell", "Shell")),
            ("dangerous", t("危险命令", "Dangerous")),
        ):
            enabled = bool(permissions.get(key))
            note = t("用户授权", "user-granted") if key in active else t("会话配置", "session profile")
            value = (t("开启", "On") if enabled else t("关闭", "Off")) + f" · {note}"
            self.grant_rows.addWidget(KeyValue(label, value))

    def set_task(self, task, budget=None) -> None:
        if task is None:
            self.task_title.setText(t("暂无关联任务", "No linked task"))
            self.task_meta.setText("—")
            self._set_progress(0)
            return
        self.task_title.setText(task.title)
        usage = budget.usage if budget else {}
        self.task_meta.setText(
            f"{status_text(task.status)} · {usage.get('tool_calls', 0)} tools · {usage.get('total_tokens', 0)} tokens"
        )
        progress = task.progress or {}
        percent = int(progress.get("percent", 0) or 0)
        if not percent and progress.get("step") and progress.get("steps"):
            percent = int(int(progress["step"]) / max(1, int(progress["steps"])) * 100)
        self._set_progress(percent)
        self.kv_elapsed.set_value(f"{usage.get('wall_seconds', 0)}s")

    def _set_progress(self, percent: int) -> None:
        self._progress_percent = max(0, min(100, percent))
        self._layout_progress()

    def _layout_progress(self) -> None:
        width = max(1, self.progress.width())
        self.progress_inner.setGeometry(0, 0, int(width * getattr(self, "_progress_percent", 0) / 100), 4)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._layout_progress()
