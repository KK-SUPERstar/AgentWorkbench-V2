from __future__ import annotations

import asyncio

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from agent_workbench.application.service import AppService


class MemoryDialog(QDialog):
    """Local memory console: project, task-shared and session scopes."""

    def __init__(self, service: AppService, parent=None):
        super().__init__(parent)
        self.service = service
        self.setWindowTitle("记忆管理")
        self.resize(1100, 680)
        self._records = []

        self.scope = QComboBox()
        for value, label in service.memory_scope_choices():
            self.scope.addItem(label, value)
        self.scope.currentIndexChanged.connect(self._scope_changed)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["范围", "文件", "字符", "版本"])
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.itemSelectionChanged.connect(self._record_selected)

        self.editor = QPlainTextEdit()
        self.editor.setPlaceholderText("MEMORY.md 内容；保存后会在下一次推理中注入。")

        save = QPushButton("保存")
        save.clicked.connect(self._save)
        delete = QPushButton("删除")
        delete.clicked.connect(self._delete)
        refresh = QPushButton("刷新")
        refresh.clicked.connect(self.refresh)
        row = QHBoxLayout()
        for button in (save, delete, refresh):
            row.addWidget(button)
        row.addStretch(1)

        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.addWidget(QLabel("记忆范围"))
        left_layout.addWidget(self.scope)
        left_layout.addWidget(self.table, 1)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.addWidget(QLabel("内容"))
        right_layout.addWidget(self.editor, 1)
        right_layout.addLayout(row)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(left)
        splitter.addWidget(right)
        splitter.setStretchFactor(1, 1)

        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        box.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        note = QLabel(
            "项目记忆跨会话共享；共享任务记忆按 Task 保存交接背景；会话记忆按会话隔离。"
            "当前为本地单用户工作台，权限由本机账户控制。"
        )
        note.setWordWrap(True)
        note.setStyleSheet("color:#666")
        layout.addWidget(note)
        layout.addWidget(splitter, 1)
        layout.addWidget(box)
        asyncio.ensure_future(self.refresh_async())

    async def refresh_async(self) -> None:
        try:
            self._records = await self.service.list_memory_records()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "读取失败", str(exc))
            return
        self.table.setRowCount(len(self._records))
        for row, record in enumerate(self._records):
            values = [record.scope, record.name, str(len(record.content)), record.version]
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                if col == 0:
                    item.setData(Qt.ItemDataRole.UserRole, row)
                self.table.setItem(row, col, item)
        if self._records:
            self.table.selectRow(0)
        else:
            self.editor.clear()

    def refresh(self) -> None:
        asyncio.ensure_future(self.refresh_async())

    def _scope_changed(self) -> None:
        asyncio.ensure_future(self._load_scope())

    async def _load_scope(self) -> None:
        scope = self.scope.currentData()
        if not scope:
            return
        try:
            record = await self.service.read_memory(scope)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "读取失败", str(exc))
            return
        self.editor.setPlainText(record.content if record else "")

    def _record_selected(self) -> None:
        row = self.table.currentRow()
        if row < 0 or row >= len(self._records):
            return
        record = self._records[row]
        index = self.scope.findData(record.scope)
        if index < 0:
            self.scope.addItem(record.scope, record.scope)
            index = self.scope.findData(record.scope)
        self.scope.blockSignals(True)
        self.scope.setCurrentIndex(index)
        self.scope.blockSignals(False)
        self.editor.setPlainText(record.content)

    def _save(self) -> None:
        scope = self.scope.currentData()
        if not scope:
            QMessageBox.information(self, "未选择范围", "请先选择记忆范围。")
            return
        asyncio.ensure_future(self._save_async(scope))

    async def _save_async(self, scope: str) -> None:
        try:
            await self.service.write_memory(scope, self.editor.toPlainText())
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "保存失败", str(exc))
            return
        await self.refresh_async()

    def _delete(self) -> None:
        scope = self.scope.currentData()
        if not scope:
            return
        if QMessageBox.question(
            self, "删除记忆", f"删除范围 {scope} 的 MEMORY.md？"
        ) != QMessageBox.StandardButton.Yes:
            return
        asyncio.ensure_future(self._delete_async(scope))

    async def _delete_async(self, scope: str) -> None:
        try:
            await self.service.delete_memory(scope)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "删除失败", str(exc))
            return
        self.editor.clear()
        await self.refresh_async()
