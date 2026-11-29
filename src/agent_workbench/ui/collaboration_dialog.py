from __future__ import annotations

import asyncio

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from agent_workbench.application.service import AppService


class CollaborationDialog(QDialog):
    """Creates a collaboration with an explicit directed edge list.

    For two sessions the dialog seeds A→B (one-way) or A↔B (two-way). For more
    sessions the user adds edges manually; the runtime refuses ambiguous
    multi-session two-way collaborations without edges.
    """

    def __init__(self, service: AppService, parent=None):
        super().__init__(parent)
        self.service = service
        self.setWindowTitle("新建协作")
        self.resize(680, 620)
        self._busy = False

        self.members = QListWidget()
        for session in service.list_sessions():
            item = QListWidgetItem(f"{session.name}  ·  {session.status}")
            item.setData(256, session.id)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked)
            self.members.addItem(item)

        self.initiator = QComboBox()
        self.partner = QComboBox()
        for session in service.list_sessions():
            self.initiator.addItem(session.name, session.id)
            self.partner.addItem(session.name, session.id)

        self.mode = QComboBox()
        self.mode.addItem("自动接力 relay", "relay")
        self.mode.addItem("主动通信 active", "active")
        self.direction = QComboBox()
        self.direction.addItem("双向", "two_way")
        self.direction.addItem("单向", "one_way")
        self.max_deliveries = QSpinBox()
        self.max_deliveries.setRange(1, 200)
        self.max_deliveries.setValue(20)
        self.task = QPlainTextEdit()
        self.task.setPlaceholderText("发给发起会话的初始任务")
        self.task.setFixedHeight(90)

        self.edges = QTableWidget(0, 2)
        self.edges.setHorizontalHeaderLabels(["从", "到"])
        self.edges.horizontalHeader().setStretchLastSection(True)
        add_edge = QPushButton("添加边")
        remove_edge = QPushButton("删除边")
        reset_edges = QPushButton("按发起/配对重置")
        add_edge.clicked.connect(self._add_edge)
        remove_edge.clicked.connect(self._remove_edge)
        reset_edges.clicked.connect(self._seed_edges)

        self.members.itemChanged.connect(lambda _: self._refresh_member_combos())
        self.direction.currentIndexChanged.connect(lambda _: self._seed_edges())
        self.initiator.currentIndexChanged.connect(lambda _: self._seed_edges())
        self.partner.currentIndexChanged.connect(lambda _: self._seed_edges())
        self._refresh_member_combos()
        self._seed_edges()

        form = QFormLayout()
        form.addRow("成员（勾选）", self.members)
        form.addRow("发起会话", self.initiator)
        form.addRow("配对会话", self.partner)
        form.addRow("模式", self.mode)
        form.addRow("方向", self.direction)
        form.addRow("最大投递", self.max_deliveries)
        form.addRow("初始任务", self.task)

        edge_row = QHBoxLayout()
        edge_row.addWidget(add_edge)
        edge_row.addWidget(remove_edge)
        edge_row.addWidget(reset_edges)
        edge_row.addStretch(1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(QLabel("通信边（有向图，决定完成后把结果投递给谁）"))
        layout.addWidget(self.edges)
        layout.addLayout(edge_row)
        layout.addWidget(buttons)

    def _checked_ids(self) -> list[str]:
        ids = []
        for row in range(self.members.count()):
            item = self.members.item(row)
            if item.checkState() == Qt.CheckState.Checked:
                ids.append(item.data(256))
        return ids

    def _refresh_member_combos(self) -> None:
        ids = self._checked_ids()
        previous_initiator = self.initiator.currentData()
        previous_partner = self.partner.currentData()
        sessions = [s for s in self.service.list_sessions() if s.id in ids]
        for combo, previous in ((self.initiator, previous_initiator), (self.partner, previous_partner)):
            combo.blockSignals(True)
            combo.clear()
            for session in sessions:
                combo.addItem(session.name, session.id)
            index = combo.findData(previous)
            combo.setCurrentIndex(index if index >= 0 else 0)
            combo.blockSignals(False)
        if self.initiator.count() and self.partner.count():
            if self.partner.currentData() == self.initiator.currentData() and self.partner.count() > 1:
                self.partner.blockSignals(True)
                self.partner.setCurrentIndex((self.partner.currentIndex() + 1) % self.partner.count())
                self.partner.blockSignals(False)

    def _seed_edges(self) -> None:
        ids = self._checked_ids()
        if len(ids) < 2:
            return
        source = self.initiator.currentData() or ids[0]
        target = self.partner.currentData() or ids[1]
        if source == target:
            target = next((sid for sid in ids if sid != source), target)
        if source == target:
            return
        self.edges.setRowCount(0)
        self._append_edge(source, target)
        if self.direction.currentData() == "two_way":
            self._append_edge(target, source)

    def _edge_combo(self, selected: str | None = None) -> QComboBox:
        combo = QComboBox()
        for session in self.service.list_sessions():
            if session.id in self._checked_ids():
                combo.addItem(session.name, session.id)
        index = combo.findData(selected)
        if index >= 0:
            combo.setCurrentIndex(index)
        return combo

    def _append_edge(self, source: str, target: str) -> None:
        row = self.edges.rowCount()
        self.edges.insertRow(row)
        self.edges.setCellWidget(row, 0, self._edge_combo(source))
        self.edges.setCellWidget(row, 1, self._edge_combo(target))

    def _add_edge(self) -> None:
        ids = self._checked_ids()
        if len(ids) < 2:
            QMessageBox.information(self, "成员不足", "至少勾选两个会话。")
            return
        source = self.initiator.currentData() or ids[0]
        target = self.partner.currentData() or ids[1]
        if source == target:
            target = next((sid for sid in ids if sid != source), target)
        if source != target:
            self._append_edge(source, target)

    def _remove_edge(self) -> None:
        row = self.edges.currentRow()
        if row >= 0:
            self.edges.removeRow(row)

    def _save(self) -> None:
        if self._busy:
            return
        ids = self._checked_ids()
        if len(ids) < 2:
            QMessageBox.warning(self, "成员不足", "至少选择两个会话。")
            return
        initiator = self.initiator.currentData()
        partner = self.partner.currentData()
        if not initiator or not partner or initiator == partner:
            QMessageBox.warning(self, "发起/配对无效", "发起会话与配对会话必须是两个不同的成员。")
            return
        if not self.task.toPlainText().strip():
            QMessageBox.warning(self, "缺少任务", "请填写初始任务。")
            return
        if self.edges.rowCount() == 0:
            self._seed_edges()
        edges: list[tuple[str, str]] = []
        for row in range(self.edges.rowCount()):
            source_widget = self.edges.cellWidget(row, 0)
            target_widget = self.edges.cellWidget(row, 1)
            if isinstance(source_widget, QComboBox) and isinstance(target_widget, QComboBox):
                source = source_widget.currentData()
                target = target_widget.currentData()
                if source and target:
                    edges.append((source, target))
        if len(ids) > 2 and not edges:
            QMessageBox.warning(self, "缺少通信边", "多会话协作必须至少添加一条有向边。")
            return
        self._busy = True
        self.setEnabled(False)
        asyncio.create_task(self._start(ids, initiator, partner, edges))

    async def _start(self, ids, initiator, partner, edges) -> None:
        try:
            await self.service.start_collaboration(
                initiator_session_id=initiator,
                partner_session_id=partner,
                member_session_ids=ids,
                edges=edges or None,
                mode=self.mode.currentData(),
                direction=self.direction.currentData(),
                initial_task=self.task.toPlainText().strip(),
                max_deliveries=self.max_deliveries.value(),
            )
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "启动失败", str(exc))
            self.setEnabled(True)
            self._busy = False
            return
        self.accept()
