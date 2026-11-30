from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from agent_workbench.application.service import AppService
from agent_workbench.ui.components import Field, SectionLabel
from agent_workbench.ui.design import colors
from agent_workbench.ui.i18n import t


class SubscriptionDialog(QDialog):
    """Observe or wake from directed upstream sessions without polling a model."""

    def __init__(self, service: AppService, session_id: str, parent=None):
        super().__init__(parent)
        self.service = service
        self.session_id = session_id
        self.setWindowTitle(t("会话订阅", "Session subscription"))
        self.resize(720, 620)
        self._build()
        self._refresh()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 14)
        root.setSpacing(9)
        title = QLabel(t("会话订阅", "Session subscription"))
        title.setStyleSheet("font-size:18px;font-weight:700;")
        root.addWidget(title)
        hint = QLabel(t(
            "监听是常驻能力，不等于执行。Observe 只写收件箱；Wake 必须显式选择并受冷却、速率、背压、链深限制。",
            "Listening is persistent and does not run the model. Observe only writes inbox rows; Wake is explicit and rate/backpressure/chain limited.",
        ))
        hint.setWordWrap(True)
        hint.setStyleSheet(f"color:{colors()['text_3']};font-size:9.5px;")
        root.addWidget(hint)

        self.collab = QComboBox()
        self.collab.currentIndexChanged.connect(self._refresh_sources)
        root.addWidget(Field(t("协作", "Collaboration"), self.collab))
        self.sources = QListWidget()
        self.sources.setSelectionMode(QListWidget.SelectionMode.MultiSelection)
        self.sources.setMaximumHeight(110)
        root.addWidget(Field(t("来源会话（必须有指向本会话的边）", "Source sessions (incoming edge required)"), self.sources))
        self.mode = QComboBox()
        self.mode.addItem(t("Observe · 只记录不唤醒", "Observe · record only"), "observe")
        self.mode.addItem(t("Wake · 显式唤醒本会话", "Wake · explicitly wake this session"), "wake")
        root.addWidget(Field(t("监听模式", "Mode"), self.mode))
        self.wake_grant = QCheckBox(t(
            "我确认授权：该订阅可在满足规则时自动唤醒本会话",
            "I authorize this subscription to wake this session under its rules",
        ))
        self.wake_grant.setVisible(False)
        self.mode.currentIndexChanged.connect(
            lambda: self.wake_grant.setVisible(self.mode.currentData() == "wake")
        )
        root.addWidget(self.wake_grant)
        self.kinds = QComboBox()
        self.kinds.addItem(t("关键状态（状态/轮次/投递/工具）", "Control events (status/turn/delivery/tool)"), "control")
        self.kinds.addItem(t("仅完成与投递", "Finished and delivery only"), "finish")
        self.kinds.addItem(t("全部白名单事件", "All allow-listed events"), "all")
        root.addWidget(Field(t("事件过滤", "Event filter"), self.kinds))
        self.backfill = QComboBox()
        self.backfill.addItem(t("从现在开始", "From now"), "now")
        self.backfill.addItem(t("补读全部历史", "Backfill all history"), "history")
        root.addWidget(Field(t("起始位置", "Start position"), self.backfill))

        grid = QHBoxLayout()
        self.cooldown = QSpinBox()
        self.cooldown.setRange(0, 3600)
        self.cooldown.setValue(10)
        self.cooldown.setSuffix(" s")
        self.batch = QSpinBox()
        self.batch.setRange(0, 60000)
        self.batch.setValue(1000)
        self.batch.setSuffix(" ms")
        self.chain = QSpinBox()
        self.chain.setRange(0, 100)
        self.chain.setValue(8)
        self.pending = QSpinBox()
        self.pending.setRange(1, 100000)
        self.pending.setValue(500)
        for label, widget in (
            (t("冷却", "Cooldown"), self.cooldown),
            (t("批处理窗口", "Batch window"), self.batch),
            (t("最大链深", "Max chain"), self.chain),
            (t("收件箱背压", "Inbox backpressure"), self.pending),
        ):
            grid.addWidget(Field(label, widget))
        root.addLayout(grid)

        row = QHBoxLayout()
        row.addStretch(1)
        create = QPushButton(t("创建订阅", "Create subscription"))
        create.setObjectName("Primary")
        create.clicked.connect(self._create)
        row.addWidget(create)
        root.addLayout(row)

        root.addWidget(SectionLabel(t("已有订阅", "Existing subscriptions")))
        self.existing = QListWidget()
        root.addWidget(self.existing, 1)
        toggle = QPushButton(t("暂停 / 恢复选中", "Pause / resume selected"))
        toggle.clicked.connect(self._toggle)
        delete = QPushButton(t("删除选中", "Delete selected"))
        delete.clicked.connect(self._delete)
        actions = QHBoxLayout()
        actions.addWidget(toggle)
        actions.addWidget(delete)
        actions.addStretch(1)
        root.addLayout(actions)
        self.error = QLabel("")
        self.error.setStyleSheet(f"color:{colors()['red']};font-size:10px;")
        self.error.setWordWrap(True)
        root.addWidget(self.error)

    def _refresh(self) -> None:
        self.collab.blockSignals(True)
        self.collab.clear()
        for collab in self.service.active_collaborations(self.session_id):
            self.collab.addItem(f"{collab.initial_task or collab.id} · {collab.id}", collab.id)
        self.collab.blockSignals(False)
        self._refresh_sources()
        selected = self.existing.currentItem()
        selected_id = None
        if selected is not None:
            selected_sub = selected.data(Qt.ItemDataRole.UserRole)
            selected_id = getattr(selected_sub, "id", None)
        self.existing.clear()
        for sub in self.service.list_subscriptions(self.session_id):
            item = QListWidgetItem(
                ("● " if sub.status == "watching" else "○ ")
                + f"{sub.collaboration_id} · {sub.trigger_mode} · {sub.status}"
                + (f"（{sub.status_reason}）" if sub.status_reason else "")
                + f" · cursor {sub.cursor_seq}"
            )
            item.setData(Qt.ItemDataRole.UserRole, sub)
            self.existing.addItem(item)
            if sub.id == selected_id:
                self.existing.setCurrentItem(item)
        if selected_id is None and self.existing.count():
            self.existing.setCurrentRow(0)

    def _refresh_sources(self) -> None:
        self.sources.clear()
        collab_id = self.collab.currentData()
        if not collab_id:
            return
        edges = self.service.repo.collab_edges.list(str(collab_id))
        for edge in edges:
            if edge.target_session_id != self.session_id:
                continue
            source = self.service.get_session(edge.source_session_id)
            item = QListWidgetItem(source.name if source else edge.source_session_id)
            item.setData(Qt.ItemDataRole.UserRole, edge.source_session_id)
            self.sources.addItem(item)

    def _create(self) -> None:
        collab_id = self.collab.currentData()
        if not collab_id:
            self.error.setText(t("没有可用的进行中协作。", "No active collaboration available."))
            return
        sources = [item.data(Qt.ItemDataRole.UserRole) for item in self.sources.selectedItems()]
        if not sources:
            self.error.setText(t("至少选择一个来源会话。", "Select at least one source session."))
            return
        kind_mode = self.kinds.currentData()
        kinds = []
        if kind_mode == "control":
            kinds = ["session_status", "turn_started", "turn_finished", "delivery", "tool_call", "tool_result"]
        elif kind_mode == "finish":
            kinds = ["turn_finished", "delivery", "collaboration"]
        if self.mode.currentData() == "wake" and not self.wake_grant.isChecked():
            self.error.setText(t("Wake 需要勾选显式授权。", "Wake requires explicit authorization."))
            return
        try:
            self.service.create_subscription(
                subscriber_session_id=self.session_id,
                collaboration_id=str(collab_id),
                source_session_ids=sources,
                event_kinds=kinds,
                trigger_mode=str(self.mode.currentData()),
                wake_authorized=self.wake_grant.isChecked(),
                cursor_seq=0 if self.backfill.currentData() == "history" else None,
                batch_window_ms=self.batch.value(),
                cooldown_s=self.cooldown.value(),
                max_chain_depth=self.chain.value(),
                max_inbox_pending=self.pending.value(),
            )
            self.error.setText("")
            self._refresh()
        except Exception as exc:  # noqa: BLE001
            self.error.setText(f"{type(exc).__name__}: {exc}")

    def _toggle(self) -> None:
        item = self.existing.currentItem()
        if item is None:
            return
        sub = item.data(Qt.ItemDataRole.UserRole)
        self.service.set_subscription_enabled(sub.id, not sub.enabled)
        self._refresh()

    def _delete(self) -> None:
        item = self.existing.currentItem()
        if item is None:
            return
        sub = item.data(Qt.ItemDataRole.UserRole)
        if QMessageBox.question(
            self, t("删除订阅", "Delete subscription"),
            t("删除后不会删除历史收件箱或 Turn。继续？", "Inbox history and turns are kept. Continue?"),
        ) != QMessageBox.StandardButton.Yes:
            return
        self.service.delete_subscription(sub.id)
        self._refresh()
