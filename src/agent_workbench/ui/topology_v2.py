from __future__ import annotations

import asyncio
import math
from datetime import datetime
from typing import Any

from PySide6.QtCore import QPointF, QRectF, QSettings, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPainterPathStroker, QPen
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGraphicsItem,
    QGraphicsObject,
    QGraphicsPathItem,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from agent_workbench.application.service import AppService
from agent_workbench.ui.components import Dot, IconButton, PEER_SIGNAL_EVENTS, Pill, SectionLabel
from agent_workbench.ui.design import colors, connect_theme, theme_bus
from agent_workbench.ui.dialogs_v2 import ConnectDialog
from agent_workbench.ui.i18n import status_text, t
from agent_workbench.ui.icons import icon

NODE_W = 218
NODE_H = 116


def _tone(status: str) -> str:
    return {
        "running": "live",
        "tool": "live",
        "queued": "info",
        "failed": "error",
        "paused": "warning",
        "ended": "idle",
        "idle": "idle",
    }.get(status, "idle")


class AgentNode(QGraphicsObject):
    def __init__(self, session, view: "TopologyView"):
        super().__init__()
        self.session = session
        self.view = view
        self.setFlags(
            QGraphicsItem.GraphicsItemFlag.ItemIsMovable
            | QGraphicsItem.GraphicsItemFlag.ItemIsSelectable
            | QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges
        )
        self.setAcceptHoverEvents(True)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setZValue(10)
        self.edges: list[TopologyEdge] = []
        self.hovered = False
        self.status_key = str(session.status)
        self.status = status_text(self.status_key)
        self.progress = 0
        self.collab_count = 0
        icon_ = {"pydantic_ai": "cpu", "codex": "terminal", "web_playwright": "globe"}.get(session.adapter_type, "layers")
        self.icon_name = icon_
        self.route = {"pydantic_ai": "API", "codex": "NATIVE", "web_playwright": "WEB"}.get(session.adapter_type, "A2A")
        self._pixmap = None

    def boundingRect(self) -> QRectF:
        return QRectF(-2, -2, NODE_W + 4, NODE_H + 4)

    def paint(self, p: QPainter, option, widget=None) -> None:
        c = colors()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(0, 0, NODE_W, NODE_H)
        path = QPainterPath()
        path.addRoundedRect(rect, 12, 12)
        p.fillPath(path, QBrush(QColor(c["surface_2"])))
        border = c["lime"] if self.isSelected() else (c["line"] if not self.hovered else c["text_3"])
        p.setPen(QPen(QColor(border), 1.6 if self.isSelected() else 1))
        p.drawPath(path)

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(QColor(c["surface_3"])))
        p.drawRoundedRect(QRectF(12, 12, 30, 30), 8, 8)
        self._pixmap = icon(self.icon_name, c["text_2"], 16).pixmap(16, 16)
        p.drawPixmap(19, 19, self._pixmap)

        p.setPen(QColor(c["text"]))
        f = QFont("Segoe UI Variable Text", 9)
        f.setWeight(QFont.Weight.DemiBold)
        p.setFont(f)
        p.drawText(QRectF(50, 12, 130, 15), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.session.name[:18])
        f2 = QFont("Segoe UI Variable Text", 7)
        p.setFont(f2)
        p.setPen(QColor(c["text_3"]))
        p.drawText(QRectF(50, 27, 130, 13), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.session.model_display_name[:22])

        route_color = {"API": c["blue"], "WEB": c["purple"], "NATIVE": c["amber"], "A2A": c["green"]}.get(self.route, c["text_3"])
        route_bg = {"API": c["blue_soft"], "WEB": c["purple_soft"], "NATIVE": c["amber_soft"], "A2A": c["green_soft"]}.get(self.route, c["surface_3"])
        p.setBrush(QBrush(QColor(route_bg)))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(QRectF(12, 51, 42, 15), 4, 4)
        p.setPen(QColor(route_color))
        f3 = QFont("Segoe UI Variable Text", 6)
        f3.setWeight(QFont.Weight.Bold)
        p.setFont(f3)
        p.drawText(QRectF(12, 51, 42, 15), Qt.AlignmentFlag.AlignCenter, self.route)

        if self.collab_count:
            p.setBrush(QBrush(QColor(c["surface_3"])))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(QRectF(60, 51, 50, 15), 4, 4)
            p.setPen(QColor(c["text_3"]))
            p.setFont(QFont("Segoe UI Variable Text", 6))
            p.drawText(
                QRectF(60, 51, 50, 15),
                Qt.AlignmentFlag.AlignCenter,
                t(f"协作 {self.collab_count}", f"Collab {self.collab_count}"),
            )

        dot_color = {
            "running": c["lime"],
            "tool": c["lime"],
            "completed": c["green"],
            "idle": c["green"],
            "failed": c["red"],
            "paused": c["amber"],
            "queued": c["blue"],
            "unknown": c["text_3"],
        }.get(self.status_key, c["text_3"])
        p.setBrush(QBrush(QColor(dot_color)))
        p.drawEllipse(QPointF(163, 57), 3.2, 3.2)
        p.setPen(QColor(c["text_3"]))
        p.setFont(QFont("Segoe UI Variable Text", 6.5))
        p.drawText(QRectF(171, 50, 38, 14), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, (self.status.upper() if self.status.isascii() else self.status)[:8])

        p.setPen(QColor(c["text_3"]))
        p.setFont(QFont("Segoe UI Variable Text", 7))
        p.drawText(QRectF(12, 73, NODE_W - 24, 13), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "task · " + (self.view.page.task_title(self.session.id) or "—")[:26])

        p.setBrush(QBrush(QColor(c["line_soft"])))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(QRectF(12, 94, NODE_W - 24, 3), 1.5, 1.5)
        if self.progress:
            p.setBrush(QBrush(QColor(c["lime"])))
            p.drawRoundedRect(QRectF(12, 94, (NODE_W - 24) * min(100, self.progress) / 100, 3), 1.5, 1.5)
        p.setPen(QColor(c["text_3"]))
        p.setFont(QFont("Segoe UI Variable Text", 6.5))
        p.drawText(QRectF(12, 100, 70, 11), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, f"{self.progress}%")
        p.drawText(QRectF(NODE_W - 120, 100, 108, 11), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"#{self.session.id[-6:]}")

    def set_collab_count(self, count: int) -> None:
        count = max(0, int(count))
        if count != self.collab_count:
            self.collab_count = count
            self.update()

    def set_status(self, status: str, progress: int = 0) -> None:
        key = str(status)
        label = status_text(key)
        if label != self.status or key != self.status_key or progress != self.progress:
            self.status_key = key
            self.status = label
            self.progress = progress
            self.update()

    def set_signal(self, signal: dict[str, Any]) -> None:
        status = "unknown" if signal.get("stale") else str(signal.get("status") or "idle")
        if status == "idle" and signal.get("turn_status") == "completed":
            status = "completed"
        self.set_status(status, self.progress)
        age = signal.get("last_event_age_s")
        pending = int(signal.get("pending_deliveries") or 0)
        self.setToolTip(
            t(
                f"状态：{status_text(status)}\n最后更新：{age:.1f}s 前\n待处理投递：{pending}",
                f"Status: {status_text(status)}\nUpdated: {age:.1f}s ago\nPending deliveries: {pending}",
            )
            if isinstance(age, (int, float))
            else t(
                f"状态：{status_text(status)}\n待处理投递：{pending}",
                f"Status: {status_text(status)}\nPending deliveries: {pending}",
            )
        )

    def itemChange(self, change, value):
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
            for edge in list(self.edges):
                edge.update_path()
        elif change == QGraphicsItem.GraphicsItemChange.ItemSelectedHasChanged:
            if self.isSelected():
                self.view.node_selected(self)
        return super().itemChange(change, value)

    def hoverEnterEvent(self, event) -> None:
        self.hovered = True
        self.update()
        super().hoverEnterEvent(event)

    def hoverLeaveEvent(self, event) -> None:
        self.hovered = False
        self.update()
        super().hoverLeaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        super().mouseReleaseEvent(event)
        self.view.save_positions()

    def mousePressEvent(self, event) -> None:
        if self.view.connect_mode and event.button() == Qt.MouseButton.LeftButton:
            self.view.register_connect_click(self.session.id)
            event.accept()
            return
        super().mousePressEvent(event)
        self.view.node_selected(self)

    def center_right(self) -> QPointF:
        return self.pos() + QPointF(NODE_W, NODE_H / 2)

    def center_left(self) -> QPointF:
        return self.pos() + QPointF(0, NODE_H / 2)

    def middle(self) -> QPointF:
        return self.pos() + QPointF(NODE_W / 2, NODE_H / 2)


class TopologyEdge(QGraphicsPathItem):
    def __init__(
        self,
        source: AgentNode,
        target: AgentNode,
        collaboration=None,
        direction: str = "one_way",
        mode: str = "relay",
        lane: int = 0,
    ):
        super().__init__()
        self.source = source
        self.target = target
        self.collaboration = collaboration
        self.direction = direction
        self.mode = mode
        self.lane = lane
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, True)
        self.setZValue(1 + abs(lane) * 0.01)
        self.setAcceptHoverEvents(True)
        self.hovered = False
        source.edges.append(self)
        target.edges.append(self)
        self.update_path()

    def update_path(self) -> None:
        a = self.source.center_right()
        b = self.target.center_left()
        if b.x() < a.x():
            a = self.source.center_left()
            b = self.target.center_right()
        dx = max(60.0, abs(b.x() - a.x()) * 0.45)
        offset = float(self.lane) * 22.0
        c1 = QPointF(a.x() + dx, a.y() + offset)
        c2 = QPointF(b.x() - dx, b.y() + offset)
        path = QPainterPath(a)
        path.cubicTo(c1, c2, b)
        self.setPath(path)

    def shape(self):
        stroker = QPainterPathStroker()
        stroker.setWidth(14)
        return stroker.createStroke(self.path())

    def paint(self, p: QPainter, option, widget=None) -> None:
        c = colors()
        if self.isSelected():
            pen = QPen(QColor(c["lime"]), 2.0)
        elif self.hovered:
            pen = QPen(QColor(c["text_2"]), 1.6)
        else:
            pen = QPen(QColor(c["line"]), 1.4)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(self.path())
        mid = self.path().pointAtPercent(0.5)
        p.setPen(QColor(c["text_3"]))
        p.setFont(QFont("Segoe UI Variable Text", 6.5))
        collab_tag = f" · {self.collaboration.id[-4:]}" if self.collaboration is not None else ""
        p.drawText(
            QRectF(mid.x() - 54, mid.y() - 17, 108, 12),
            Qt.AlignmentFlag.AlignCenter,
            f"{self.mode} · {'↔' if self.direction == 'two_way' else '→'}{collab_tag}",
        )

    def hoverEnterEvent(self, event) -> None:
        self.hovered = True
        self.update()
        super().hoverEnterEvent(event)

    def hoverLeaveEvent(self, event) -> None:
        self.hovered = False
        self.update()
        super().hoverLeaveEvent(event)

    def mousePressEvent(self, event) -> None:
        super().mousePressEvent(event)
        self.scene().views()[0].edge_selected(self)


class TopologyView(QGraphicsView):
    def __init__(self, page: "TopologyPage"):
        super().__init__()
        self.page = page
        self.setRenderHints(
            QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing | QPainter.RenderHint.SmoothPixmapTransform
        )
        self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setBackgroundBrush(QBrush(QColor(colors()["canvas"])))
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setScene(QGraphicsScene(self))
        self.scene().setSceneRect(0, 0, 1800, 1100)
        self.nodes: dict[str, AgentNode] = {}
        self.edges: list[TopologyEdge] = []
        self.connect_mode = False
        self.connect_source: str | None = None
        self._panning = False
        self._pan_start = None
        self._selected_edge: TopologyEdge | None = None
        connect_theme(self, self._theme_changed)

    def _theme_changed(self, _mode: str) -> None:
        self.setBackgroundBrush(QBrush(QColor(colors()["canvas"])))
        self.viewport().update()

    def wheelEvent(self, event) -> None:
        factor = 1.14 if event.angleDelta().y() > 0 else 1 / 1.14
        self.scale(factor, factor)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.MiddleButton:
            self._panning = True
            self._pan_start = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._panning and self._pan_start is not None:
            delta = event.position() - self._pan_start
            self._pan_start = event.position()
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - int(delta.x()))
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - int(delta.y()))
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.MiddleButton:
            self._panning = False
            self.setCursor(Qt.CursorShape.ArrowCursor)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def build(self) -> None:
        scene = self.scene()
        scene.clear()
        self.nodes.clear()
        self.edges.clear()
        settings = QSettings("AgentWorkbench", "AgentWorkbench")
        sessions = self.page.service.list_sessions()
        for i, session in enumerate(sessions):
            node = AgentNode(session, self)
            key = f"ui/topology/{session.id}"
            pos = settings.value(key, None)
            if isinstance(pos, QPointF):
                node.setPos(pos)
            elif isinstance(pos, str) and "," in pos:
                try:
                    x, y = pos.split(",", 1)
                    node.setPos(float(x), float(y))
                except ValueError:
                    node.setPos(80 + (i % 3) * 300, 90 + (i // 3) * 190)
            else:
                node.setPos(80 + (i % 3) * 300, 90 + (i // 3) * 190)
            task = self.page.task_for(session.id)
            progress = 0
            if task:
                p = task.progress or {}
                progress = int(p.get("percent", 0) or 0)
            node.progress = progress
            scene.addItem(node)
            self.nodes[session.id] = node

        lane_counts: dict[tuple[str, str], int] = {}
        seen_edges: set[tuple[str, str, str]] = set()
        for collab in self.page.service.list_collaborations():
            if collab.status in ("ended", "failed"):
                continue
            try:
                collab_edges = self.page.service.repo.collab_edges.list(collab.id)
            except Exception:
                collab_edges = []
            pairs = [(e.source_session_id, e.target_session_id) for e in collab_edges]
            if not pairs:
                members = self.page.service.repo.collaborations.members(collab.id)
                if len(members) != 2:
                    # A multi-member collaboration without explicit edges has
                    # no defined routing; do not invent a single initiator edge.
                    continue
                pairs = [(collab.initiator_session_id, collab.partner_session_id)]
            for a, b in pairs:
                if a not in self.nodes or b not in self.nodes or a == b:
                    continue
                key = (collab.id, a, b)
                if key in seen_edges:
                    continue
                seen_edges.add(key)
                pair_key = (a, b) if a < b else (b, a)
                lane = lane_counts.get(pair_key, 0)
                lane_counts[pair_key] = lane + 1
                edge = TopologyEdge(
                    self.nodes[a], self.nodes[b], collab, collab.direction, collab.mode, lane
                )
                scene.addItem(edge)
                self.edges.append(edge)
        collab_sets: dict[str, set[str]] = {sid: set() for sid in self.nodes}
        for edge in self.edges:
            if edge.collaboration is None:
                continue
            collab_sets[edge.source.session.id].add(edge.collaboration.id)
            collab_sets[edge.target.session.id].add(edge.collaboration.id)
        for sid, node in self.nodes.items():
            node.set_collab_count(len(collab_sets[sid]))
        self.fit()

    def fit(self) -> None:
        if not self.nodes:
            self.resetTransform()
            return
        rect = self.scene().itemsBoundingRect().adjusted(-40, -40, 40, 40)
        self.fitInView(rect, Qt.AspectRatioMode.KeepAspectRatio)
        if self.transform().m11() > 1.4:
            self.resetTransform()
            self.centerOn(rect.center())

    def zoom_in(self) -> None:
        self.scale(1.18, 1.18)

    def zoom_out(self) -> None:
        self.scale(1 / 1.18, 1 / 1.18)

    def auto_layout(self) -> None:
        sessions = list(self.nodes.values())
        cols = max(1, int(math.ceil(math.sqrt(len(sessions)))))
        for i, node in enumerate(sessions):
            node.setPos(80 + (i % cols) * 300, 90 + (i // cols) * 190)
        self.fit()
        self.save_positions()

    def save_positions(self) -> None:
        settings = QSettings("AgentWorkbench", "AgentWorkbench")
        for sid, node in self.nodes.items():
            settings.setValue(f"ui/topology/{sid}", node.pos())

    def set_connect_mode(self, enabled: bool) -> None:
        self.connect_mode = enabled
        self.connect_source = None
        self.setDragMode(QGraphicsView.DragMode.NoDrag if enabled else QGraphicsView.DragMode.RubberBandDrag)
        self.setCursor(Qt.CursorShape.CrossCursor if enabled else Qt.CursorShape.ArrowCursor)
        self.page.set_connect_hint(enabled, None)

    def register_connect_click(self, session_id: str) -> None:
        if self.connect_source is None:
            self.connect_source = session_id
            self.page.set_connect_hint(True, self.nodes[session_id].session.name)
            return
        if self.connect_source == session_id:
            self.connect_source = None
            self.page.set_connect_hint(True, None)
            return
        source = self.connect_source
        self.connect_source = None
        self.page.create_connection(source, session_id)

    def node_selected(self, node: AgentNode) -> None:
        self.page.show_node(node)
        self._selected_edge = None

    def edge_selected(self, edge: TopologyEdge) -> None:
        self.page.show_edge(edge)
        self._selected_edge = edge

    def selected_node(self) -> AgentNode | None:
        for item in self.scene().selectedItems():
            if isinstance(item, AgentNode):
                return item
        return None


class TopologyPage(QWidget):
    memory_space_requested = Signal(str, str)  # space_id, kind

    def __init__(self, service: AppService, parent=None):
        super().__init__(parent)
        self.service = service
        self._task_cache: dict[str, Any] = {}
        self._selected_node: AgentNode | None = None
        self._selected_edge: TopologyEdge | None = None
        self._did_fit = False
        self._build()
        connect_theme(self, self._restyle)

    def _build(self) -> None:
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        head = QWidget()
        head.setFixedHeight(58)
        head.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        head.setStyleSheet(f"background:{colors()['canvas']};border-bottom:1px solid {colors()['line_soft']};")
        hl = QHBoxLayout(head)
        hl.setContentsMargins(22, 0, 14, 0)
        title = QLabel(t("协作拓扑", "Collaboration topology"))
        title.setStyleSheet("font-size:15px;font-weight:700;letter-spacing:-.2px;")
        self.subtitle = QLabel(t("拖拽节点 · 连线建立协作 · 实时运行状态", "Drag nodes · connect to collaborate · live status"))
        self.subtitle.setStyleSheet(f"color:{colors()['text_3']};font-size:9.5px;")
        hl.addWidget(title)
        hl.addWidget(self.subtitle)
        hl.addStretch(1)
        self.connect_btn = QPushButton(t("连线", "Connect"))
        self.connect_btn.setCheckable(True)
        self.connect_btn.setIcon(icon("link", colors()["text_2"], 14))
        self.connect_btn.toggled.connect(self._toggle_connect)
        hl.addWidget(self.connect_btn)
        self.advanced_btn = QPushButton(t("协作图", "Graph"))
        self.advanced_btn.setIcon(icon("flow", colors()["text_2"], 14))
        self.advanced_btn.clicked.connect(self._open_graph_builder)
        hl.addWidget(self.advanced_btn)
        self.layout_btn = QPushButton(t("自动布局", "Auto layout"))
        self.layout_btn.setIcon(icon("layers", colors()["text_2"], 14))
        self.layout_btn.clicked.connect(lambda: self.view.auto_layout())
        hl.addWidget(self.layout_btn)
        fit_btn = IconButton("eye", 28, t("适应画布", "Fit"))
        fit_btn.clicked.connect(lambda: self.view.fit())
        hl.addWidget(fit_btn)
        minus = IconButton("minus", 28, t("缩小", "Zoom out"))
        minus.clicked.connect(lambda: self.view.zoom_out())
        hl.addWidget(minus)
        plus = IconButton("plus", 28, t("放大", "Zoom in"))
        plus.clicked.connect(lambda: self.view.zoom_in())
        hl.addWidget(plus)
        lay.addWidget(head)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        self.view = TopologyView(self)
        canvas_host = QWidget()
        ch = QVBoxLayout(canvas_host)
        ch.setContentsMargins(0, 0, 0, 0)
        ch.setSpacing(0)
        ch.addWidget(self.view, 1)
        self.hint = QLabel(t("选择节点查看详情 · 中键拖动画布 · 滚轮缩放", "Select a node for details · middle-drag to pan · wheel to zoom"))
        self.hint.setFixedHeight(26)
        self.hint.setStyleSheet(f"color:{colors()['text_3']};font-size:9px;padding-left:16px;border-top:1px solid {colors()['line_soft']};")
        ch.addWidget(self.hint)
        body.addWidget(canvas_host, 1)

        self.side = QWidget()
        self.side.setFixedWidth(310)
        self.side.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.side.setStyleSheet(f"background:{colors()['surface']};border-left:1px solid {colors()['line_soft']};")
        sl = QVBoxLayout(self.side)
        sl.setContentsMargins(14, 14, 14, 12)
        sl.setSpacing(10)
        sl.addWidget(SectionLabel(t("节点详情", "Node inspector")))
        self.side_title = QLabel(t("未选择", "Nothing selected"))
        self.side_title.setStyleSheet("font-size:15px;font-weight:700;")
        sl.addWidget(self.side_title)
        self.side_meta = QLabel(t("点击画布中的会话节点或连线", "Click a session node or an edge"))
        self.side_meta.setWordWrap(True)
        self.side_meta.setStyleSheet(f"color:{colors()['text_2']};font-size:10px;")
        sl.addWidget(self.side_meta)
        self.side_card = QFrame()
        self.side_card.setObjectName("Card")
        self.side_card.setMinimumHeight(112)
        self.side_card.setMaximumHeight(220)
        self.side_card.setVisible(False)
        self.side_card.setStyleSheet(f"background:{colors()['surface_2']};border:1px solid {colors()['line_soft']};border-radius:9px;")
        sc = QVBoxLayout(self.side_card)
        sc.setContentsMargins(10, 9, 10, 9)
        self.side_body = QLabel("")
        self.side_body.setWordWrap(True)
        self.side_body.setTextFormat(Qt.TextFormat.PlainText)
        self.side_body.setMinimumHeight(78)
        self.side_body.setStyleSheet(f"color:{colors()['text_2']};font-size:9.5px;line-height:1.6;")
        sc.addWidget(self.side_body)
        sl.addWidget(self.side_card)
        self.open_btn = QPushButton(t("打开此会话", "Open this session"))
        self.open_btn.setObjectName("Ghost")
        self.open_btn.setEnabled(False)
        self._style_open_button(False)
        self.open_btn.clicked.connect(self._open_selected)
        sl.addWidget(self.open_btn)
        self.delete_btn = QPushButton(t("删除所选连线", "Delete selected edge"))
        self.delete_btn.setObjectName("Ghost")
        self.delete_btn.setEnabled(False)
        self.delete_btn.setVisible(False)
        self._style_delete_button(False)
        self.delete_btn.clicked.connect(self._delete_selected_edge)
        sl.addWidget(self.delete_btn)

        sl.addWidget(SectionLabel(t("记忆", "Memory")))
        self.memory_card = QFrame()
        self.memory_card.setObjectName("Card")
        self.memory_rows = QVBoxLayout(self.memory_card)
        self.memory_rows.setContentsMargins(10, 9, 10, 9)
        self.memory_rows.setSpacing(8)
        self.memory_hint = QLabel("")
        self.memory_hint.setWordWrap(True)
        self.memory_hint.setObjectName("Muted")
        self.memory_hint.setStyleSheet("font-size:9px;")
        self.memory_rows.addWidget(self.memory_hint)
        sl.addWidget(self.memory_card)
        sl.addStretch(1)
        sl.addWidget(SectionLabel(t("图例", "Legend")))
        legend = QLabel(t("lime = 运行中 · red = 失败 · amber = 暂停\n实线 = 单向 · 双向箭头 = 双向", "lime = running · red = failed · amber = paused\nline = one-way · ↔ = two-way"))
        legend.setStyleSheet(f"color:{colors()['text_3']};font-size:9px;")
        sl.addWidget(legend)
        body.addWidget(self.side)
        lay.addLayout(body, 1)

    def _restyle(self) -> None:
        self.view.setBackgroundBrush(QBrush(QColor(colors()["canvas"])))
        self.hint.setStyleSheet(f"color:{colors()['text_3']};font-size:9px;padding-left:16px;border-top:1px solid {colors()['line_soft']};")
        self.side.setStyleSheet(f"background:{colors()['surface']};border-left:1px solid {colors()['line_soft']};")

    def refresh(self) -> None:
        self._task_cache.clear()
        self.view.build()
        self.refresh_signals()
        sessions = self.service.list_sessions()
        collab_count = len({
            edge.collaboration.id for edge in self.view.edges
            if edge.collaboration is not None
        })
        self.subtitle.setText(
            t(
                f"{len(sessions)} 个会话 · {collab_count} 个协作 · {len(self.view.edges)} 条有向边",
                f"{len(sessions)} sessions · {collab_count} collaborations · {len(self.view.edges)} edges",
            )
        )
        if not self._did_fit and self.view.viewport().width() > 100:
            self._did_fit = True
            self.view.fit()

    def refresh_signals(self) -> None:
        for session_id, node in self.view.nodes.items():
            signals = self.service.signals_for_session(session_id)
            if signals:
                active = next(
                    (item for item in signals if item.get("status") in ("running", "tool", "queued")),
                    signals[0],
                )
                node.set_signal(active)
            else:
                session = self.service.get_session(session_id)
                if session is not None:
                    node.set_status(session.status, node.progress)

    def _signal_for_node(self, session_id: str, collaboration_id: str | None):
        signals = self.service.signals_for_session(session_id, collaboration_id=collaboration_id)
        if not signals:
            return None
        return next(
            (item for item in signals if item.get("status") in ("running", "tool", "queued")),
            signals[0],
        )

    def task_for(self, session_id: str):
        if session_id not in self._task_cache:
            tasks = self.service.list_tasks(session_id=session_id)
            self._task_cache[session_id] = tasks[0] if tasks else None
        return self._task_cache[session_id]

    def task_title(self, session_id: str) -> str:
        task = self.task_for(session_id)
        return task.title if task else ""

    def update_event(self, event) -> None:
        sid = getattr(event, "session_id", None)
        if not sid:
            return
        node = self.view.nodes.get(sid)
        if node is None:
            return
        signal = None
        if event.kind in PEER_SIGNAL_EVENTS:
            collaboration_id = str(event.data.get("collaboration_id") or "") or None
            signal = self._signal_for_node(sid, collaboration_id)
            if signal is not None:
                node.set_signal(signal)
            elif event.kind == "session_status":
                node.set_status(str(event.data.get("status") or node.status_key), node.progress)
        if event.kind in ("task", "turn_finished") and signal is None:
            task = self.task_for(sid)
            if task:
                self._task_cache[sid] = task
                p = task.progress or {}
                node.set_status(str(task.status), int(p.get("percent", 0) or 0))

    def set_connect_hint(self, enabled: bool, source_name: str | None) -> None:
        if not enabled:
            self.hint.setText(t("选择节点查看详情 · 中键拖动画布 · 滚轮缩放", "Select a node for details · middle-drag to pan · wheel to zoom"))
        elif source_name:
            self.hint.setText(t(f"已选择起点 {source_name} · 点击目标会话建立连接", f"Source {source_name} · click the target session"))
        else:
            self.hint.setText(t("连线模式：依次点击起点和终点会话", "Connect mode: click a source, then a target session"))

    def _toggle_connect(self, checked: bool) -> None:
        self.view.set_connect_mode(checked)

    def _open_graph_builder(self) -> None:
        from agent_workbench.ui.collaboration_builder_dialog import CollaborationBuilderDialog

        selected = self._selected_node.session.id if self._selected_node else None
        dialog = CollaborationBuilderDialog(
            self.service, source_id=selected, parent=self,
        )
        if not dialog.exec():
            return
        members, edges, mode, direction, task = dialog.values()
        if len(members) < 2:
            return
        asyncio.create_task(self._start_graph(members, edges, mode, direction, task))

    async def _start_graph(self, members, edges, mode, direction, task) -> None:
        try:
            await self.service.start_collaboration(
                initiator_session_id=members[0],
                partner_session_id=members[1],
                member_session_ids=members,
                edges=edges,
                mode=mode,
                direction=direction,
                initial_task=task,
            )
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, t("创建协作失败", "Collaboration failed"), f"{type(exc).__name__}: {exc}")
            return
        self.refresh()

    def create_connection(self, source_id: str, target_id: str) -> None:
        source = self.view.nodes.get(source_id)
        target = self.view.nodes.get(target_id)
        if not source or not target:
            return
        dialog = ConnectDialog(source.session.name, target.session.name, self)
        if not dialog.exec():
            self.connect_btn.setChecked(False)
            self.view.set_connect_mode(False)
            return
        mode, direction, task = dialog.values()
        if not task:
            QMessageBox.information(self, t("需要初始任务", "Initial task required"), t("请填写初始任务。", "Enter an initial task."))
            return
        self.connect_btn.setChecked(False)
        self.view.set_connect_mode(False)
        asyncio.create_task(self._start(source_id, target_id, mode, direction, task))

    async def _start(self, source_id: str, target_id: str, mode: str, direction: str, task: str) -> None:
        try:
            await self.service.start_collaboration(
                initiator_session_id=source_id,
                partner_session_id=target_id,
                member_session_ids=[source_id, target_id],
                edges=[(source_id, target_id)],
                mode=mode,
                direction=direction,
                initial_task=task,
            )
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, t("创建协作失败", "Collaboration failed"), f"{type(exc).__name__}: {exc}")
            return
        self.refresh()

    @staticmethod
    def _fmt_memory_time(value: str | None) -> str:
        if not value:
            return "—"
        try:
            dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            return dt.strftime("%m-%d %H:%M")
        except Exception:
            return str(value)[:16]

    def _memory_summary(self, space_id: str) -> tuple[int, int, str]:
        entries = self.service.list_memory_entries(space_id, include_deleted=False)
        contributors = {
            e.get("contributed_session_id") for e in entries if e.get("contributed_session_id")
        }
        last = max((str(e.get("updated_at") or "") for e in entries), default="")
        return len(entries), len(contributors), self._fmt_memory_time(last)

    def _add_memory_row(self, title: str, meta: str, space_id: str, kind: str) -> None:
        row = QWidget()
        rl = QHBoxLayout(row)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(8)
        info = QVBoxLayout()
        info.setSpacing(1)
        title_label = QLabel(title)
        title_label.setStyleSheet(
            f"font-size:10.5px;font-weight:600;color:{colors()['text']};"
        )
        meta_label = QLabel(meta)
        meta_label.setObjectName("Muted")
        meta_label.setStyleSheet("font-size:9px;")
        info.addWidget(title_label)
        info.addWidget(meta_label)
        rl.addLayout(info, 1)
        btn = QPushButton(t("查看", "View"))
        btn.setObjectName("Ghost")
        btn.clicked.connect(
            lambda _c=False, sid=space_id, k=kind: self.memory_space_requested.emit(sid, k)
        )
        rl.addWidget(btn)
        self.memory_rows.addWidget(row)

    def _render_memory_panel(self, session=None) -> None:
        while self.memory_rows.count():
            item = self.memory_rows.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        if session is None:
            self.memory_hint.setText(
                t("选择会话节点后查看其记忆空间；协作关系无独立记忆空间。",
                  "Select a session node to inspect its memory spaces; collaboration edges have no memory space.")
            )
            self.memory_rows.addWidget(self.memory_hint)
            return
        session_space = self.service.ensure_memory_space("session", owner_id=session.id)
        count, contributors, updated = self._memory_summary(session_space["id"])
        self._add_memory_row(
            t("会话记忆", "Session memory"),
            f"{t('条目', 'Entries')} {count} · {t('参与', 'Sessions')} {contributors} · "
            f"{t('更新', 'updated')} {updated}",
            session_space["id"], "session",
        )
        for wg in self.service.list_memory_spaces("workgroup"):
            if wg["status"] != "active":
                continue
            members = self.service.list_workgroup_members(wg["id"], active_only=True)
            member_ids = {m["session_id"] for m in members}
            if session.id not in member_ids:
                continue
            grants = [
                g for g in self.service.list_memory_grants(space_id=wg["id"])
                if g["permission"] == "read"
            ]
            read_members = {g["session_id"] for g in grants if not g.get("revoked_at")}
            wg_count, wg_contributors, wg_updated = self._memory_summary(wg["id"])
            self._add_memory_row(
                wg.get("name") or t("工作组记忆", "Workgroup memory"),
                f"{t('成员', 'Members')} {len(members)} · {t('读权', 'read grants')} {len(read_members)} · "
                f"{t('条目', 'Entries')} {wg_count} · {t('更新', 'updated')} {wg_updated}",
                wg["id"], "workgroup",
            )
        project = self.service.ensure_memory_space("project")
        p_count, p_contributors, p_updated = self._memory_summary(project["id"])
        self._add_memory_row(
            t("项目记忆", "Project memory"),
            f"{t('条目', 'Entries')} {p_count} · {t('参与', 'Sessions')} {p_contributors} · "
            f"{t('更新', 'updated')} {p_updated}",
            project["id"], "project",
        )
        note = QLabel(
            t("项目空间以 owner_id 绑定，迁移工作目录后仍关联，不随文件路径变化。",
              "Project spaces are bound by owner_id; memory stays linked after the directory moves.")
        )
        note.setWordWrap(True)
        note.setObjectName("Muted")
        note.setStyleSheet("font-size:9px;")
        self.memory_rows.addWidget(note)

    def show_node(self, node: AgentNode) -> None:
        self._selected_node = node
        self._selected_edge = None
        session = node.session
        self.side_title.setText(session.name)
        self.side_meta.setText(f"{session.model_display_name}\n{session.workspace_path or '—'}")
        task = self.task_for(session.id)
        incoming = [e for e in self.view.edges if e.target is node]
        outgoing = [e for e in self.view.edges if e.source is node]
        body = f"{t('路线', 'Route')}  {node.route}\n{t('状态', 'Status')}  {status_text(session.status)}\n"
        body += f"{t('任务', 'Task')}  {task.title if task else '—'}\n"
        body += f"{t('入边', 'Incoming')}  {len(incoming)}   {t('出边', 'Outgoing')}  {len(outgoing)}\n"
        body += f"{t('目录', 'Workspace')}  {session.workspace_path or '—'}"
        self.side_body.setText(body)
        self.side_card.setVisible(True)
        self.open_btn.setObjectName("Primary")
        self.open_btn.setEnabled(True)
        self._style_open_button(True)
        self.delete_btn.setObjectName("Ghost")
        self.delete_btn.setEnabled(False)
        self.delete_btn.setVisible(False)
        self._style_delete_button(False)
        self.delete_btn.style().unpolish(self.delete_btn)
        self.delete_btn.style().polish(self.delete_btn)
        self.open_btn.style().unpolish(self.open_btn)
        self.open_btn.style().polish(self.open_btn)
        self.delete_btn.setEnabled(False)
        self._render_memory_panel(session)

    def show_edge(self, edge: TopologyEdge) -> None:
        self._selected_edge = edge
        self._selected_node = None
        self._render_memory_panel(None)
        self.side_title.setText(t("协作连接", "Collaboration edge"))
        self.side_meta.setText(f"{edge.source.session.name}  {'↔' if edge.direction == 'two_way' else '→'}  {edge.target.session.name}")
        collab = edge.collaboration
        body = f"{t('模式', 'Mode')}  {edge.mode}\n{t('方向', 'Direction')}  {edge.direction}\n"
        if collab is not None:
            body += f"{t('状态', 'Status')}  {status_text(collab.status)}\n{t('投递', 'Deliveries')}  {collab.delivery_count}/{collab.max_deliveries}\n"
            body += f"{t('初始任务', 'Initial task')}  {(collab.initial_task or '—')[:80]}"
        self.side_body.setText(body)
        self.side_card.setVisible(True)
        self.open_btn.setObjectName("Ghost")
        self.open_btn.setEnabled(False)
        self._style_open_button(False)
        self._style_delete_button(True)
        self.delete_btn.setObjectName("Danger")
        self.delete_btn.setEnabled(True)
        self.delete_btn.setVisible(True)
        for btn in (self.open_btn, self.delete_btn):
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        self.delete_btn.setEnabled(True)

    def _style_open_button(self, primary: bool) -> None:
        c = colors()
        if primary:
            self.open_btn.setStyleSheet(
                f"QPushButton{{background:{c['primary_bg']};color:{c['primary_fg']};"
                f"border:1px solid {c['primary_bg']};border-radius:6px;font-weight:650;padding:6px 12px;}}"
                f"QPushButton:hover{{background:{c['primary_hover']};border-color:{c['primary_hover']};}}"
            )
        else:
            self.open_btn.setStyleSheet(
                f"QPushButton{{background:transparent;color:{c['text_3']};border:1px solid transparent;"
                "border-radius:6px;padding:6px 12px;}"
            )

    def _style_delete_button(self, danger: bool) -> None:
        c = colors()
        if danger:
            self.delete_btn.setStyleSheet(
                f"QPushButton{{background:{c['red_soft']};color:{c['red']};border:1px solid {c['red']};"
                "border-radius:6px;font-weight:600;padding:6px 12px;}"
            )
        else:
            self.delete_btn.setStyleSheet(
                f"QPushButton{{background:transparent;color:{c['text_2']};border:1px solid {c['line']};"
                "border-radius:6px;padding:6px 12px;}"
            )

    def _open_selected(self) -> None:
        if self._selected_node is not None:
            main = self.window()
            if hasattr(main, "_open_session_window"):
                main._open_session_window(self._selected_node.session.id)

    def _delete_selected_edge(self) -> None:
        edge = self._selected_edge
        if edge is None or edge.collaboration is None:
            return
        answer = QMessageBox.question(
            self,
            t("删除连线", "Delete edge"),
            t("删除后会结束这条协作关系，不再转发消息；会话与历史记录保留。继续？", "Deleting ends this collaboration so messages stop flowing. Sessions and history are kept. Continue?"),
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            self.service.stop_collaboration(edge.collaboration.id, t("用户从拓扑删除关系", "Deleted from topology"))
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, t("删除失败", "Delete failed"), str(exc))
            return
        self.refresh()
        self.side_title.setText(t("已删除", "Deleted"))
        self.side_body.setText("")
        self.side_card.setVisible(False)
        self.delete_btn.setEnabled(False)
        self._style_delete_button(False)
