from __future__ import annotations

import asyncio
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from agent_workbench.adapters.registry import AGENT_ROUTES
from agent_workbench.application.service import AppService
from agent_workbench.domain.entities import ModelConfig
from agent_workbench.providers.specs import PROVIDERS, spec_for


class ModelEditDialog(QDialog):
    def __init__(self, service: AppService, model: ModelConfig | None = None, parent=None):
        super().__init__(parent)
        self.service = service
        self.model = model
        self.setWindowTitle("编辑模型" if model else "新增模型")
        self.setMinimumWidth(520)

        self.name = QLineEdit(model.display_name if model else "")
        self.provider = QComboBox()
        for key, spec in PROVIDERS.items():
            self.provider.addItem(spec.label, key)
        if model:
            index = self.provider.findData(model.provider)
            if index >= 0:
                self.provider.setCurrentIndex(index)
        self.base_url = QLineEdit(model.base_url if model else "")
        self.model_id = QLineEdit(model.model_id if model else "")
        self.api_key = QLineEdit()
        self.api_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key.setPlaceholderText("编辑时留空表示保留原有 Key")
        self.context_limit = QSpinBox()
        self.context_limit.setRange(8_000, 2_000_000)
        self.context_limit.setValue(model.context_limit if model else 128_000)
        self.max_output = QSpinBox()
        self.max_output.setRange(256, 131_072)
        self.max_output.setValue(model.max_output if model else 8_192)
        self.timeout = QSpinBox()
        self.timeout.setRange(10, 600)
        self.timeout.setValue(int(model.timeout_s) if model else 180)

        note = QLabel("")
        note.setWordWrap(True)
        note.setStyleSheet("color:#666")

        def apply_provider_defaults() -> None:
            spec = spec_for(self.provider.currentData())
            if not self.base_url.text().strip():
                self.base_url.setText(spec.default_base_url)
            if not self.model_id.text().strip():
                self.model_id.setText(spec.default_model)
            note.setText(spec.notes)

        self.provider.currentIndexChanged.connect(apply_provider_defaults)
        apply_provider_defaults()

        form = QFormLayout()
        form.addRow("显示名称", self.name)
        form.addRow("供应商", self.provider)
        form.addRow("Base URL", self.base_url)
        form.addRow("Model ID / 接入点", self.model_id)
        form.addRow("API Key", self.api_key)
        form.addRow("上下文窗口", self.context_limit)
        form.addRow("最大输出", self.max_output)
        form.addRow("超时（秒）", self.timeout)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(note)
        layout.addWidget(buttons)

    def _save(self) -> None:
        if not self.name.text().strip():
            QMessageBox.warning(self, "缺少名称", "请填写模型显示名称。")
            return
        if not self.base_url.text().strip() or not self.model_id.text().strip():
            QMessageBox.warning(self, "配置不完整", "Base URL 与 Model ID 不能为空。")
            return
        if self.model is None and not self.api_key.text().strip():
            QMessageBox.warning(self, "缺少 Key", "新增模型必须填写 API Key。")
            return
        config = ModelConfig(
            id=self.model.id if self.model else "",
            display_name=self.name.text().strip(),
            provider=self.provider.currentData(),
            base_url=self.base_url.text().strip().rstrip("/"),
            model_id=self.model_id.text().strip(),
            credential_ref=self.model.credential_ref if self.model else None,
            context_limit=self.context_limit.value(),
            max_output=self.max_output.value(),
            timeout_s=float(self.timeout.value()),
            params=dict(self.model.params) if self.model else {},
            capabilities=dict(self.model.capabilities) if self.model else {},
            enabled=True,
        )
        try:
            self.service.save_model(config, self.api_key.text().strip() or None)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "保存失败", str(exc))
            return
        self.accept()


class ModelManagerDialog(QDialog):
    def __init__(self, service: AppService, parent=None):
        super().__init__(parent)
        self.service = service
        self.setWindowTitle("模型管理")
        self.resize(760, 460)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["名称", "供应商", "Model ID", "Base URL", "能力"])
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(True)

        add = QPushButton("新增")
        edit = QPushButton("编辑")
        probe = QPushButton("真实探测")
        delete = QPushButton("删除")
        close = QPushButton("关闭")
        add.clicked.connect(self._add)
        edit.clicked.connect(self._edit)
        probe.clicked.connect(self._probe)
        delete.clicked.connect(self._delete)
        close.clicked.connect(self.accept)

        row = QHBoxLayout()
        for button in (add, edit, probe, delete):
            row.addWidget(button)
        row.addStretch(1)
        row.addWidget(close)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("模型配置保存在本机 SQLite，API Key 由 Windows DPAPI 加密。"))
        layout.addWidget(self.table)
        layout.addLayout(row)
        self.refresh()

    def refresh(self) -> None:
        models = self.service.list_models()
        self.table.setRowCount(len(models))
        for row, model in enumerate(models):
            values = [
                model.display_name,
                PROVIDERS.get(model.provider, PROVIDERS["custom"]).label,
                model.model_id,
                model.base_url,
                ", ".join(k for k, v in (model.capabilities or {}).items() if v) or "未探测",
            ]
            for col, value in enumerate(values):
                self.table.setItem(row, col, QTableWidgetItem(str(value)))
        self.models = models

    def _selected(self) -> ModelConfig | None:
        row = self.table.currentRow()
        if row < 0 or row >= len(self.models):
            QMessageBox.information(self, "未选择", "请先选择一个模型。")
            return None
        return self.models[row]

    def _add(self) -> None:
        if ModelEditDialog(self.service, parent=self).exec():
            self.refresh()

    def _edit(self) -> None:
        model = self._selected()
        if model and ModelEditDialog(self.service, model, parent=self).exec():
            self.refresh()

    def _delete(self) -> None:
        model = self._selected()
        if not model:
            return
        if QMessageBox.question(self, "删除模型", f"删除「{model.display_name}」？") == QMessageBox.StandardButton.Yes:
            self.service.delete_model(model.id)
            self.refresh()

    def _probe(self) -> None:
        model = self._selected()
        if not model:
            return
        self.setEnabled(False)
        QMessageBox.information(self, "开始探测", "将执行真实文本流与工具调用探测，可能需要几十秒。")
        asyncio.create_task(self._run_probe(model))

    async def _run_probe(self, model: ModelConfig) -> None:
        try:
            result = await self.service.probe_model(model)
            if result.ok:
                detail = "\n".join(
                    f"{check.name}：{'通过' if check.ok else '失败'}  {check.detail}  ({check.latency_ms or 0} ms)"
                    for check in result.checks
                )
                QMessageBox.information(self, "探测通过", detail or "探测通过")
            else:
                QMessageBox.warning(self, "探测失败", result.error or "未知错误")
        finally:
            self.setEnabled(True)
            self.refresh()


class SessionDialog(QDialog):
    def __init__(self, service: AppService, parent=None):
        super().__init__(parent)
        self.service = service
        self.setWindowTitle("新建会话")
        self.setMinimumWidth(560)

        self.name = QLineEdit()
        self.model = QComboBox()
        for config in service.list_models(enabled_only=True):
            self.model.addItem(f"{config.display_name} · {config.model_id}", config.id)
        self.adapter = QComboBox()
        for route in AGENT_ROUTES:
            self.adapter.addItem(route["label"], route["id"])
            index = self.adapter.count() - 1
            self.adapter.setItemData(index, route["description"], Qt.ItemDataRole.ToolTipRole)
            if not route["available"]:
                self.adapter.model().item(index).setEnabled(False)
        self.adapter.currentIndexChanged.connect(self._on_adapter_changed)
        self.web_account = QComboBox()
        self._refresh_web_accounts()
        manage_web = QPushButton("管理…")
        manage_web.clicked.connect(self._manage_web_accounts)
        web_row = QHBoxLayout()
        web_row.addWidget(self.web_account, 1)
        web_row.addWidget(manage_web)
        self.workspace = QLineEdit()
        browse = QPushButton("选择…")
        browse.clicked.connect(self._browse)
        workspace_row = QHBoxLayout()
        workspace_row.addWidget(self.workspace)
        workspace_row.addWidget(browse)

        self.read = QCheckBox("读取项目")
        self.read.setChecked(True)
        self.write = QCheckBox("创建/修改文件")
        self.terminal = QCheckBox("执行命令/测试")
        self.dangerous = QCheckBox("允许危险命令（仍受拦截表约束）")
        self.memory = QCheckBox("启用长期记忆")
        self.system_prompt = QPlainTextEdit()
        self.system_prompt.setPlaceholderText("可选：该会话的额外系统指令")
        self.system_prompt.setFixedHeight(90)

        form = QFormLayout()
        form.addRow("会话名称", self.name)
        form.addRow("模型", self.model)
        form.addRow("Agent 类型", self.adapter)
        form.addRow("Web 账号", web_row)
        form.addRow("工作目录", workspace_row)
        form.addRow("读取", self.read)
        form.addRow("写入", self.write)
        form.addRow("终端", self.terminal)
        form.addRow("危险命令", self.dangerous)
        form.addRow("记忆", self.memory)
        form.addRow("系统提示", self.system_prompt)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("创建")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(QLabel("写入/终端权限必须绑定工作目录；权限由本地执行器强制检查。"))
        layout.addWidget(buttons)

    def _refresh_web_accounts(self) -> None:
        current = self.web_account.currentData()
        self.web_account.clear()
        accounts = self.service.list_web_accounts()
        for account in accounts:
            self.web_account.addItem(f"{account.label} · {account.url}", account.id)
        if current:
            index = self.web_account.findData(current)
            if index >= 0:
                self.web_account.setCurrentIndex(index)
        if not accounts:
            self.web_account.addItem("（暂无账号，点“管理…”新增）", None)

    def _manage_web_accounts(self) -> None:
        from agent_workbench.ui.web_account_dialog import WebAccountDialog

        WebAccountDialog(self.service, self).exec()
        self._refresh_web_accounts()

    def _on_adapter_changed(self) -> None:
        kind = self.adapter.currentData()
        is_codex = kind == "codex"
        is_web = kind == "web_playwright"
        self.model.setEnabled(not (is_codex or is_web))
        self.web_account.setEnabled(is_web and self.web_account.currentData() is not None)
        if is_codex:
            config = self.service.ensure_codex_model()
            index = self.model.findData(config.id)
            if index < 0:
                self.model.addItem(f"{config.display_name} · {config.model_id}", config.id)
                index = self.model.count() - 1
            self.model.setCurrentIndex(index)
            self.read.setChecked(True)
            if not self.workspace.text().strip():
                self.workspace.setPlaceholderText("Native Agent 必须选择工作目录")
        elif is_web:
            config = self.service.ensure_web_model()
            index = self.model.findData(config.id)
            if index < 0:
                self.model.addItem(f"{config.display_name} · {config.model_id}", config.id)
                index = self.model.count() - 1
            self.model.setCurrentIndex(index)
            self.read.setChecked(True)
            if not self.workspace.text().strip():
                self.workspace.setPlaceholderText("Web Agent 必须选择工作目录（本地工具只在此目录内执行）")
        else:
            self.workspace.setPlaceholderText("")

    def _browse(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "选择工作目录", str(Path.home()))
        if path:
            self.workspace.setText(path)

    def _save(self) -> None:
        if not self.name.text().strip():
            QMessageBox.warning(self, "缺少名称", "请填写会话名称。")
            return
        adapter_type = self.adapter.currentData() or "pydantic_ai"
        if adapter_type == "codex":
            model_id = self.service.ensure_codex_model().id
        elif adapter_type == "web_playwright":
            model_id = self.service.ensure_web_model().id
            if self.web_account.currentData() is None:
                QMessageBox.warning(
                    self, "缺少 Web 账号", "请先点“管理…”新增一个 Web 账号，并在浏览器里完成登录。"
                )
                return
        else:
            model_id = self.model.currentData()
        if model_id is None:
            QMessageBox.warning(self, "缺少模型", "请先在模型管理中新增模型。")
            return
        try:
            self.service.create_session(
                name=self.name.text().strip(),
                model_config_id=model_id,
                workspace_path=self.workspace.text().strip() or None,
                system_prompt=self.system_prompt.toPlainText().strip(),
                permissions={
                    "read": self.read.isChecked(),
                    "write": self.write.isChecked(),
                    "terminal": self.terminal.isChecked(),
                    "dangerous": self.dangerous.isChecked(),
                },
                memory_enabled=self.memory.isChecked(),
                adapter_type=adapter_type,
                web_account_id=(
                    self.web_account.currentData() if adapter_type == "web_playwright" else None
                ),
            )
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "创建失败", str(exc))
            return
        self.accept()
