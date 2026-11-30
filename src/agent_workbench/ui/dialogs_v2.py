from __future__ import annotations

from pathlib import Path
from typing import Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from agent_workbench.application.service import AppService
from agent_workbench.ui.components import Card, Field, SectionLabel, ToggleRow
from agent_workbench.ui.design import ThemeManager, colors
from agent_workbench.ui.i18n import language, set_language, t
from agent_workbench.ui.icons import icon
from agent_workbench.ui.memory_center import MemorySettingsSection


class RouteCard(QFrame):
    clicked = Signal(str)

    def __init__(self, route: str, title: str, desc: str, icon_name: str, enabled: bool = True, parent=None):
        super().__init__(parent)
        self.route = route
        self.enabled = enabled
        self.active = False
        self.setObjectName("RouteCard")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor if enabled else Qt.CursorShape.ForbiddenCursor)
        self.setFixedHeight(66)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 9, 10, 9)
        lay.setSpacing(9)
        self.tile = QLabel()
        self.tile.setFixedSize(32, 32)
        self.tile.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.icon_name = icon_name
        self.tile.setPixmap(icon(icon_name, colors()["text_2"], 17).pixmap(17, 17))
        lay.addWidget(self.tile)
        text = QVBoxLayout()
        text.setSpacing(1)
        self.title = QLabel(title)
        self.title.setStyleSheet(f"font-size:11.5px;font-weight:650;color:{colors()['text']};")
        self.desc = QLabel(desc)
        self.desc.setStyleSheet(f"font-size:9.5px;color:{colors()['text_3']};")
        text.addWidget(self.title)
        text.addWidget(self.desc)
        lay.addLayout(text, 1)
        self.check = QLabel("✓")
        self.check.setStyleSheet(f"color:{colors()['lime']};font-size:12px;font-weight:700;")
        self.check.setVisible(False)
        lay.addWidget(self.check)
        self._restyle()

    def _restyle(self) -> None:
        bg = colors()["lime_soft"] if self.active else "transparent"
        border = colors()["lime"] if self.active else "transparent"
        self.setStyleSheet(
            f"QFrame#RouteCard{{background:{bg};border:1px solid {border};border-radius:9px;}}"
            f"QFrame#RouteCard:hover{{background:{colors()['surface_2']};}}"
        )
        self.tile.setStyleSheet(
            f"background:{colors()['lime_soft'] if self.active else colors()['surface_3']};border-radius:8px;"
        )
        if not self.enabled:
            self.title.setStyleSheet(f"font-size:11.5px;font-weight:650;color:{colors()['text_3']};")
            self.desc.setText(t("保留路线 · 暂不可创建", "Reserved · not available"))
            self.tile.setPixmap(icon(self.icon_name if hasattr(self, "icon_name") else "flow", colors()["text_3"], 17).pixmap(17, 17))
        self.check.setVisible(self.active)

    def set_active(self, active: bool) -> None:
        self.active = active
        self._restyle()

    def mousePressEvent(self, event) -> None:
        if self.enabled and event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.route)
        super().mousePressEvent(event)


class NewAgentDialog(QDialog):
    def __init__(self, service: AppService, parent=None):
        super().__init__(parent)
        self.service = service
        self.created = None
        self.route = "web_playwright"
        self._applying_agent = False
        self._api_model_id: str | None = None
        self._syncing_models = False
        self.setWindowTitle(t("新建会话", "New session"))
        self.resize(1080, 730)
        self.setMinimumSize(920, 620)
        self._build()
        self._refresh_models()
        self._refresh_agents()
        self._refresh_web_accounts()
        self.name.textChanged.connect(lambda _t: self._validate(True))
        self.workspace.textChanged.connect(lambda _t: self._validate(True))
        self._select_route("web_playwright")

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        head = QWidget()
        head.setFixedHeight(62)
        head.setStyleSheet(f"background:{colors()['surface']};border-bottom:1px solid {colors()['line_soft']};")
        hl = QHBoxLayout(head)
        hl.setContentsMargins(20, 0, 14, 0)
        title = QLabel(t("新建会话", "New session"))
        title.setStyleSheet("font-size:15px;font-weight:700;")
        sub = QLabel(t("会话是运行主体 · Agent 只是可复用配置", "Sessions run · Agents are reusable profiles"))
        sub.setObjectName("Muted")
        hl.addWidget(title)
        hl.addWidget(sub)
        hl.addStretch(1)
        close = QPushButton("×")
        close.setObjectName("Icon")
        close.setFixedSize(28, 28)
        close.clicked.connect(self.reject)
        hl.addWidget(close)
        root.addWidget(head)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        root.addLayout(body, 1)

        left = QWidget()
        left.setFixedWidth(270)
        left.setObjectName("ModalLeft")
        left.setStyleSheet(
            f"QWidget#ModalLeft{{background:{colors()['surface']};border-right:1px solid {colors()['line_soft']};}}"
        )
        ll = QVBoxLayout(left)
        ll.setContentsMargins(14, 16, 14, 12)
        ll.setSpacing(6)
        ll.addWidget(SectionLabel(t("选择路线", "Choose a route")))
        ll.addSpacing(3)
        self.cards: dict[str, RouteCard] = {}
        specs = [
            ("pydantic_ai", t("API Agent", "API Agent"), t("任意兼容模型", "Any compatible model"), "cpu", True),
            ("web_playwright", t("Web Agent", "Web Agent"), t("浏览器会话 · 本地工具", "Browser session · local tools"), "globe", True),
            ("codex", t("Native Agent", "Native Agent"), t("Codex · ChatGPT 账号", "Codex · ChatGPT account"), "terminal", True),
            ("a2a", t("A2A Agent", "A2A Agent"), t("远程 Agent · 能力范围", "Remote agent · capability scope"), "flow", False),
        ]
        for route, title, desc, icon_name, enabled in specs:
            card = RouteCard(route, title, desc, icon_name, enabled)
            card.clicked.connect(self._select_route)
            self.cards[route] = card
            ll.addWidget(card)
        ll.addStretch(1)
        note = QLabel(
            t(
                "四条路线共用同一个 AgentAdapter 契约、消息总线、任务生命周期与监督器。切换路线不改变 Runtime。",
                "All routes share the AgentAdapter contract, message bus, task lifecycle and supervisor. Switching route never changes the runtime.",
            )
        )
        note.setWordWrap(True)
        note.setStyleSheet(f"color:{colors()['text_3']};font-size:9px;line-height:1.5;")
        ll.addWidget(note)
        body.addWidget(left)

        right = QWidget()
        right.setObjectName("ModalRight")
        right.setStyleSheet(f"QWidget#ModalRight{{background:{colors()['canvas']};}}")
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        form_host = QWidget()
        self.form = QVBoxLayout(form_host)
        self.form.setContentsMargins(28, 20, 28, 12)
        self.form.setSpacing(12)
        self.heading = QLabel(t("创建 Web 会话", "Create a Web session"))
        self.heading.setStyleSheet("font-size:20px;font-weight:700;letter-spacing:-.4px;")
        self.form.addWidget(self.heading)
        self.subheading = QLabel("")
        self.subheading.setObjectName("Muted")
        self.form.addWidget(self.subheading)

        self.agent = QComboBox()
        self.form.addWidget(Field(
            t("复用 Agent 配置", "Reusable Agent profile"), self.agent,
            t("留空则创建私有 Legacy 配置；配置决定路线、权限基线与会话快照。",
              "Leave empty for a private legacy profile; the profile owns the route, permission floor and frozen snapshot."),
        ))
        self.agent.currentIndexChanged.connect(self._apply_agent)

        self.name = QLineEdit()
        self.name.setPlaceholderText(t("例如：Web 调研", "e.g. Web research"))
        self.form.addWidget(Field(t("会话名称", "Session name"), self.name))

        self.model = QComboBox()
        # Remembering the user's real choice is what stops a Codex round-trip
        # from hijacking the API selection.
        self.model.currentIndexChanged.connect(self._remember_model)
        self.model_row = Field(t("模型", "Model"), self.model)
        self.form.addWidget(self.model_row)

        self.web_account = QComboBox()
        self.manage_web = QPushButton(t("管理…", "Manage…"))
        self.manage_web.clicked.connect(self._manage_web)
        web_row = QWidget()
        wl = QHBoxLayout(web_row)
        wl.setContentsMargins(0, 0, 0, 0)
        wl.setSpacing(6)
        wl.addWidget(self.web_account, 1)
        wl.addWidget(self.manage_web)
        self.web_row = Field(t("Web 账号", "Web account"), web_row)
        self.form.addWidget(self.web_row)

        self.env_combo = QComboBox()
        self.env_combo.addItem(t("本地电脑 · 工具在本机执行", "Local computer · tools run on this machine"), "local")
        self.env_combo.setEnabled(False)
        self.form.addWidget(Field(t("执行环境", "Execution environment"), self.env_combo))

        self.workspace = QLineEdit()
        self.workspace.setPlaceholderText(
            t("未选择（可先聊天，需要读写项目时再选择）", "Not selected (chat first; pick a folder when files/commands are needed)")
        )
        browse = QPushButton(t("浏览…", "Browse…"))
        browse.clicked.connect(self._browse)
        ws_row = QWidget()
        wsl = QHBoxLayout(ws_row)
        wsl.setContentsMargins(0, 0, 0, 0)
        wsl.setSpacing(6)
        wsl.addWidget(self.workspace, 1)
        wsl.addWidget(browse)
        self.workspace_row = Field(t("工作目录", "Workspace"), ws_row)
        self.form.addWidget(self.workspace_row)

        self.capability_warn = QLabel(
            t(
                "未选择项目文件夹：该路线可创建会话，但文件/命令任务需要先选择项目文件夹。",
                "No project folder selected: the session can be created, but file/command tasks need a folder first.",
            )
        )
        self.capability_warn.setWordWrap(True)
        self.capability_warn.setStyleSheet(f"color:{colors()['amber']};font-size:9.5px;")
        self.capability_warn.setVisible(False)
        self.form.addWidget(self.capability_warn)

        self.form.addWidget(SectionLabel(t("权限", "Permissions")))
        self.perm_read = ToggleRow("eye", t("读取项目", "Read project"), t("仅限工作目录内的文件", "Files inside the workspace only"), True)
        self.perm_write = ToggleRow("file", t("创建 / 修改文件", "Create / modify files"), t("由本地执行器审计", "Audited by the local executor"), False)
        self.perm_terminal = ToggleRow("terminal", t("执行命令 / 测试", "Run commands / tests"), t("终端命令在工作目录内执行", "Commands run inside the workspace"), False)
        self.perm_dangerous = ToggleRow("alert", t("危险命令", "Dangerous commands"), t("仍受拦截表约束", "Still blocked by the policy table"), False)
        for row in (self.perm_read, self.perm_write, self.perm_terminal, self.perm_dangerous):
            self.form.addWidget(row)
        self.allow_elevation = ToggleRow(
            "alert", t("允许本次权限提升", "Authorize permission elevation"),
            t("仅本次会话显式放宽配置基线，必须单独勾选", "Relax the profile floor for this session only; explicit opt-in"),
            False,
        )
        self.form.addWidget(self.allow_elevation)
        self.memory_scope = QComboBox()
        self.memory_scope.addItem(t("跟随配置", "Use profile default"), None)
        for value, label in (
            ("session", t("仅本会话", "This session only")),
            ("agent", t("同一配置共享", "Share across this profile")),
            ("workspace", t("同一工作目录共享", "Share across this workspace")),
            ("collaboration", t("协作内共享", "Share inside collaboration")),
        ):
            self.memory_scope.addItem(label, value)
        self.form.addWidget(Field(t("记忆共享范围", "Memory scope"), self.memory_scope))

        self.advanced_btn = QPushButton(t("高级 · 系统提示、记忆、任务预算", "Advanced · system prompt, memory, task budget"))
        self.advanced_btn.setObjectName("Ghost")
        self.advanced_btn.setStyleSheet(
            f"QPushButton{{text-align:left;color:{colors()['text_2']};border:1px dashed {colors()['line']};"
            "border-radius:7px;padding:7px 10px;font-size:10px;}"
        )
        self.advanced_btn.clicked.connect(self._toggle_advanced)
        self.form.addWidget(self.advanced_btn)
        self.advanced = QWidget()
        al = QVBoxLayout(self.advanced)
        al.setContentsMargins(0, 0, 0, 0)
        al.setSpacing(8)
        self.system_prompt = QPlainTextEdit()
        self.system_prompt.setPlaceholderText(t("可选：仅追加到本会话配置快照的指令", "Optional: append to this session's frozen profile snapshot"))
        self.system_prompt.setFixedHeight(78)
        al.addWidget(Field(t("系统提示", "System prompt"), self.system_prompt))
        self.memory = ToggleRow("brain", t("长期记忆", "Long-term memory"), t("默认按会话隔离", "Session-isolated by default"), False)
        al.addWidget(self.memory)
        self.advanced.setVisible(False)
        self.form.addWidget(self.advanced)

        self.error = QLabel("")
        self.error.setObjectName("Error")
        self.error.setWordWrap(True)
        self.form.addWidget(self.error)
        self.form.addStretch(1)
        scroll.setWidget(form_host)
        rl.addWidget(scroll, 1)

        foot = QWidget()
        foot.setFixedHeight(58)
        foot.setObjectName("ModalFooter")
        foot.setStyleSheet(
            f"QFrame#ModalFooter{{background:{colors()['surface']};border-top:1px solid {colors()['line_soft']};}}"
        )
        fl = QHBoxLayout(foot)
        fl.setContentsMargins(24, 0, 18, 0)
        summary = QLabel(t("默认只读 · 配置快照冻结 · 权限只能收紧", "Read-only by default · frozen profile snapshot · permissions tighten only"))
        summary.setStyleSheet(f"color:{colors()['text_3']};font-size:9.5px;")
        fl.addWidget(summary)
        fl.addStretch(1)
        cancel = QPushButton(t("取消", "Cancel"))
        cancel.clicked.connect(self.reject)
        fl.addWidget(cancel)
        self.create = QPushButton(t("创建会话", "Create session"))
        self.create.setObjectName("Primary")
        self.create.clicked.connect(self._save)
        fl.addWidget(self.create)
        rl.addWidget(foot)
        body.addWidget(right, 1)

    def _toggle_advanced(self) -> None:
        self.advanced.setVisible(not self.advanced.isVisible())

    def _select_route(self, route: str) -> None:
        if route == "a2a":
            self.error.setText(t("A2A 路线当前仅保留，不提供创建入口。", "A2A is reserved and cannot be created yet."))
            return
        if not self._applying_agent and self.agent.currentData() is not None:
            # Choosing a route explicitly means "do not reuse an existing
            # profile"; the profile owns the adapter boundary otherwise.
            self.agent.setCurrentIndex(0)
        self.route = route
        for key, card in self.cards.items():
            card.set_active(key == route)
        self.error.setText("")
        is_api = route == "pydantic_ai"
        is_web = route == "web_playwright"
        is_codex = route == "codex"
        self.web_row.setVisible(is_web)
        self.model_row.setVisible(not is_web and not is_codex)
        self.workspace_row.setVisible(True)
        self.heading.setText(
            t("创建 API 会话", "Create an API session") if is_api
            else t("创建 Web 会话", "Create a Web session") if is_web
            else t("创建 Native 会话", "Create a Native session")
        )
        self.subheading.setText(
            t("使用任意 OpenAI 兼容模型；工具在本地执行。", "Use any OpenAI-compatible model; tools stay local.")
            if is_api else
            t("驱动一个已登录的浏览器账号；工具仍在本机。", "Drive a browser you already signed in to; tools stay local.")
            if is_web else
            t("Codex 在绑定仓库内执行；模型由适配器锁定。", "Codex runs inside the bound repository; the model is locked by the adapter.")
        )
        self._refresh_models()
        if is_web:
            self._refresh_web_accounts()
        self._validate(False)

    def _refresh_agents(self) -> None:
        current = self.agent.currentData()
        self.agent.blockSignals(True)
        self.agent.clear()
        self.agent.addItem(t("不使用配置（创建私有 Legacy 配置）", "No profile (create a private legacy profile)"), None)
        for agent in self.service.list_agents():
            suffix = t(" · 已归档", " · archived") if agent.archived else ""
            self.agent.addItem(f"{agent.name}{suffix}", agent.id)
        idx = self.agent.findData(current)
        if idx >= 0:
            self.agent.setCurrentIndex(idx)
        self.agent.blockSignals(False)

    def _apply_agent(self, _index: int) -> None:
        agent_id = self.agent.currentData()
        if not agent_id:
            return
        agent = self.service.get_agent(str(agent_id))
        if agent is None:
            return
        self._applying_agent = True
        try:
            if agent.adapter_type == "pydantic_ai":
                self._api_model_id = agent.model_config_id
            idx = self.model.findData(agent.model_config_id)
            if idx >= 0:
                self.model.setCurrentIndex(idx)
            self.workspace.setText(agent.default_workspace or "")
            perms = dict(agent.permissions or {})
            self.perm_read.setChecked(bool(perms.get("read", True)))
            self.perm_write.setChecked(bool(perms.get("write", False)))
            self.perm_terminal.setChecked(bool(perms.get("terminal", False)))
            self.perm_dangerous.setChecked(bool(perms.get("dangerous", False)))
            self._select_route(agent.adapter_type)
            self._validate(False)
        finally:
            self._applying_agent = False

    def _fill_models(self, models) -> None:
        self._syncing_models = True
        try:
            self.model.clear()
            for model in models:
                self.model.addItem(f"{model.display_name} · {model.model_id}", model.id)
        finally:
            self._syncing_models = False

    def _remember_model(self, _index: int) -> None:
        """Track the API model the user actually picked, not a route bounce."""
        if self._syncing_models or self.route != "pydantic_ai":
            return
        model_id = self.model.currentData()
        if model_id:
            self._api_model_id = str(model_id)

    def _refresh_models(self) -> None:
        if self.route == "codex":
            # The native route's bookkeeping row must never overwrite the last
            # API selection remembered for pydantic_ai.
            cfg = self.service.ensure_codex_model()
            self._fill_models([cfg])
            self.model.setCurrentIndex(0)
        else:
            # {codex, web} placeholders are route bookkeeping, not API models;
            # listing them here is what made a "API" session claim a Web/Codex
            # model row while running the pydantic_ai adapter.
            self._fill_models(self.service.list_api_models())
            idx = self.model.findData(self._api_model_id) if self._api_model_id else -1
            if idx < 0 and self.model.count():
                idx = 0
            if idx >= 0:
                self.model.setCurrentIndex(idx)
            self._api_model_id = self.model.currentData()
        self.model.setEnabled(self.route == "pydantic_ai")

    def _refresh_web_accounts(self) -> None:
        current = self.web_account.currentData()
        self.web_account.clear()
        accounts = self.service.list_web_accounts()
        for account in accounts:
            self.web_account.addItem(f"{account.label} · {account.url}", account.id)
        if current:
            idx = self.web_account.findData(current)
            if idx >= 0:
                self.web_account.setCurrentIndex(idx)
        if not accounts:
            self.web_account.addItem(t("（暂无账号，点“管理…”新增）", "(No account yet — click Manage…)"), None)
        self._validate(False)

    def _manage_web(self) -> None:
        from agent_workbench.ui.web_account_dialog import WebAccountDialog

        WebAccountDialog(self.service, self).exec()
        self._refresh_web_accounts()

    def _browse(self) -> None:
        path = QFileDialog.getExistingDirectory(self, t("选择工作目录", "Choose workspace"), str(Path.home()))
        self.workspace.setText(path or "")
        self._validate(True)

    def _permissions(self) -> dict[str, bool]:
        return {
            "read": True,
            "write": self.perm_write.isChecked(),
            "terminal": self.perm_terminal.isChecked(),
            "dangerous": self.perm_dangerous.isChecked(),
        }

    def _validate(self, show_error: bool = False) -> bool:
        name_ok = bool(self.name.text().strip())
        workspace_ok = bool(self.workspace.text().strip())
        needs_workspace = self.perm_write.isChecked() or self.perm_terminal.isChecked()
        account_ok = self.route != "web_playwright" or self.web_account.currentData() is not None
        model_ok = self.route in ("web_playwright", "codex") or self.model.currentData() is not None
        degraded = self.route in ("web_playwright", "codex") and not workspace_ok
        self.capability_warn.setVisible(degraded)
        ok = name_ok and model_ok and account_ok and (workspace_ok or not needs_workspace)
        self.create.setEnabled(ok)
        if ok:
            self.error.setText("")
            return True
        if show_error:
            if not name_ok:
                self.error.setText(t("请填写会话名称。", "Enter a session name."))
            elif not account_ok:
                self.error.setText(t("请选择一个 Web 账号。", "Select a web account."))
            elif needs_workspace and not workspace_ok:
                self.error.setText(t("开启写入或终端权限前必须选择工作目录。", "Choose a workspace before enabling write or terminal permissions."))
            elif not model_ok:
                self.error.setText(t("请选择一个模型。", "Select a model."))
        else:
            self.error.setText("")
        return False

    def _save(self) -> None:
        if not self._validate(True):
            return
        agent_id = self.agent.currentData()
        try:
            session = self.service.create_session(
                name=self.name.text().strip(),
                model_config_id=str(self.model.currentData() or "")
                if self.route == "pydantic_ai"
                else "",
                workspace_path=self.workspace.text().strip() or None,
                system_prompt=self.system_prompt.toPlainText().strip(),
                permissions=self._permissions(),
                memory_enabled=self.memory.isChecked(),
                adapter_type=None if agent_id else self.route,
                # A Web profile still needs a concrete browser account per
                # session; the profile only owns the route (there is no
                # column for it and adding one would break DB compatibility).
                web_account_id=self.web_account.currentData()
                if self.route == "web_playwright"
                else None,
                agent_id=str(agent_id) if agent_id else None,
                memory_scope=self.memory_scope.currentData(),
                allow_permission_elevation=self.allow_elevation.isChecked(),
            )
        except Exception as exc:  # noqa: BLE001
            self.error.setText(f"{type(exc).__name__}: {exc}")
            return
        self.created = session
        self.accept()


class SettingsDialog(QDialog):
    language_changed = Signal()
    theme_changed = Signal()

    def __init__(self, service: AppService, parent=None):
        super().__init__(parent)
        self.service = service
        self.setWindowTitle(t("设置", "Settings"))
        self.resize(640, 520)
        self._build()

    def _build(self) -> None:
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 16)
        lay.setSpacing(14)
        title = QLabel(t("设置", "Settings"))
        title.setStyleSheet("font-size:20px;font-weight:700;")
        lay.addWidget(title)

        appearance = Card()
        al = QVBoxLayout(appearance)
        al.setContentsMargins(12, 10, 12, 10)
        al.setSpacing(8)
        al.addWidget(SectionLabel(t("外观", "Appearance")))
        row = QHBoxLayout()
        row.addWidget(QLabel(t("主题", "Theme")))
        self.theme = QComboBox()
        self.theme.addItem(t("跟随系统", "Follow system"), "system")
        self.theme.addItem(t("深色", "Dark"), "dark")
        self.theme.addItem(t("浅色", "Light"), "light")
        idx = self.theme.findData(ThemeManager.instance().mode)
        self.theme.setCurrentIndex(max(0, idx))
        self.theme.currentIndexChanged.connect(self._theme_changed)
        row.addWidget(self.theme, 1)
        al.addLayout(row)
        row2 = QHBoxLayout()
        row2.addWidget(QLabel(t("语言", "Language")))
        self.lang = QComboBox()
        self.lang.addItem(t("跟随系统", "Follow system"), "system")
        self.lang.addItem("简体中文", "zh")
        self.lang.addItem("English", "en")
        self.lang.setCurrentIndex(max(0, self.lang.findData(language() if language() in ("zh", "en") else "system")))
        self.lang.currentIndexChanged.connect(self._language_changed)
        row2.addWidget(self.lang, 1)
        al.addLayout(row2)
        lay.addWidget(appearance)

        connections = Card()
        cl = QVBoxLayout(connections)
        cl.setContentsMargins(12, 10, 12, 10)
        cl.setSpacing(7)
        cl.addWidget(SectionLabel(t("连接", "Connections")))
        for label, handler in (
            (t("模型管理", "Models"), self._models),
            (t("Web 账号", "Web accounts"), self._web),
            (t("Codex 账号", "Codex account"), self._codex),
        ):
            btn = QPushButton(label)
            btn.setStyleSheet("text-align:left;")
            btn.clicked.connect(handler)
            cl.addWidget(btn)
        lay.addWidget(connections)

        memory = Card()
        ml = QVBoxLayout(memory)
        ml.setContentsMargins(12, 10, 12, 10)
        ml.setSpacing(9)
        ml.addWidget(SectionLabel(t("记忆与权限", "Memory & permissions")))
        self.memory_section = MemorySettingsSection(self.service, memory)
        ml.addWidget(self.memory_section)
        lay.addWidget(memory)

        runtime = Card()
        rl = QVBoxLayout(runtime)
        rl.setContentsMargins(12, 10, 12, 10)
        rl.addWidget(SectionLabel(t("运行时", "Runtime")))
        info = QLabel(t("本地 Runtime · 数据库、Adapter、权限策略保持不变", "Local runtime · database, adapters and permission policy unchanged"))
        info.setObjectName("Muted")
        info.setWordWrap(True)
        rl.addWidget(info)
        lay.addWidget(runtime)
        lay.addStretch(1)
        footer = QHBoxLayout()
        footer.addStretch(1)
        close = QPushButton(t("关闭", "Close"))
        close.setObjectName("Primary")
        close.clicked.connect(self.accept)
        footer.addWidget(close)
        lay.addLayout(footer)

    def _theme_changed(self) -> None:
        ThemeManager.instance().set_mode(str(self.theme.currentData()))
        self.theme_changed.emit()
        self.accept()

    def _language_changed(self) -> None:
        set_language(str(self.lang.currentData()))
        self.language_changed.emit()
        self.accept()

    def _models(self) -> None:
        from agent_workbench.ui.dialogs import ModelManagerDialog

        ModelManagerDialog(self.service, self).exec()

    def _web(self) -> None:
        from agent_workbench.ui.web_account_dialog import WebAccountDialog

        WebAccountDialog(self.service, self).exec()

    def _codex(self) -> None:
        from agent_workbench.ui.codex_account_dialog import CodexAccountDialog

        CodexAccountDialog(self).exec()


class CommandPalette(QDialog):
    def __init__(self, actions: list[tuple[str, str, Callable[[], None]]], parent=None):
        super().__init__(parent)
        self.setWindowFlags(Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.actions = actions
        self.setFixedWidth(560)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        frame = QFrame()
        frame.setStyleSheet(
            f"background:{colors()['surface_2']};border:1px solid {colors()['line']};border-radius:12px;"
        )
        outer.addWidget(frame)
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(10, 10, 10, 8)
        lay.setSpacing(7)
        self.search = QLineEdit()
        self.search.setPlaceholderText(t("搜索命令、会话、Agent 配置…", "Search commands, sessions, agent profiles…"))
        self.search.setStyleSheet("font-size:13px;padding:9px 10px;")
        lay.addWidget(self.search)
        self.list = QListWidget()
        self.list.setStyleSheet("background:transparent;border:none;")
        self.list.setFixedHeight(320)
        lay.addWidget(self.list)
        self.search.textChanged.connect(self._filter)
        self.search.returnPressed.connect(self._activate)
        self.list.itemActivated.connect(lambda _i: self._activate())
        self._filter("")

    def _filter(self, text: str) -> None:
        needle = text.strip().lower()
        self.list.clear()
        for title, subtitle, callback in self.actions:
            hay = f"{title} {subtitle}".lower()
            if needle and needle not in hay:
                continue
            item = QListWidgetItem(f"{title}    {subtitle}")
            item.setData(Qt.ItemDataRole.UserRole, callback)
            self.list.addItem(item)
        if self.list.count():
            self.list.setCurrentRow(0)

    def _activate(self) -> None:
        item = self.list.currentItem()
        if item is None:
            return
        callback = item.data(Qt.ItemDataRole.UserRole)
        self.accept()
        if callable(callback):
            callback()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        parent = self.parentWidget()
        if parent is not None:
            geo = parent.window().geometry()
            self.move(geo.center().x() - self.width() // 2, geo.top() + 110)
        self.search.setFocus()


class ConnectDialog(QDialog):
    def __init__(self, source_name: str, target_name: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(t("创建连接", "Create connection"))
        self.resize(440, 320)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 14)
        lay.setSpacing(10)
        title = QLabel(t("创建连接", "Create connection"))
        title.setStyleSheet("font-size:16px;font-weight:700;")
        lay.addWidget(title)
        lay.addWidget(QLabel(f"{source_name}  →  {target_name}"))
        self.mode = QComboBox()
        self.mode.addItem(t("中继（Relay）", "Relay"), "relay")
        self.mode.addItem(t("主动协作（Active）", "Active"), "active")
        lay.addWidget(Field(t("协作模式", "Mode"), self.mode))
        self.direction = QComboBox()
        self.direction.addItem(t("单向", "One way"), "one_way")
        self.direction.addItem(t("双向", "Two way"), "two_way")
        lay.addWidget(Field(t("方向", "Direction"), self.direction))
        self.task = QPlainTextEdit()
        self.task.setPlaceholderText(t("初始任务 / 触发说明", "Initial task / trigger"))
        self.task.setFixedHeight(62)
        lay.addWidget(Field(t("初始任务", "Initial task"), self.task))
        footer = QHBoxLayout()
        footer.addStretch(1)
        cancel = QPushButton(t("取消", "Cancel"))
        cancel.clicked.connect(self.reject)
        footer.addWidget(cancel)
        ok = QPushButton(t("创建", "Create"))
        ok.setObjectName("Primary")
        ok.clicked.connect(self.accept)
        footer.addWidget(ok)
        lay.addLayout(footer)

    def values(self) -> tuple[str, str, str]:
        return (
            str(self.mode.currentData()),
            str(self.direction.currentData()),
            self.task.toPlainText().strip(),
        )
