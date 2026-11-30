from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from agent_workbench.application.service import AppService


class SupervisorEditDialog(QDialog):
    def __init__(
        self, service: AppService, config: dict | None = None,
        preselected_session_id: str | None = None, parent=None,
    ):
        super().__init__(parent)
        self.service = service
        self.config = config
        self.setWindowTitle("编辑监督 Agent" if config else "新建监督 Agent")
        self.setMinimumWidth(600)

        self.name = QLineEdit(config.get("name", "") if config else "")
        self.name.setPlaceholderText("例如：交付质量监督")
        self.model = QComboBox()
        # The supervisor is an LLM judge: route placeholders (codex/web) are
        # bookkeeping rows with no usable endpoint.
        for model in service.list_api_models():
            self.model.addItem(f"{model.display_name} · {model.model_id}", model.id)
        current_model = config.get("model_config_id") if config else None
        if current_model:
            index = self.model.findData(current_model)
            if index >= 0:
                self.model.setCurrentIndex(index)

        self.targets = QListWidget()
        chosen = set(config.get("target_session_ids", []) if config else [])
        if preselected_session_id:
            chosen.add(preselected_session_id)
        for session in service.list_sessions():
            if service.is_supervisor_session(session.id):
                continue
            item = QListWidgetItem(f"{session.name} · {session.status}")
            item.setData(Qt.ItemDataRole.UserRole, session.id)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(
                Qt.CheckState.Checked if session.id in chosen else Qt.CheckState.Unchecked
            )
            self.targets.addItem(item)

        self.mode = QComboBox()
        self.mode.addItem("提醒模式（默认，只记录和提醒）", "remind")
        self.mode.addItem("授权自动干预（异常时暂停任务）", "auto")
        if config and config.get("mode") == "auto":
            self.mode.setCurrentIndex(1)
        self.auto_pause = QCheckBox("发生高风险告警时自动暂停目标任务")
        self.auto_pause.setChecked(bool(config.get("auto_pause", False)) if config else False)
        self.auto_pause.setEnabled(True)

        form = QFormLayout()
        form.addRow("名称", self.name)
        form.addRow("使用模型", self.model)
        form.addRow("被监督 Agent", self.targets)
        form.addRow("模式", self.mode)
        form.addRow("自动暂停", self.auto_pause)

        note = QLabel(
            "监督 Agent 复用现有 Runtime 和模型绑定；规则检测在本地完成，"
            "不会持续调用模型。只有你在监督会话中提问时才调用模型分析。"
        )
        note.setWordWrap(True)
        note.setStyleSheet("color:#666")

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(note)
        layout.addWidget(buttons)

        self.mode.currentIndexChanged.connect(self._sync_auto)
        self._sync_auto()

    def _sync_auto(self) -> None:
        self.auto_pause.setEnabled(self.mode.currentData() == "auto")

    def _save(self) -> None:
        if not self.name.text().strip():
            QMessageBox.warning(self, "缺少名称", "请填写监督名称。")
            return
        if self.model.currentData() is None:
            QMessageBox.warning(self, "缺少模型", "请先配置一个可用模型。")
            return
        targets = [
            self.targets.item(i).data(Qt.ItemDataRole.UserRole)
            for i in range(self.targets.count())
            if self.targets.item(i).checkState() == Qt.CheckState.Checked
        ]
        if not targets:
            QMessageBox.warning(self, "未选择 Agent", "至少选择一个被监督的 Agent。")
            return
        try:
            if self.config:
                self.service.update_supervisor(
                    self.config["id"],
                    name=self.name.text().strip(),
                    model_config_id=self.model.currentData(),
                    target_session_ids=targets,
                    mode=self.mode.currentData(),
                    auto_pause=self.auto_pause.isChecked(),
                )
            else:
                self.service.create_supervisor(
                    name=self.name.text().strip(),
                    model_config_id=self.model.currentData(),
                    target_session_ids=targets,
                    mode=self.mode.currentData(),
                    auto_pause=self.auto_pause.isChecked(),
                )
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "保存失败", str(exc))
            return
        self.accept()


class SupervisorDialog(QDialog):
    open_session = Signal(str)
    open_target = Signal(str)

    def __init__(self, service: AppService, parent=None, preselected_session_id: str | None = None):
        super().__init__(parent)
        self.service = service
        self.preselected_session_id = preselected_session_id
        self.setWindowTitle("Supervisor Agent · 执行监督")
        self.resize(900, 580)

        self.tabs = QTabWidget()
        self.config_table = QTableWidget(0, 5)
        self.config_table.setHorizontalHeaderLabels(["名称", "模型", "被监督 Agent", "模式", "状态"])
        self.config_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.config_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.config_table.horizontalHeader().setStretchLastSection(True)
        self.alert_table = QTableWidget(0, 5)
        self.alert_table.setHorizontalHeaderLabels(["时间", "级别", "目标", "告警", "处置"])
        self.alert_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.alert_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.alert_table.horizontalHeader().setStretchLastSection(True)
        self.tabs.addTab(self.config_table, "监督配置")
        self.tabs.addTab(self.alert_table, "告警记录")

        add = QPushButton("新建监督")
        edit = QPushButton("编辑")
        delete = QPushButton("删除")
        open_chat = QPushButton("打开监督会话")
        refresh = QPushButton("刷新")
        close = QPushButton("关闭")
        add.clicked.connect(self._add)
        edit.clicked.connect(self._edit)
        delete.clicked.connect(self._delete)
        open_chat.clicked.connect(self._open_chat)
        refresh.clicked.connect(self.refresh)
        close.clicked.connect(self.accept)

        row = QHBoxLayout()
        for button in (add, edit, delete, open_chat, refresh):
            row.addWidget(button)
        row.addStretch(1)
        row.addWidget(close)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(
            "监督 Agent 是普通 Agent 的能力配置，复用现有 Runtime、模型绑定和会话。"
            "默认只提醒；选择授权自动干预后才可能暂停任务。"
        ))
        layout.addWidget(self.tabs, 1)
        layout.addLayout(row)
        self.refresh()

    def refresh(self) -> None:
        self.configs = self.service.list_supervisors()
        self.config_table.setRowCount(len(self.configs))
        for row, config in enumerate(self.configs):
            model = self.service.get_model(config.get("model_config_id", ""))
            target_names = []
            for sid in config.get("target_session_ids", []):
                session = self.service.get_session(sid)
                target_names.append(session.name if session else sid)
            values = [
                config.get("name", ""),
                model.display_name if model else "模型缺失",
                "、".join(target_names),
                "自动干预" if config.get("mode") == "auto" else "提醒",
                "启用" if config.get("enabled", True) else "停用",
            ]
            for col, value in enumerate(values):
                self.config_table.setItem(row, col, QTableWidgetItem(str(value)))
        alerts = self.service.supervisor_alerts(limit=200)
        self.alert_table.setRowCount(len(alerts))
        for row, alert in enumerate(alerts):
            target = self.service.get_session(alert.get("target_session_id", ""))
            values = [
                alert.get("created_at", ""),
                alert.get("severity", ""),
                target.name if target else alert.get("target_session_id", ""),
                alert.get("message", ""),
                alert.get("status", ""),
            ]
            for col, value in enumerate(values):
                self.alert_table.setItem(row, col, QTableWidgetItem(str(value)))

    def _selected(self) -> dict | None:
        row = self.config_table.currentRow()
        if row < 0 or row >= len(self.configs):
            QMessageBox.information(self, "未选择", "请先选择一条监督配置。")
            return None
        return self.configs[row]

    def _add(self) -> None:
        dialog = SupervisorEditDialog(
            self.service, preselected_session_id=self.preselected_session_id, parent=self,
        )
        if dialog.exec():
            self.preselected_session_id = None
            self.refresh()

    def _edit(self) -> None:
        config = self._selected()
        if config is None:
            return
        if SupervisorEditDialog(self.service, config=config, parent=self).exec():
            self.refresh()

    def _delete(self) -> None:
        config = self._selected()
        if config is None:
            return
        if QMessageBox.question(
            self, "删除监督", f"删除监督配置「{config.get('name')}」？监督会话会保留。"
        ) == QMessageBox.StandardButton.Yes:
            self.service.delete_supervisor(config["id"])
            self.refresh()

    def _open_chat(self) -> None:
        config = self._selected()
        if config is None:
            return
        session = self.service.get_session(config.get("session_id", ""))
        if session is None:
            QMessageBox.warning(self, "会话缺失", "监督会话已不存在，请重新创建监督配置。")
            return
        self.open_session.emit(session.id)
