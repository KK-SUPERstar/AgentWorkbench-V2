from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from agent_workbench.application.service import AppService, DEFAULT_PERMISSIONS
from agent_workbench.domain.entities import AgentProfile
from agent_workbench.ui.components import Field, SectionLabel, ToggleRow
from agent_workbench.ui.design import colors
from agent_workbench.ui.i18n import t


class AgentConfigDialog(QDialog):
    """Reusable Agent profiles. A profile is configuration, not a session."""

    def __init__(self, service: AppService, parent=None):
        super().__init__(parent)
        self.service = service
        self.current: AgentProfile | None = None
        self.setWindowTitle(t("Agent 配置库", "Agent profiles"))
        self.resize(900, 640)
        self._build()
        self.refresh()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(10)
        head = QHBoxLayout()
        title = QLabel(t("Agent 配置库", "Agent profiles"))
        title.setStyleSheet("font-size:18px;font-weight:700;")
        head.addWidget(title)
        head.addStretch(1)
        new = QPushButton(t("新建配置", "New profile"))
        new.clicked.connect(self._new)
        save = QPushButton(t("保存", "Save"))
        save.setObjectName("Primary")
        save.clicked.connect(self._save)
        archive = QPushButton(t("归档 / 恢复", "Archive / restore"))
        archive.clicked.connect(self._toggle_archive)
        delete = QPushButton(t("删除", "Delete"))
        delete.clicked.connect(self._delete)
        for button in (new, save, archive, delete):
            head.addWidget(button)
        root.addLayout(head)

        body = QHBoxLayout()
        body.setSpacing(14)
        root.addLayout(body, 1)
        self.list = QListWidget()
        self.list.setMinimumWidth(230)
        self.list.currentItemChanged.connect(self._select)
        body.addWidget(self.list)

        form = QWidget()
        fl = QVBoxLayout(form)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.setSpacing(8)
        self.name = QLineEdit()
        fl.addWidget(Field(t("配置名称", "Profile name"), self.name))
        self.role = QLineEdit("worker")
        fl.addWidget(Field(t("角色", "Role"), self.role))
        self.description = QLineEdit()
        fl.addWidget(Field(t("说明", "Description"), self.description))
        self.model = QComboBox()
        fl.addWidget(Field(t("模型", "Model"), self.model))
        self.adapter = QComboBox()
        for value, label in (
            ("pydantic_ai", t("API Agent", "API Agent")),
            ("web_playwright", t("Web Agent", "Web Agent")),
            ("codex", t("Native Agent（Codex）", "Native Agent (Codex)")),
        ):
            self.adapter.addItem(label, value)
        fl.addWidget(Field(t("执行路线", "Route"), self.adapter))
        self.workspace = QLineEdit()
        browse = QPushButton(t("浏览…", "Browse…"))
        browse.clicked.connect(self._browse)
        row = QWidget()
        rl = QHBoxLayout(row)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.addWidget(self.workspace, 1)
        rl.addWidget(browse)
        fl.addWidget(Field(t("默认工作目录", "Default workspace"), row))
        self.scope = QComboBox()
        for value, label in (
            ("session", t("会话隔离", "Session only")),
            ("agent", t("同一配置共享", "Share across this profile")),
            ("workspace", t("工作目录共享", "Share across workspace")),
            ("collaboration", t("协作内共享", "Share inside collaboration")),
        ):
            self.scope.addItem(label, value)
        fl.addWidget(Field(t("记忆作用域", "Memory scope"), self.scope))
        fl.addWidget(SectionLabel(t("权限基线（会话只能收紧）", "Permission floor (sessions may tighten only)")))
        self.read = ToggleRow("eye", t("读取", "Read"), "", True)
        self.write = ToggleRow("file", t("写入", "Write"), "", False)
        self.terminal = ToggleRow("terminal", t("终端", "Terminal"), "", False)
        self.dangerous = ToggleRow("alert", t("危险命令", "Dangerous"), "", False)
        for toggle in (self.read, self.write, self.terminal, self.dangerous):
            fl.addWidget(toggle)
        self.prompt = QPlainTextEdit()
        self.prompt.setFixedHeight(100)
        self.prompt.setPlaceholderText(t("该配置的可复用系统提示词", "Reusable system prompt for this profile"))
        fl.addWidget(Field(t("系统提示词", "System prompt"), self.prompt))
        self.error = QLabel("")
        self.error.setWordWrap(True)
        self.error.setStyleSheet(f"color:{colors()['red']};font-size:10px;")
        fl.addWidget(self.error)
        fl.addStretch(1)
        body.addWidget(form, 1)
        self._refresh_models()

    def _refresh_models(self) -> None:
        current = self.model.currentData()
        self.model.blockSignals(True)
        try:
            self.model.clear()
            for model in self.service.list_api_models():
                self.model.addItem(f"{model.display_name} · {model.model_id}", model.id)
            # Route placeholders stay visible (only if they already exist, so
            # opening the dialog never writes rows) because a Codex/Web profile
            # is bound to exactly one of them.
            for model_id in (AppService.CODEX_MODEL_ID, AppService.WEB_MODEL_ID):
                model = self.service.get_model(model_id)
                if model is not None:
                    self.model.addItem(
                        f"{model.display_name} · {model.model_id}"
                        + t("（路线占位）", " (route placeholder)"),
                        model.id,
                    )
        finally:
            self.model.blockSignals(False)
        idx = self.model.findData(current) if current else -1
        if idx >= 0:
            self.model.setCurrentIndex(idx)

    def refresh(self) -> None:
        current_id = self.current.id if self.current else None
        self.list.blockSignals(True)
        self.list.clear()
        for agent in self.service.list_agents(include_archived=True):
            item = QListWidgetItem(
                f"{agent.name}" + (t("（已归档）", " (archived)") if agent.archived else "")
            )
            item.setData(Qt.ItemDataRole.UserRole, agent)
            self.list.addItem(item)
            if agent.id == current_id:
                self.list.setCurrentItem(item)
        self.list.blockSignals(False)
        if self.list.currentItem() is None and self.list.count():
            self.list.setCurrentRow(0)

    def _select(self, current: QListWidgetItem | None, _previous=None) -> None:
        self.current = current.data(Qt.ItemDataRole.UserRole) if current else None
        agent = self.current
        if agent is None:
            return
        self.name.setText(agent.name)
        self.role.setText(agent.role)
        self.description.setText(agent.description)
        self._refresh_models()
        idx = self.model.findData(agent.model_config_id)
        if idx < 0:
            # No silent fallback to index 0: that is how a profile lost its
            # model while showing a different one as selected.
            model = self.service.get_model(agent.model_config_id)
            if model is not None:
                self.model.addItem(f"{model.display_name} · {model.model_id}", model.id)
                idx = self.model.count() - 1
        self.model.setCurrentIndex(idx if idx >= 0 else 0)
        idx = self.adapter.findData(agent.adapter_type)
        self.adapter.setCurrentIndex(max(0, idx))
        self.workspace.setText(agent.default_workspace or "")
        idx = self.scope.findData(agent.memory_scope)
        self.scope.setCurrentIndex(max(0, idx))
        perms = dict(DEFAULT_PERMISSIONS)
        perms.update(agent.permissions or {})
        self.read.setChecked(bool(perms.get("read", True)))
        self.write.setChecked(bool(perms.get("write", False)))
        self.terminal.setChecked(bool(perms.get("terminal", False)))
        self.dangerous.setChecked(bool(perms.get("dangerous", False)))
        self.prompt.setPlainText(agent.system_prompt)
        self.error.setText("")

    def _new(self) -> None:
        self.current = None
        self.list.clearSelection()
        idx = self.adapter.findData("pydantic_ai")
        if idx >= 0:
            self.adapter.setCurrentIndex(idx)
        idx = self.scope.findData("session")
        if idx >= 0:
            self.scope.setCurrentIndex(idx)
        if self.model.count():
            self.model.setCurrentIndex(0)
        self.name.setText("")
        self.role.setText("worker")
        self.description.setText("")
        self.workspace.setText("")
        self.prompt.setPlainText("")
        self.error.setText("")
        for toggle in (self.read, self.write, self.terminal, self.dangerous):
            toggle.setChecked(toggle is self.read)

    def _browse(self) -> None:
        path = QFileDialog.getExistingDirectory(self, t("选择默认工作目录", "Choose default workspace"), str(Path.home()))
        if path:
            self.workspace.setText(path)

    def _permissions(self) -> dict[str, bool]:
        return {
            "read": self.read.isChecked(),
            "write": self.write.isChecked(),
            "terminal": self.terminal.isChecked(),
            "dangerous": self.dangerous.isChecked(),
        }

    def _save(self) -> None:
        name = self.name.text().strip()
        route = str(self.adapter.currentData())
        model_id = str(self.model.currentData() or "")
        if not name or (not model_id and route == "pydantic_ai"):
            if name and route != "pydantic_ai":
                self.error.setText(t(
                    "该路线由适配器锁定模型，无需选择模型。",
                    "This route locks its model inside the adapter.",
                ))
                return
            self.error.setText(t("配置名称和模型必填。", "Profile name and model are required."))
            return
        try:
            if self.current is None:
                agent = self.service.create_agent(
                    name=name,
                    model_config_id=model_id,
                    role=self.role.text().strip() or "worker",
                    description=self.description.text().strip(),
                    system_prompt=self.prompt.toPlainText().strip(),
                    permissions=self._permissions(),
                    default_workspace=self.workspace.text().strip() or None,
                    adapter_type=route,
                    memory_scope=str(self.scope.currentData()),
                )
                self.current = agent
            else:
                agent = self.current
                agent.name = name
                agent.model_config_id = model_id
                agent.role = self.role.text().strip() or "worker"
                agent.description = self.description.text().strip()
                agent.system_prompt = self.prompt.toPlainText().strip()
                agent.permissions = self._permissions()
                agent.default_workspace = self.workspace.text().strip() or None
                agent.adapter_type = route
                agent.memory_scope = str(self.scope.currentData())
                self.current = self.service.update_agent(agent)
            self.error.setText("")
            self.refresh()
        except Exception as exc:  # noqa: BLE001
            self.error.setText(f"{type(exc).__name__}: {exc}")

    def _toggle_archive(self) -> None:
        if self.current is None:
            return
        if self.current.archived:
            self.service.unarchive_agent(self.current.id)
        else:
            self.service.archive_agent(self.current.id)
        self.refresh()

    def _delete(self) -> None:
        if self.current is None:
            return
        if QMessageBox.question(
            self,
            t("删除配置", "Delete profile"),
            t("只允许删除没有关联会话的配置。继续？", "Only profiles without sessions can be deleted. Continue?"),
        ) != QMessageBox.StandardButton.Yes:
            return
        try:
            self.service.delete_agent(self.current.id)
            self.current = None
            self.refresh()
        except Exception as exc:  # noqa: BLE001
            self.error.setText(f"{type(exc).__name__}: {exc}")
