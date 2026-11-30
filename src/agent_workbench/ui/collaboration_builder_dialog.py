from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from agent_workbench.application.service import AppService
from agent_workbench.ui.components import Field, SectionLabel
from agent_workbench.ui.design import colors
from agent_workbench.ui.i18n import t


class CollaborationBuilderDialog(QDialog):
    """Build an arbitrary directed graph; topology patterns are data, not engines."""

    def __init__(
        self, service: AppService, *, source_id: str | None = None,
        target_id: str | None = None, parent=None,
    ):
        super().__init__(parent)
        self.service = service
        self.source_id = source_id
        self.target_id = target_id
        self.setWindowTitle(t("创建协作图", "Create collaboration graph"))
        self.resize(620, 660)
        self._build()
        self._preselect()

    def _build(self) -> None:
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 14)
        lay.setSpacing(9)
        title = QLabel(t("创建协作图", "Create collaboration graph"))
        title.setStyleSheet("font-size:17px;font-weight:700;")
        lay.addWidget(title)
        note = QLabel(t(
            "成员与有向边共同定义拓扑：单向、双向、广播、汇聚、循环、网状都只是不同的边集合。",
            "Members and directed edges define the topology; one-way, two-way, broadcast, converge, cycle and mesh are just edge sets.",
        ))
        note.setWordWrap(True)
        note.setStyleSheet(f"color:{colors()['text_3']};font-size:9.5px;")
        lay.addWidget(note)

        lay.addWidget(SectionLabel(t("成员会话", "Member sessions")))
        self.members = QListWidget()
        self.members.setMaximumHeight(150)
        for session in self.service.list_sessions():
            item = QListWidgetItem(session.name)
            item.setData(Qt.ItemDataRole.UserRole, session.id)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(
                Qt.CheckState.Checked
                if session.id in (self.source_id, self.target_id)
                else Qt.CheckState.Unchecked
            )
            self.members.addItem(item)
        lay.addWidget(self.members)

        lay.addWidget(SectionLabel(t("有向边", "Directed edges")))
        row = QHBoxLayout()
        self.edge_source = QComboBox()
        self.edge_target = QComboBox()
        for combo in (self.edge_source, self.edge_target):
            combo.setMinimumWidth(170)
            row.addWidget(combo, 1)
        add = QPushButton(t("添加边", "Add edge"))
        add.clicked.connect(self._add_edge)
        row.addWidget(add)
        remove = QPushButton(t("删除边", "Remove"))
        remove.clicked.connect(self._remove_edge)
        row.addWidget(remove)
        lay.addLayout(row)
        self.edges = QListWidget()
        self.edges.setMaximumHeight(120)
        lay.addWidget(self.edges)
        self.members.itemChanged.connect(lambda _item: self._refresh_edge_choices())
        self._refresh_edge_choices()

        row2 = QHBoxLayout()
        self.mode = QComboBox()
        self.mode.addItem(t("中继（Relay）", "Relay"), "relay")
        self.mode.addItem(t("主动协作（Active）", "Active"), "active")
        row2.addWidget(Field(t("模式", "Mode"), self.mode), 1)
        self.direction = QComboBox()
        self.direction.addItem(t("单向", "One way"), "one_way")
        self.direction.addItem(t("双向", "Two way"), "two_way")
        row2.addWidget(Field(t("方向", "Direction"), self.direction), 1)
        lay.addLayout(row2)

        self.task = QPlainTextEdit()
        self.task.setFixedHeight(72)
        self.task.setPlaceholderText(t("初始任务 / 触发说明", "Initial task / trigger"))
        lay.addWidget(Field(t("初始任务", "Initial task"), self.task))
        self.error = QLabel("")
        self.error.setWordWrap(True)
        self.error.setStyleSheet(f"color:{colors()['red']};font-size:10px;")
        lay.addWidget(self.error)

        footer = QHBoxLayout()
        footer.addStretch(1)
        cancel = QPushButton(t("取消", "Cancel"))
        cancel.clicked.connect(self.reject)
        footer.addWidget(cancel)
        ok = QPushButton(t("创建协作", "Create collaboration"))
        ok.setObjectName("Primary")
        ok.clicked.connect(self._accept)
        footer.addWidget(ok)
        lay.addLayout(footer)

    def _preselect(self) -> None:
        if self.source_id and self.target_id:
            self._add_edge_pair(self.source_id, self.target_id)
            self._add_edge_pair(self.target_id, self.source_id)

    def _refresh_edge_choices(self) -> None:
        selected = [
            item.data(Qt.ItemDataRole.UserRole)
            for item in self.members.findItems("", Qt.MatchFlag.MatchContains)
            if item.checkState() == Qt.CheckState.Checked
        ]
        for combo in (self.edge_source, self.edge_target):
            current = combo.currentData()
            combo.clear()
            for session_id in selected:
                session = self.service.get_session(session_id)
                combo.addItem(session.name if session else session_id, session_id)
            idx = combo.findData(current)
            if idx >= 0:
                combo.setCurrentIndex(idx)

    def _add_edge(self) -> None:
        self._add_edge_pair(self.edge_source.currentData(), self.edge_target.currentData())

    def _add_edge_pair(self, source: str | None, target: str | None) -> None:
        if not source or not target or source == target:
            return
        label = f"{source} → {target}"
        for i in range(self.edges.count()):
            if self.edges.item(i).text() == label:
                return
        item = QListWidgetItem(label)
        item.setData(Qt.ItemDataRole.UserRole, (str(source), str(target)))
        self.edges.addItem(item)

    def _remove_edge(self) -> None:
        row = self.edges.currentRow()
        if row >= 0:
            self.edges.takeItem(row)

    def _accept(self) -> None:
        member_ids = [
            item.data(Qt.ItemDataRole.UserRole)
            for item in self.members.findItems("", Qt.MatchFlag.MatchContains)
            if item.checkState() == Qt.CheckState.Checked
        ]
        edges = [self.edges.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.edges.count())]
        if len(member_ids) < 2:
            self.error.setText(t("至少选择两个成员会话。", "Select at least two member sessions."))
            return
        if not edges:
            self.error.setText(t("至少添加一条有向边。", "Add at least one directed edge."))
            return
        if not self.task.toPlainText().strip():
            self.error.setText(t("请填写初始任务。", "Enter an initial task."))
            return
        self.accept()

    def values(self):
        member_ids = [
            item.data(Qt.ItemDataRole.UserRole)
            for item in self.members.findItems("", Qt.MatchFlag.MatchContains)
            if item.checkState() == Qt.CheckState.Checked
        ]
        edges = [self.edges.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.edges.count())]
        return (
            member_ids,
            edges,
            str(self.mode.currentData()),
            str(self.direction.currentData()),
            self.task.toPlainText().strip(),
        )
