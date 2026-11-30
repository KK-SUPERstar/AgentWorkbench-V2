from __future__ import annotations

import asyncio
from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtCore import QRectF, QTimer
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from agent_workbench.application.service import AppService
from agent_workbench.ui.components import Card, IconButton, Pill, SectionLabel
from agent_workbench.ui.design import ThemeManager, colors, connect_theme, theme_bus
from agent_workbench.ui.i18n import status_text, t
from agent_workbench.ui.icons import icon


def _spawn(coro):
    """Run a coroutine from a Qt slot; fall back for non-qasync smoke runs."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        asyncio.run(coro)
        return
    loop.create_task(coro)


def _fmt(value: str | None) -> str:
    if not value:
        return "—"
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt.strftime("%m-%d %H:%M")
    except Exception:
        return str(value)[:16]


def _muted(text: str) -> QLabel:
    label = QLabel(text)
    label.setStyleSheet(f"color:{colors()['text_3']};font-size:9.5px;")
    return label


class PageHeader(QWidget):
    def __init__(self, title: str, subtitle: str, parent=None):
        super().__init__(parent)
        self.setFixedHeight(68)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(22, 14, 18, 10)
        col = QVBoxLayout()
        col.setSpacing(2)
        self.title = QLabel(title)
        self.title.setStyleSheet("font-size:20px;font-weight:700;letter-spacing:-.4px;")
        self.subtitle = QLabel(subtitle)
        self.subtitle.setStyleSheet(f"color:{colors()['text_3']};font-size:10px;")
        col.addWidget(self.title)
        col.addWidget(self.subtitle)
        lay.addLayout(col)
        lay.addStretch(1)
        self.actions = QHBoxLayout()
        self.actions.setSpacing(6)
        lay.addLayout(self.actions)


class StatCard(Card):
    def __init__(self, label: str, value: str, hint: str = "", tone: str = "neutral", parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(2)
        head = QHBoxLayout()
        head.addWidget(SectionLabel(label))
        head.addStretch(1)
        dot = QLabel("●")
        dot.setStyleSheet(f"color:{colors().get(tone, colors()['text_3'])};font-size:8px;")
        head.addWidget(dot)
        lay.addLayout(head)
        self.value = QLabel(value)
        self.value.setStyleSheet("font-size:22px;font-weight:700;letter-spacing:-.6px;")
        lay.addWidget(self.value)
        self.hint = QLabel(hint)
        self.hint.setStyleSheet(f"color:{colors()['text_3']};font-size:9px;")
        lay.addWidget(self.hint)


class TasksPage(QWidget):
    def __init__(self, service: AppService, parent=None):
        super().__init__(parent)
        self.service = service
        self._selected_id: str | None = None
        self._build()
        connect_theme(self, self.refresh)

    def _build(self) -> None:
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        head = PageHeader(t("任务", "Tasks"), t("Task / Turn / Delivery 的单一事实来源", "Single source of truth for Task / Turn / Delivery"))
        refresh_btn = IconButton("refresh", 30, t("刷新", "Refresh"))
        refresh_btn.clicked.connect(self.refresh)
        head.actions.addWidget(refresh_btn)
        lay.addWidget(head)

        stats = QHBoxLayout()
        stats.setContentsMargins(22, 6, 18, 8)
        stats.setSpacing(8)
        self.kpi_total = StatCard(t("全部任务", "Total tasks"), "0")
        self.kpi_running = StatCard(t("运行中", "Running"), "0", tone="lime")
        self.kpi_paused = StatCard(t("已暂停", "Paused"), "0", tone="amber")
        self.kpi_delivery = StatCard(t("投递", "Deliveries"), "0", tone="blue")
        for card in (self.kpi_total, self.kpi_running, self.kpi_paused, self.kpi_delivery):
            stats.addWidget(card, 1)
        lay.addLayout(stats)

        body = QHBoxLayout()
        body.setContentsMargins(22, 0, 18, 14)
        body.setSpacing(10)
        table_card = Card()
        tl = QVBoxLayout(table_card)
        tl.setContentsMargins(0, 0, 0, 0)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            [t("任务", "Task"), t("状态", "Status"), t("Owner", "Owner"), t("预算", "Budget"), t("进度", "Progress"), t("更新", "Updated")]
        )
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setWordWrap(False)
        self.table.setTextElideMode(Qt.TextElideMode.ElideRight)
        header = self.table.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, header.ResizeMode.Stretch)
        for col, width in ((1, 90), (2, 142), (3, 82), (4, 72), (5, 128)):
            header.setSectionResizeMode(col, header.ResizeMode.Fixed)
            self.table.setColumnWidth(col, width)
        self.table.verticalHeader().setDefaultSectionSize(34)
        self.table.setStyleSheet(f"QTableWidget::item{{padding-left:8px;padding-right:8px;}}")
        self.table.itemSelectionChanged.connect(self._selection_changed)
        tl.addWidget(self.table)
        body.addWidget(table_card, 1)

        detail = QWidget()
        detail.setFixedWidth(330)
        dl = QVBoxLayout(detail)
        dl.setContentsMargins(0, 0, 0, 0)
        dl.setSpacing(8)
        self.detail_card = Card(raised=True)
        dc = QVBoxLayout(self.detail_card)
        dc.setContentsMargins(12, 11, 12, 11)
        dc.setSpacing(6)
        dc.addWidget(SectionLabel(t("任务详情", "Task detail")))
        self.detail_title = QLabel(t("选择任务", "Select a task"))
        self.detail_title.setWordWrap(True)
        self.detail_title.setStyleSheet("font-size:14px;font-weight:700;")
        dc.addWidget(self.detail_title)
        self.detail_meta = QLabel("")
        self.detail_meta.setWordWrap(True)
        self.detail_meta.setStyleSheet(f"color:{colors()['text_2']};font-size:9.5px;line-height:1.6;")
        dc.addWidget(self.detail_meta)
        self.detail_usage = QLabel("")
        self.detail_usage.setWordWrap(True)
        self.detail_usage.setStyleSheet(f"color:{colors()['text_3']};font-size:9px;")
        dc.addWidget(self.detail_usage)
        dl.addWidget(self.detail_card)
        actions = QHBoxLayout()
        self.pause_btn = QPushButton(t("暂停", "Pause"))
        self.pause_btn.clicked.connect(self._pause)
        self.resume_btn = QPushButton(t("恢复", "Resume"))
        self.resume_btn.clicked.connect(self._resume)
        self.cancel_btn = QPushButton(t("取消", "Cancel"))
        self.cancel_btn.setObjectName("Danger")
        self.cancel_btn.clicked.connect(self._cancel)
        for b in (self.pause_btn, self.resume_btn, self.cancel_btn):
            b.setEnabled(False)
            actions.addWidget(b)
        dl.addLayout(actions)
        self.deliveries = QListWidget()
        self.deliveries.setStyleSheet(f"color:{colors()['text_2']};font-size:9.5px;")
        self.deliveries.setFixedHeight(150)
        dl.addWidget(self.deliveries)
        dl.addStretch(1)
        body.addWidget(detail)
        lay.addLayout(body, 1)

    def refresh(self) -> None:
        tasks = self.service.list_tasks()
        self.kpi_total.value.setText(str(len(tasks)))
        self.kpi_running.value.setText(str(sum(1 for x in tasks if x.status in ("running", "active"))))
        self.kpi_paused.value.setText(str(sum(1 for x in tasks if x.status == "paused")))
        deliveries = 0
        try:
            deliveries = sum(self.service.repo.deliveries.list_by_task(x.id).__len__() for x in tasks)
        except Exception:
            deliveries = 0
        self.kpi_delivery.value.setText(str(deliveries))
        self.table.setRowCount(len(tasks))
        for row, task in enumerate(tasks):
            owner = self.service.get_session(task.owner_session_id) if task.owner_session_id else None
            budget = self.service.task_budget(task.id)
            progress = task.progress or {}
            pct = int(progress.get("percent", 0) or 0)
            cells = [
                task.title,
                status_text(task.status),
                owner.name if owner else "—",
                str(budget.get("status") or "ok") if isinstance(budget, dict) else "—",
                f"{pct}%",
                _fmt(task.updated_at),
            ]
            for col, text in enumerate(cells):
                item = QTableWidgetItem(str(text))
                if col == 0:
                    item.setData(Qt.ItemDataRole.UserRole, task.id)
                if col == 1:
                    tone = {"running": "live", "paused": "warning", "failed": "error", "cancelled": "idle"}.get(task.status, "idle")
                    item.setForeground(QColor(colors().get(tone, colors()["text_2"])))
                self.table.setItem(row, col, item)
        if self._selected_id:
            self._select_by_id(self._selected_id)
        elif tasks:
            self.table.selectRow(0)

    def _select_by_id(self, task_id: str) -> None:
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            if item and item.data(Qt.ItemDataRole.UserRole) == task_id:
                self.table.selectRow(row)
                return

    def _selection_changed(self) -> None:
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return
        item = self.table.item(rows[0].row(), 0)
        if item is None:
            return
        task_id = item.data(Qt.ItemDataRole.UserRole)
        self._selected_id = task_id
        task = self.service.get_task(task_id)
        if task is None:
            return
        self.detail_title.setText(task.title)
        owner = self.service.get_session(task.owner_session_id) if task.owner_session_id else None
        budget = self.service.task_budget(task.id)
        usage = self.service.task_usage(task.id)
        self.detail_meta.setText(
            f"{t('状态', 'Status')}  {status_text(task.status)}\n"
            f"{t('Owner', 'Owner')}  {owner.name if owner else '—'}\n"
            f"{t('目标', 'Goal')}  {(task.goal or '—')[:160]}\n"
            f"{t('创建', 'Created')}  {_fmt(task.created_at)}"
        )
        self.detail_usage.setText(
            f"{t('预算', 'Budget')}  {budget.get('status') if isinstance(budget, dict) else '—'}  ·  "
            f"tokens {usage.get('input_tokens', 0) + usage.get('output_tokens', 0)}  ·  "
            f"tools {usage.get('tool_calls', 0)}"
        )
        self.pause_btn.setEnabled(task.status in ("running", "active"))
        self.resume_btn.setEnabled(task.status == "paused")
        self.cancel_btn.setEnabled(task.status not in ("completed", "cancelled", "failed"))
        self.deliveries.clear()
        for delivery in self.service.task_deliveries(task.id)[:10]:
            sender = self.service.get_session(delivery.sender_session_id)
            recipient = self.service.get_session(delivery.recipient_session_id)
            self.deliveries.addItem(
                f"{sender.name if sender else '—'} → {recipient.name if recipient else '—'}  ·  {delivery.status}  ·  {_fmt(delivery.created_at)}"
            )

    def _pause(self) -> None:
        if not self._selected_id:
            return
        try:
            self.service.pause_task(self._selected_id, t("用户从任务页暂停", "Paused from tasks"))
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, t("暂停失败", "Pause failed"), str(exc))
        self.refresh()

    def _resume(self) -> None:
        if not self._selected_id:
            return
        _spawn(self._resume_async(self._selected_id))

    async def _resume_async(self, task_id: str) -> None:
        try:
            await self.service.resume_task(task_id)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, t("恢复失败", "Resume failed"), str(exc))
        self.refresh()

    def _cancel(self) -> None:
        if not self._selected_id:
            return
        try:
            self.service.cancel_task(self._selected_id, t("用户从任务页取消", "Cancelled from tasks"))
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, t("取消失败", "Cancel failed"), str(exc))
        self.refresh()


class SparkBars(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.values = [0, 0, 0, 0, 0, 0, 0]
        self.setMinimumHeight(120)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_values(self, values: list[int]) -> None:
        self.values = (values + [0] * 7)[:7]
        self.update()

    def paintEvent(self, _event) -> None:
        c = colors()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.rect().adjusted(4, 8, -4, -22)
        if rect.width() <= 0 or rect.height() <= 0:
            return
        high = max(1, max(self.values))
        gap = 8
        bw = min(20, max(8, (rect.width() - gap * 6) / 7))
        total = bw * 7 + gap * 6
        start = rect.left() + max(0, (rect.width() - total) / 2)
        chart_h = min(72, rect.height())
        for i, value in enumerate(self.values):
            x = start + i * (bw + gap)
            h = max(3, chart_h * value / high)
            bar = QRectF(x, rect.bottom() - h, bw, h)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(c["lime"] if value else c["line"]))
            p.drawRoundedRect(bar, 4, 4)
            p.setPen(QColor(c["text_3"]))
            p.setFont(QFont("Segoe UI Variable Text", 7))
            labels = ["一", "二", "三", "四", "五", "六", "日"] if language_zh() else ["M", "T", "W", "T", "F", "S", "S"]
            p.drawText(QRectF(x - 2, rect.bottom() + 4, bw + 4, 14), Qt.AlignmentFlag.AlignCenter, labels[i])


def language_zh() -> bool:
    return t("中", "E") == "中"


class SupervisionPage(QWidget):
    def __init__(self, service: AppService, parent=None):
        super().__init__(parent)
        self.service = service
        self._build()

    def _build(self) -> None:
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        head = PageHeader(t("监督", "Supervision"), t("Supervisor 的态势页，而不是两张表", "A situation room for supervisors, not two tables"))
        manage = QPushButton(t("管理监督器", "Manage supervisors"))
        manage.setObjectName("Primary")
        manage.clicked.connect(self._manage)
        head.actions.addWidget(manage)
        refresh = IconButton("refresh", 30, t("刷新", "Refresh"))
        refresh.clicked.connect(self.refresh)
        head.actions.addWidget(refresh)
        lay.addWidget(head)

        stats = QHBoxLayout()
        stats.setContentsMargins(22, 6, 18, 8)
        stats.setSpacing(8)
        self.kpi_agents = StatCard(t("在控会话", "Sessions under watch"), "0", t("被至少一个监督器覆盖", "Covered by at least one supervisor"), tone="lime")
        self.kpi_alerts = StatCard(t("开放告警", "Open alerts"), "0", t("需要处理的信号", "Signals to resolve"), tone="red")
        self.kpi_rules = StatCard(t("监督器", "Supervisors"), "0", t("remind / auto 两种模式", "remind / auto modes"), tone="blue")
        self.kpi_paused = StatCard(t("自动暂停", "Auto-pause"), "0", t("预算或失败触发时会暂停", "Pauses on budget or failures"), tone="amber")
        for card in (self.kpi_agents, self.kpi_alerts, self.kpi_rules, self.kpi_paused):
            stats.addWidget(card, 1)
        lay.addLayout(stats)

        body = QHBoxLayout()
        body.setContentsMargins(22, 0, 18, 14)
        body.setSpacing(10)

        left = QVBoxLayout()
        left.setSpacing(8)
        targets_card = Card()
        tl = QVBoxLayout(targets_card)
        tl.setContentsMargins(12, 10, 12, 9)
        tl.setSpacing(6)
        tl.addWidget(SectionLabel(t("被监督会话", "Sessions under watch")))
        self.targets = QListWidget()
        self.targets.setStyleSheet(f"color:{colors()['text_2']};font-size:10px;")
        self.targets.setFixedHeight(118)
        tl.addWidget(self.targets)
        left.addWidget(targets_card)

        alerts_card = Card()
        al = QVBoxLayout(alerts_card)
        al.setContentsMargins(12, 10, 12, 9)
        al.setSpacing(6)
        al.addWidget(SectionLabel(t("告警流", "Alert feed")))
        self.alerts = QListWidget()
        self.alerts.setStyleSheet(f"color:{colors()['text_2']};font-size:10px;")
        al.addWidget(self.alerts, 1)
        left.addWidget(alerts_card, 1)
        body.addLayout(left, 3)

        right = QVBoxLayout()
        right.setSpacing(8)
        sup_card = Card()
        sl = QVBoxLayout(sup_card)
        sl.setContentsMargins(12, 10, 12, 9)
        sl.setSpacing(6)
        sl.addWidget(SectionLabel(t("监督器与目标", "Supervisors and targets")))
        self.supervisors = QListWidget()
        self.supervisors.setStyleSheet(f"color:{colors()['text_2']};font-size:10px;")
        sl.addWidget(self.supervisors, 1)
        sup_card.setMaximumHeight(230)
        right.addWidget(sup_card)

        rules_card = Card()
        rl = QVBoxLayout(rules_card)
        rl.setContentsMargins(12, 10, 12, 9)
        rl.setSpacing(5)
        rl.addWidget(SectionLabel(t("规则", "Rules")))
        self.rules = QListWidget()
        self.rules.setStyleSheet(f"color:{colors()['text_2']};font-size:9.5px;")
        self.rules.setFixedHeight(112)
        rl.addWidget(self.rules)
        right.addWidget(rules_card)

        chart_card = Card()
        cl = QVBoxLayout(chart_card)
        cl.setContentsMargins(12, 10, 12, 8)
        cl.setSpacing(2)
        ch = QHBoxLayout()
        ch.addWidget(SectionLabel(t("7 日信号", "7-day signal")))
        ch.addStretch(1)
        self.chart_total = QLabel("0")
        self.chart_total.setStyleSheet(f"color:{colors()['text_3']};font-size:9px;")
        ch.addWidget(self.chart_total)
        cl.addLayout(ch)
        self.chart = SparkBars()
        self.chart.setFixedHeight(120)
        cl.addWidget(self.chart)
        chart_card.setMaximumHeight(190)
        right.addWidget(chart_card)
        right.addStretch(1)
        body.addLayout(right, 2)
        lay.addLayout(body, 1)

    def refresh(self) -> None:
        configs = self.service.list_supervisors()
        alerts = self.service.supervisor_alerts(limit=100)
        targets: list[str] = []
        for config in configs:
            for sid in config.get("target_session_ids") or []:
                if sid not in targets:
                    targets.append(sid)
        self.kpi_agents.value.setText(str(len(targets)))
        open_alerts = sum(1 for a in alerts if a.get("status") == "open")
        self.kpi_alerts.value.setText(str(open_alerts))
        self.kpi_rules.value.setText(str(len(configs)))
        self.kpi_paused.value.setText(str(sum(1 for c in configs if c.get("auto_pause"))))

        self.targets.clear()
        if not targets:
            self.targets.addItem(t("暂无被监督的会话。", "No sessions under watch."))
        for sid in targets:
            session = self.service.get_session(sid)
            if not session:
                continue
            tone = {"running": "●", "tool": "●", "failed": "!", "paused": "Ⅱ"}.get(session.status, "·")
            item = QListWidgetItem(f"{tone}  {session.name}  ·  {status_text(session.status)}  ·  {session.model_display_name}")
            item.setForeground(QColor({"running": colors()["lime"], "failed": colors()["red"], "paused": colors()["amber"]}.get(session.status, colors()["text_2"])))
            self.targets.addItem(item)

        self.alerts.clear()
        if not alerts:
            self.alerts.addItem(t("暂无告警。会话运行时，监督器会在这里留下信号。", "No alerts yet. Signals appear here while sessions run."))
        for alert in alerts[:30]:
            severity = alert.get("severity", "info")
            prefix = {"critical": "!!", "warning": "!", "info": "·"}.get(severity, "·")
            item = QListWidgetItem(f"{prefix}  {alert.get('message', '')}  ·  {_fmt(alert.get('created_at'))}")
            item.setForeground(QColor({"critical": colors()["red"], "warning": colors()["amber"]}.get(severity, colors()["text_2"])))
            item.setToolTip(str(alert.get("detail") or ""))
            self.alerts.addItem(item)

        self.supervisors.clear()
        if not configs:
            self.supervisors.addItem(t("还没有监督器。点击“管理监督器”创建。", "No supervisors yet. Click Manage supervisors."))
        for config in configs:
            names = []
            for sid in config.get("target_session_ids") or []:
                session = self.service.get_session(sid)
                if session:
                    names.append(session.name)
            item = QListWidgetItem(
                f"{config.get('name', '—')}  ·  {(t('自动', 'auto') if config.get('mode') == 'auto' else t('提醒', 'remind'))}\n"
                f"{'、'.join(names) or '—'}"
            )
            item.setData(Qt.ItemDataRole.UserRole, config.get("id"))
            self.supervisors.addItem(item)

        self.rules.clear()
        for label in (
            t("连续 3 次工具失败 → 告警", "3 consecutive tool failures → alert"),
            t("任务预算 ≥ 90% → 告警 / 可自动暂停", "Task budget ≥ 90% → alert / auto-pause"),
            t("会话停滞 > 20 分钟 → 提醒", "Session stalled > 20 min → remind"),
            t("投递失败 / uncertain → 人工介入", "Delivery failed / uncertain → human review"),
        ):
            self.rules.addItem("·  " + label)

        buckets = [0] * 7
        for alert in alerts:
            try:
                dt = datetime.fromisoformat(str(alert.get("created_at", "")).replace("Z", "+00:00"))
                delta = (datetime.now(dt.tzinfo) - dt).days
                if 0 <= delta < 7:
                    buckets[6 - delta] += 1
            except Exception:
                continue
        self.chart.set_values(buckets)
        self.chart_total.setText(str(sum(buckets)))

    def _manage(self) -> None:
        main = self.window()
        if hasattr(main, "_manage_supervisors"):
            main._manage_supervisors()
            self.refresh()


class MemoryPage(QWidget):
    def __init__(self, service: AppService, parent=None):
        super().__init__(parent)
        self.service = service
        self._loading = False
        self._build()

    def _build(self) -> None:
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        head = PageHeader(t("记忆", "Memory"), t("按项目 / 会话 / 任务作用域管理的本地记忆", "Local memory scoped by project / session / task"))
        archived = QPushButton(t("已删除会话记忆", "Archived session memories"))
        archived.clicked.connect(self._open_archives)
        head.actions.addWidget(archived)
        refresh = IconButton("refresh", 30, t("刷新", "Refresh"))
        refresh.clicked.connect(self.refresh)
        head.actions.addWidget(refresh)
        lay.addWidget(head)
        body = QHBoxLayout()
        body.setContentsMargins(22, 8, 18, 14)
        body.setSpacing(10)
        left = Card()
        left.setFixedWidth(280)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(10, 10, 10, 10)
        ll.setSpacing(6)
        ll.addWidget(SectionLabel(t("作用域", "Scopes")))
        self.scopes = QListWidget()
        self.scopes.setObjectName("ScopeList")
        self.scopes.setStyleSheet(
            f"QListWidget#ScopeList{{color:{colors()['text_2']};font-size:10px;}}"
            f"QListWidget#ScopeList::item{{padding:6px 7px;border-radius:5px;}}"
            f"QListWidget#ScopeList::item:selected{{background:{colors()['selection_bg']};color:{colors()['text']};}}"
        )
        self.scopes.currentItemChanged.connect(self._scope_changed)
        ll.addWidget(self.scopes, 1)
        body.addWidget(left)

        right = QVBoxLayout()
        right.setSpacing(6)
        self.record_title = QLabel(t("选择一个作用域", "Select a scope"))
        self.record_title.setStyleSheet("font-size:14px;font-weight:700;")
        right.addWidget(self.record_title)
        self.editor = QPlainTextEdit()
        self.editor.setPlaceholderText(t("MEMORY.md 内容", "MEMORY.md content"))
        right.addWidget(self.editor, 1)
        actions = QHBoxLayout()
        self.status = QLabel("")
        self.status.setStyleSheet(f"color:{colors()['text_3']};font-size:9.5px;")
        actions.addWidget(self.status)
        actions.addStretch(1)
        save = QPushButton(t("保存", "Save"))
        save.setObjectName("Primary")
        save.clicked.connect(self._save)
        actions.addWidget(save)
        delete = QPushButton(t("删除", "Delete"))
        delete.setObjectName("Danger")
        delete.clicked.connect(self._delete)
        actions.addWidget(delete)
        right.addLayout(actions)
        body.addLayout(right, 1)
        lay.addLayout(body, 1)

    def _open_archives(self):
        from agent_workbench.ui.session_memory_archive import ArchiveDialog

        ArchiveDialog(self.service, self).exec()

    def refresh(self) -> None:
        choices = self.service.memory_scope_choices()
        self.scopes.clear()
        for scope, label in choices:
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, scope)
            self.scopes.addItem(item)
        if self.scopes.count():
            self.scopes.setCurrentRow(0)

    def _scope_changed(self, current, previous) -> None:
        if current is None:
            return
        scope = current.data(Qt.ItemDataRole.UserRole)
        self.record_title.setText(current.text())
        self.status.setText(t("读取中…", "Loading…"))
        _spawn(self._load(scope))

    async def _load(self, scope: str) -> None:
        try:
            record = await self.service.read_memory(scope)
            self.editor.setPlainText(record.content if record else "")
            self.status.setText(t("已加载", "Loaded") if record else t("尚无记录", "No record yet"))
        except Exception as exc:  # noqa: BLE001
            self.status.setText(f"{type(exc).__name__}: {exc}")

    def _save(self) -> None:
        current = self.scopes.currentItem()
        if current is None:
            return
        scope = current.data(Qt.ItemDataRole.UserRole)
        _spawn(self._save_async(scope, self.editor.toPlainText()))

    async def _save_async(self, scope: str, text: str) -> None:
        try:
            await self.service.write_memory(scope, text)
            self.status.setText(t("已保存", "Saved"))
        except Exception as exc:  # noqa: BLE001
            self.status.setText(f"{type(exc).__name__}: {exc}")

    def _delete(self) -> None:
        current = self.scopes.currentItem()
        if current is None:
            return
        scope = current.data(Qt.ItemDataRole.UserRole)
        if QMessageBox.question(self, t("删除记忆", "Delete memory"), t("确认删除该作用域的 MEMORY.md？", "Delete MEMORY.md for this scope?")) != QMessageBox.StandardButton.Yes:
            return
        _spawn(self._delete_async(scope))

    async def _delete_async(self, scope: str) -> None:
        try:
            await self.service.delete_memory(scope)
            self.editor.clear()
            self.status.setText(t("已删除", "Deleted"))
        except Exception as exc:  # noqa: BLE001
            self.status.setText(f"{type(exc).__name__}: {exc}")


class SettingsPage(QWidget):
    def __init__(self, service: AppService, parent=None):
        super().__init__(parent)
        self.service = service
        self._build()

    def _build(self) -> None:
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        head = PageHeader(t("设置", "Settings"), t("外观、连接与本地 Runtime", "Appearance, connections and local runtime"))
        lay.addWidget(head)
        body = QHBoxLayout()
        body.setContentsMargins(22, 8, 18, 16)
        body.setSpacing(10)

        left = QVBoxLayout()
        left.setSpacing(8)
        appearance = Card()
        al = QVBoxLayout(appearance)
        al.setContentsMargins(14, 12, 14, 12)
        al.setSpacing(9)
        al.addWidget(SectionLabel(t("外观", "Appearance")))
        theme_row = QHBoxLayout()
        theme_row.addWidget(QLabel(t("主题", "Theme")))
        self.theme = QComboBox()
        self.theme.addItem(t("跟随系统", "Follow system"), "system")
        self.theme.addItem(t("深色", "Dark"), "dark")
        self.theme.addItem(t("浅色", "Light"), "light")
        self.theme.setCurrentIndex(max(0, self.theme.findData(ThemeManager.instance().mode)))
        self.theme.currentIndexChanged.connect(self._theme_changed)
        theme_row.addWidget(self.theme, 1)
        al.addLayout(theme_row)
        lang_row = QHBoxLayout()
        lang_row.addWidget(QLabel(t("语言", "Language")))
        self.lang = QComboBox()
        self.lang.addItem(t("跟随系统", "Follow system"), "system")
        self.lang.addItem("简体中文", "zh")
        self.lang.addItem("English", "en")
        current_lang = "system"
        try:
            from agent_workbench.ui.i18n import _i18n
            current_lang = _i18n.mode
        except Exception:
            pass
        self.lang.setCurrentIndex(max(0, self.lang.findData(current_lang)))
        self.lang.currentIndexChanged.connect(self._language_changed)
        lang_row.addWidget(self.lang, 1)
        al.addLayout(lang_row)
        note = QLabel(t("主题与语言会立即重建工作台，不重启 Runtime。", "Theme and language rebuild the workbench immediately; the runtime is untouched."))
        note.setWordWrap(True)
        note.setObjectName("Muted")
        al.addWidget(note)
        left.addWidget(appearance)

        connections = Card()
        cl = QVBoxLayout(connections)
        cl.setContentsMargins(14, 12, 14, 12)
        cl.setSpacing(7)
        cl.addWidget(SectionLabel(t("连接", "Connections")))
        for label, handler in (
            (t("模型管理", "Models"), self._models),
            (t("Web 账号", "Web accounts"), self._web),
            (t("Codex 账号", "Codex account"), self._codex),
        ):
            btn = QPushButton(label)
            btn.setStyleSheet("text-align:left;")
            btn.clicked.connect(handler)
            cl.addWidget(btn)
        left.addWidget(connections)
        left.addStretch(1)
        body.addLayout(left, 1)

        right = QVBoxLayout()
        right.setSpacing(8)
        runtime = Card()
        rl = QVBoxLayout(runtime)
        rl.setContentsMargins(14, 12, 14, 12)
        rl.setSpacing(6)
        rl.addWidget(SectionLabel(t("运行时", "Runtime")))
        self.runtime_info = QLabel("—")
        self.runtime_info.setWordWrap(True)
        self.runtime_info.setObjectName("Muted")
        rl.addWidget(self.runtime_info)
        right.addWidget(runtime)
        safety = Card()
        sl = QVBoxLayout(safety)
        sl.setContentsMargins(14, 12, 14, 12)
        sl.setSpacing(6)
        sl.addWidget(SectionLabel(t("边界", "Boundaries")))
        text = QLabel(
            t(
                "数据库、Adapter、A2A 协议与业务逻辑保持现有实现。界面只消费 AppService，不直接访问网络或模型。",
                "Database, adapters, A2A protocol and business logic stay on their existing implementation. The UI only consumes AppService and never talks to the network or a model directly.",
            )
        )
        text.setWordWrap(True)
        text.setObjectName("Muted")
        sl.addWidget(text)
        right.addWidget(safety)
        right.addStretch(1)
        body.addLayout(right, 1)
        lay.addLayout(body, 1)

    def refresh(self) -> None:
        from agent_workbench.config import data_dir, db_path

        self.runtime_info.setText(
            f"{t('数据目录', 'Data dir')}  {data_dir()}\n"
            f"{t('数据库', 'Database')}  {db_path()}\n"
            f"{t('会话', 'Sessions')}  {len(self.service.list_sessions())}  ·  "
            f"{t('模型', 'Models')}  {len(self.service.list_models())}"
        )

    def _theme_changed(self) -> None:
        ThemeManager.instance().set_mode(str(self.theme.currentData()))
        main = self.window()
        if hasattr(main, "_rebuild_for_theme"):
            QTimer.singleShot(0, main._rebuild_for_theme)

    def _language_changed(self) -> None:
        from agent_workbench.ui.i18n import set_language

        set_language(str(self.lang.currentData()))
        main = self.window()
        if hasattr(main, "_rebuild_for_theme"):
            QTimer.singleShot(0, main._rebuild_for_theme)

    def _models(self) -> None:
        from agent_workbench.ui.dialogs import ModelManagerDialog

        ModelManagerDialog(self.service, self).exec()

    def _web(self) -> None:
        from agent_workbench.ui.web_account_dialog import WebAccountDialog

        WebAccountDialog(self.service, self).exec()

    def _codex(self) -> None:
        from agent_workbench.ui.codex_account_dialog import CodexAccountDialog

        CodexAccountDialog(self).exec()
