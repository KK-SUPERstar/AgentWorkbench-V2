import asyncio
import json

from PySide6.QtWidgets import QComboBox, QDialog, QLabel, QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout

from agent_workbench.ui.i18n import t


class ArchiveDialog(QDialog):
    def __init__(self, service, parent=None):
        super().__init__(parent)
        self.service = service
        self.setWindowTitle(t("已删除会话记忆", "Archived session memories"))
        self.resize(600, 460)
        layout = QVBoxLayout(self)
        self.entries = QComboBox()
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.targets = QComboBox()
        for session in service.list_sessions():
            self.targets.addItem(session.name, service.memory.session_scope(session.id))
        for agent in service.list_agents():
            self.targets.addItem(f"Agent · {agent.name}", f"agent-{agent.id}")
        self.restore = QPushButton(t("导入到所选目标", "Import into selected target"))
        self.erase = QPushButton(t("永久删除归档", "Permanently delete archive"))
        for widget in (self.entries, self.preview, QLabel(t("导入目标", "Import target")), self.targets,
                       self.restore, self.erase):
            layout.addWidget(widget)
        self.restore.clicked.connect(lambda: asyncio.create_task(self._import()))
        self.erase.clicked.connect(self._erase)
        self.entries.currentIndexChanged.connect(self._show_entry)
        self._refresh()

    def _refresh(self):
        self.entries.clear()
        for entry in self.service.deletions.archives():
            self.entries.addItem(f"{entry['name']} · {entry['completed_at']} UTC", entry)
        self._show_entry()

    def _show_entry(self):
        entry = self.entries.currentData()
        self.erase.setEnabled(bool(entry))
        self.restore.setEnabled(bool(entry and self.targets.count()))
        if not entry:
            self.preview.setPlainText(t("暂无归档", "No archived memories"))
            return
        text = [f"Agent · {entry['agent']}", entry["workspace"]]
        for name, content in json.loads(entry["files_json"]).items():
            text.extend((name, content))
        self.preview.setPlainText("\n\n".join(text))

    async def _import(self):
        try:
            await self.service.deletions.import_archive(self.entries.currentData()["session_id"], self.targets.currentData())
        except Exception as exc:
            QMessageBox.warning(self, t("导入未完成", "Import incomplete"), str(exc))
        else:
            QMessageBox.information(self, self.windowTitle(), t("导入完成", "Import complete"))

    def _erase(self):
        if QMessageBox.question(self, self.windowTitle(), t("永久删除这份归档？", "Permanently delete this archive?"),
                                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes:
            self.service.deletions.purge_archive(self.entries.currentData()["session_id"])
            self._refresh()
