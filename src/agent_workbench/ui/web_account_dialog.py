"""Web 账号 GUI：新增账号、打开可见登录窗口、检查登录、移除账号。

账号 = 独立 Chromium profile 目录。登录由用户在官方页面完成，程序不读取
Cookie；检查登录只回答"页面里有没有对话输入框"。运行中的会话占用同一目录，
因此打开登录窗口/检查前会先检查浏览器池。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from PySide6.QtCore import QProcess, QProcessEnvironment, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from agent_workbench.adapters.web_profiles import PLATFORM_PRESETS, WebAccountStore


def _python() -> str:
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe":
        console = exe.with_name("python.exe")
        if console.exists():
            return str(console)
    return str(exe)


def _src_path() -> str:
    return str(Path(__file__).resolve().parents[2])


class WebAccountEditDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("新增 Web 账号")
        self.setMinimumWidth(520)

        self.label = QLineEdit()
        self.label.setPlaceholderText("例如：Open WebUI 管理员")
        self.platform = QComboBox()
        for key, preset in PLATFORM_PRESETS.items():
            self.platform.addItem(str(preset["label"]), key)
        self.url = QLineEdit(str(next(iter(PLATFORM_PRESETS.values()))["default_url"]))
        self.platform.currentIndexChanged.connect(self._sync_url)
        self.directory = QComboBox()
        self.directory.addItem("新建目录（按账号名）", "")
        for name in WebAccountStore().existing_profile_dirs():
            self.directory.addItem(f"复用已有目录：{name}", str(WebAccountStore().root / name))

        form = QFormLayout()
        form.addRow("账号名称", self.label)
        form.addRow("平台", self.platform)
        form.addRow("地址", self.url)
        form.addRow("浏览器目录", self.directory)
        hint = QLabel(
            "账号使用独立的浏览器目录；同名账号会复用已存在的目录（可直接沿用之前登录过的目录名）。"
        )
        hint.setWordWrap(True)
        hint.setObjectName("subtitle")

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("添加")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(hint)
        layout.addWidget(buttons)

    def _sync_url(self) -> None:
        preset = PLATFORM_PRESETS.get(self.platform.currentData()) or {}
        self.url.setText(str(preset.get("default_url") or ""))

    def _accept(self) -> None:
        if not self.label.text().strip():
            QMessageBox.warning(self, "缺少名称", "请填写账号名称。")
            return
        if not self.url.text().strip().startswith(("http://", "https://")):
            QMessageBox.warning(self, "地址无效", "地址必须以 http:// 或 https:// 开头。")
            return
        self.accept()

    def values(self) -> dict[str, str]:
        return {
            "label": self.label.text().strip(),
            "platform": str(self.platform.currentData()),
            "url": self.url.text().strip(),
            "user_data_dir": self.directory.currentData() or None,
        }


class WebAccountDialog(QDialog):
    def __init__(self, service, parent=None):
        super().__init__(parent)
        self.service = service
        self.setWindowTitle("Web 账号")
        self.setMinimumWidth(760)
        self._check_proc: QProcess | None = None
        self._checking_id = ""

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["账号", "平台 · 地址", "状态"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setColumnWidth(0, 150)
        self.table.setColumnWidth(1, 380)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setFixedHeight(120)
        self.log.setPlaceholderText("登录与检查信息")

        add_btn = QPushButton("新增账号")
        add_btn.clicked.connect(self._add)
        login_btn = QPushButton("打开登录窗口")
        login_btn.clicked.connect(self._login)
        check_btn = QPushButton("检查登录")
        check_btn.clicked.connect(self._check)
        remove_btn = QPushButton("移除账号")
        remove_btn.clicked.connect(self._remove)
        row = QHBoxLayout()
        for button in (add_btn, login_btn, check_btn, remove_btn):
            row.addWidget(button)
        row.addStretch(1)

        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        box.button(QDialogButtonBox.StandardButton.Close).setText("关闭")
        box.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(self.table)
        layout.addLayout(row)
        layout.addWidget(QLabel("登录窗口与运行中的会话不能同时占用同一个账号目录；请先停止会话再登录。"))
        layout.addWidget(self.log)
        layout.addWidget(box)
        self.refresh()

    # ---- data -----------------------------------------------------------
    def refresh(self) -> None:
        accounts = self.service.list_web_accounts()
        self.table.setRowCount(len(accounts))
        for row, account in enumerate(accounts):
            name = QTableWidgetItem(account.label)
            name.setData(Qt.ItemDataRole.UserRole, account.id)
            self.table.setItem(row, 0, name)
            preset = PLATFORM_PRESETS.get(account.platform) or {}
            self.table.setItem(
                row, 1, QTableWidgetItem(f"{preset.get('label') or account.platform} · {account.url}")
            )
            self.table.setItem(row, 2, QTableWidgetItem("未检查"))

    def _selected(self) -> str:
        row = self.table.currentRow()
        if row < 0:
            return ""
        item = self.table.item(row, 0)
        return str(item.data(Qt.ItemDataRole.UserRole) or "") if item else ""

    def _append(self, text: str) -> None:
        self.log.appendPlainText(text)

    def _set_status(self, account_id: str, text: str) -> None:
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            if item and item.data(Qt.ItemDataRole.UserRole) == account_id:
                self.table.setItem(row, 2, QTableWidgetItem(text))
                return

    # ---- actions --------------------------------------------------------
    def _add(self) -> None:
        dialog = WebAccountEditDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        values = dialog.values()
        try:
            account = self.service.create_web_account(**values)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "新增失败", str(exc))
            return
        self._append(f"已新增 {account.label}（目录 {account.user_data_dir}）")
        self.refresh()
        self._append("下一步：选中该账号 → 打开登录窗口 → 在浏览器里完成登录 → 检查登录。")

    def _login(self) -> None:
        account_id = self._selected()
        if not account_id:
            QMessageBox.information(self, "未选择账号", "请先在列表里选择一个账号。")
            return
        if self.service.web_account_busy(account_id):
            QMessageBox.warning(self, "账号正在使用", "该账号的浏览器正被运行中的会话占用，请先停止会话。")
            return
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONPATH", _src_path())
        env.insert("PYTHONIOENCODING", "utf-8")
        process = QProcess(self)
        process.setProcessEnvironment(env)
        process.setProgram(_python())
        process.setArguments(["-m", "agent_workbench.web_profile_cli", "login", account_id])
        started, _pid = process.startDetached()
        if not started:
            QMessageBox.critical(self, "启动失败", "无法打开登录窗口，请检查 Playwright 是否已安装浏览器。")
            return
        self._append(f"已打开登录窗口：{account_id}。完成登录后关闭该浏览器窗口，再点“检查登录”。")
        self._set_status(account_id, "登录窗口已打开")

    def _check(self) -> None:
        account_id = self._selected()
        if not account_id:
            QMessageBox.information(self, "未选择账号", "请先在列表里选择一个账号。")
            return
        if self._check_proc is not None and self._check_proc.state() != QProcess.ProcessState.NotRunning:
            QMessageBox.information(self, "正在检查", "上一次检查还没结束。")
            return
        if self.service.web_account_busy(account_id):
            QMessageBox.warning(self, "账号正在使用", "该账号正被运行中的会话占用，请先停止会话。")
            return

        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONPATH", _src_path())
        env.insert("PYTHONIOENCODING", "utf-8")
        process = QProcess(self)
        process.setProcessEnvironment(env)
        process.setProgram(_python())
        process.setArguments(["-m", "agent_workbench.web_profile_cli", "check", account_id])
        process.finished.connect(lambda code, status: self._check_finished(code))
        process.errorOccurred.connect(lambda error: self._append(f"检查进程错误：{error}"))
        self._check_proc = process
        self._checking_id = account_id
        self._set_status(account_id, "检查中…")
        self._append(f"正在检查 {account_id} …")
        process.start()

    def _check_finished(self, code: int) -> None:
        process = self._check_proc
        account_id = self._checking_id
        self._checking_id = ""
        payload: dict = {}
        if process is not None:
            raw = bytes(process.readAllStandardOutput()).decode("utf-8", errors="replace").strip()
            error = bytes(process.readAllStandardError()).decode("utf-8", errors="replace").strip()
            for line in reversed(raw.splitlines()):
                line = line.strip()
                if not line.startswith("{"):
                    continue
                try:
                    payload = json.loads(line)
                    break
                except json.JSONDecodeError:
                    continue
            if not payload:
                self._append(f"检查失败（退出码 {code}）：{(error or raw)[-500:]}")
                if account_id:
                    self._set_status(account_id, "检查失败")
                return
        if payload.get("ok") and payload.get("logged_in"):
            self._set_status(account_id, "已登录")
            self._append(f"{account_id}：已登录（{payload.get('title') or ''}）")
        elif payload.get("ok"):
            self._set_status(account_id, "未登录")
            self._append(f"{account_id}：未登录，请点“打开登录窗口”完成登录。")
        else:
            self._set_status(account_id, "检查失败")
            self._append(f"{account_id}：{payload.get('error') or '未知错误'}")

    def _remove(self) -> None:
        account_id = self._selected()
        if not account_id:
            QMessageBox.information(self, "未选择账号", "请先在列表里选择一个账号。")
            return
        if self.service.web_account_busy(account_id):
            QMessageBox.warning(self, "账号正在使用", "该账号正被运行中的会话占用，请先停止会话。")
            return
        answer = QMessageBox.question(
            self,
            "移除账号",
            "只移除账号记录，不删除浏览器目录（登录态仍在，之后可用同名账号找回）。继续？",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        if self.service.delete_web_account(account_id):
            self._append(f"已移除 {account_id}（浏览器目录保留）")
        self.refresh()

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._check_proc is not None and self._check_proc.state() != QProcess.ProcessState.NotRunning:
            self._check_proc.kill()
            self._check_proc.waitForFinished(2000)
        super().closeEvent(event)
