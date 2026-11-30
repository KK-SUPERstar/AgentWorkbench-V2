"""GUI for the ChatGPT account behind the Codex native route.

Two homes are supported and kept strictly apart:
- shared: reuse the official `~/.codex` login. Nothing is written there.
- isolated: a private CODEX_HOME under AgentWorkbench, logged in separately.

No token is ever read by this dialog: login happens inside Codex, and the
dialog only renders what `account/read` returns.
"""

from __future__ import annotations

import concurrent.futures
from typing import Any, Callable

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
)

from agent_workbench.adapters.codex_app_server import load_codex_settings, save_codex_settings
from agent_workbench.application.codex_accounts import CodexAccountController


class CodexAccountDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Codex 账号")
        self.setMinimumWidth(620)
        self.controller = CodexAccountController()
        self._jobs: list[tuple[concurrent.futures.Future, Callable[[Any], None]]] = []
        self._login_id: str | None = None
        self._waiting_login = False

        settings = load_codex_settings()
        self.mode = str(settings.get("home_mode") or "shared")

        self.shared_radio = QRadioButton("复用官方 Codex 登录态（~/.codex，只读不改配置）")
        self.isolated_radio = QRadioButton("独立账号目录（AgentWorkbench 私有 CODEX_HOME）")
        (self.shared_radio if self.mode == "shared" else self.isolated_radio).setChecked(True)
        self.shared_radio.toggled.connect(self._on_mode_changed)
        self.isolated_radio.toggled.connect(self._on_mode_changed)

        mode_box = QGroupBox("账号来源")
        mode_layout = QVBoxLayout(mode_box)
        mode_layout.addWidget(self.shared_radio)
        mode_layout.addWidget(self.isolated_radio)
        hint = QLabel("两种模式都通过官方 codex app-server 登录；不会写入或改写 ~/.codex/config.toml。")
        hint.setWordWrap(True)
        hint.setObjectName("subtitle")
        mode_layout.addWidget(hint)

        self.state = QLabel("正在读取…")
        self.state.setWordWrap(True)
        self.detail = QLabel("")
        self.detail.setWordWrap(True)
        self.detail.setObjectName("subtitle")
        self.path_label = QLabel("")
        self.path_label.setWordWrap(True)
        self.path_label.setObjectName("subtitle")

        form = QFormLayout()
        form.addRow("状态", self.state)
        form.addRow("账号", self.detail)
        form.addRow("运行目录", self.path_label)

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setFixedHeight(120)
        self.log.setPlaceholderText("登录与诊断信息")

        self.refresh_btn = QPushButton("刷新")
        self.refresh_btn.clicked.connect(self.refresh)
        self.login_btn = QPushButton("浏览器登录")
        self.login_btn.clicked.connect(lambda: self._start_login(device=False))
        self.device_btn = QPushButton("设备码登录")
        self.device_btn.clicked.connect(lambda: self._start_login(device=True))
        self.logout_btn = QPushButton("退出登录")
        self.logout_btn.clicked.connect(self._logout)
        buttons_row = QHBoxLayout()
        for button in (self.refresh_btn, self.login_btn, self.device_btn, self.logout_btn):
            buttons_row.addWidget(button)
        buttons_row.addStretch(1)

        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        box.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(mode_box)
        layout.addLayout(form)
        layout.addLayout(buttons_row)
        layout.addWidget(self.log)
        layout.addWidget(box)

        self._timer = QTimer(self)
        self._timer.setInterval(300)
        self._timer.timeout.connect(self._poll)
        self._timer.start()
        self.refresh()

    # ---- async plumbing --------------------------------------------------
    def _run(self, coro, callback: Callable[[Any], None]) -> None:
        future = self.controller.submit(coro)
        self._jobs.append((future, callback))

    def _poll(self) -> None:
        remaining: list[tuple[concurrent.futures.Future, Callable[[Any], None]]] = []
        for future, callback in self._jobs:
            if not future.done():
                remaining.append((future, callback))
                continue
            try:
                callback(future.result())
            except Exception as exc:  # noqa: BLE001
                self._append_log(f"失败：{type(exc).__name__}: {exc}")
                self._reset_buttons()
        self._jobs = remaining

    def _append_log(self, text: str) -> None:
        self.log.appendPlainText(text)

    def _reset_buttons(self) -> None:
        for button in (self.refresh_btn, self.login_btn, self.device_btn, self.logout_btn):
            button.setEnabled(True)

    def _busy(self) -> None:
        for button in (self.refresh_btn, self.login_btn, self.device_btn, self.logout_btn):
            button.setEnabled(False)

    # ---- actions ---------------------------------------------------------
    def _on_mode_changed(self) -> None:
        self.mode = "shared" if self.shared_radio.isChecked() else "isolated"
        save_codex_settings({"home_mode": self.mode})
        self._invalidate_runtime()
        self.refresh()

    def refresh(self) -> None:
        self.state.setText("正在读取…")
        self._run(self.controller.status(self.mode), self._render_status)

    def _render_status(self, info: dict[str, Any]) -> None:
        self.path_label.setText(
            f"{info.get('home_mode')} · {info.get('codex_home')}\n程序：{info.get('command') or '未找到'}"
        )
        if not info.get("ok"):
            self.state.setText(f"不可用：{info.get('error')}")
            self.detail.setText("")
            self._append_log(str(info.get("error") or ""))
            return
        account = info.get("account") or {}
        kind = account.get("type")
        if kind == "chatgpt":
            self.state.setText("已登录（ChatGPT 账号）")
            self.detail.setText(
                f"{account.get('email') or '(未知邮箱)'} · 套餐 {account.get('plan') or 'unknown'}"
                + (f" · 工作区 {account.get('workspace')}" if account.get("workspace") else "")
            )
        elif kind == "apiKey":
            self.state.setText("已登录（API Key）")
            self.detail.setText("当前账号使用 API Key 认证")
        else:
            self.state.setText("未登录")
            self.detail.setText("点击“浏览器登录”或“设备码登录”完成 ChatGPT 授权")

    def _invalidate_runtime(self) -> None:
        """Drop the runtime's app-server so the next turn reloads the new auth.

        This runs on the GUI thread; the pool only gets a stale flag and closes
        its processes on the runtime loop at the next ``get``/``close_all``.
        """
        try:
            from agent_workbench.adapters.codex_app_server import POOL

            POOL.invalidate()
        except Exception:
            pass

    def _start_login(self, *, device: bool) -> None:
        self._busy()
        self._append_log("正在启动登录…" if not device else "正在申请设备码…")
        self._run(self.controller.start_login(self.mode, device_code=device), self._on_login_started)

    def _on_login_started(self, result: dict[str, Any]) -> None:
        self._login_id = str(result.get("loginId") or "")
        url = result.get("authUrl") or result.get("verificationUrl") or ""
        code = result.get("userCode") or ""
        if code:
            self._append_log(f"验证码：{code}（已打开 {url}）")
        elif url:
            self._append_log(f"已打开授权页：{url}")
        if url:
            QDesktopServices.openUrl(QUrl(url))
        self.state.setText("等待浏览器授权…")
        self._waiting_login = True
        self._run(self.controller.wait_login(self._login_id, 300), self._on_login_finished)

    def _on_login_finished(self, result: dict[str, Any]) -> None:
        self._waiting_login = False
        self._reset_buttons()
        if result.get("success"):
            self._append_log("登录成功")
            self._invalidate_runtime()
            self.refresh()
        else:
            self._append_log(f"登录未完成：{result.get('error') or '未知原因'}")
            self.state.setText("登录未完成")

    def _logout(self) -> None:
        if QMessageBox.question(self, "退出登录", "确定退出当前 Codex 账号？") != QMessageBox.StandardButton.Yes:
            return
        self._busy()
        self._run(self.controller.logout(self.mode), self._on_logout)

    def _on_logout(self, result: dict[str, Any]) -> None:
        self._reset_buttons()
        self._append_log("已退出登录" if result.get("ok") else f"退出失败：{result.get('error')}")
        if result.get("ok"):
            self._invalidate_runtime()
        self.refresh()

    def closeEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        try:
            self.controller.close()
        except Exception:
            pass
        super().closeEvent(event)
