from __future__ import annotations

import asyncio
import html
import logging
import time
from pathlib import Path
from typing import Any
from PySide6.QtCore import QSettings
from datetime import datetime

from PySide6.QtCore import QEvent, QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QCloseEvent, QColor, QFont, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QStyle,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from agent_workbench.application.service import AppService
from agent_workbench.runtime.events import RuntimeEvent
from agent_workbench.ui.bridge import UiBridge
from agent_workbench.ui.components import (
    AgentListDelegate,
    ChatView,
    Composer,
    Dot,
    IconButton,
    PEER_SIGNAL_EVENTS,
    PeerStatusPill,
    Pill,
    RunInspector,
    SectionLabel,
)
from agent_workbench.ui.design import ThemeManager, colors, connect_theme, theme_bus
from agent_workbench.ui.dialogs_v2 import CommandPalette, NewAgentDialog
from agent_workbench.ui.agent_config_dialog import AgentConfigDialog
from agent_workbench.ui.execution_status_bar import FloatingExecutionStatusBar
from agent_workbench.ui.i18n import status_text, t
from agent_workbench.ui.icons import icon


class RailButton(QPushButton):
    def __init__(self, icon_name: str, tooltip: str, parent=None):
        super().__init__(parent)
        self.icon_name = icon_name
        self.setObjectName("RailButton")
        self.setCheckable(True)
        self.setToolTip(tooltip)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setIconSize(QSize(18, 18))
        connect_theme(self, self.refresh)
        self.refresh()

    def refresh(self) -> None:
        tint = colors()["lime"] if self.isChecked() else colors()["text_3"]
        self.setIcon(icon(self.icon_name, tint, 18))


class TopBar(QWidget):
    new_agent = Signal()
    palette_requested = Signal()
    inspector_toggled = Signal()
    sidebar_toggled = Signal()
    theme_toggled = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("TopBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(56)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 0, 14, 0)
        lay.setSpacing(8)
        self.crumb = QLabel("Workspace")
        self.crumb.setStyleSheet(f"color:{colors()['text']};font-size:11.5px;font-weight:600;")
        lay.addWidget(self.crumb)
        self.crumb_sub = QLabel("")
        self.crumb_sub.setMaximumWidth(240)
        self.crumb_sub.setStyleSheet(f"color:{colors()['text_3']};font-size:10.5px;")
        lay.addWidget(self.crumb_sub)
        lay.addSpacing(8)
        self.search = QPushButton(t("搜索会话、任务、命令", "Search sessions, tasks, commands"))
        self.search.setIcon(icon("search", colors()["text_3"], 14))
        self.search.setStyleSheet(
            f"QPushButton{{text-align:left;color:{colors()['text_3']};background:{colors()['surface_2']};"
            f"border:1px solid {colors()['line_soft']};border-radius:7px;padding:0 9px;font-size:10px;min-height:30px;}}"
            f"QPushButton:hover{{border-color:{colors()['line']};}}"
        )
        self.search.setMinimumWidth(160)
        self.search.setMaximumWidth(300)
        self.search.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.search.clicked.connect(self.palette_requested)
        lay.addWidget(self.search)
        lay.addStretch(1)
        self.running = Pill(t("0 运行中", "0 running"), "live")
        lay.addWidget(self.running)
        self.local = QLabel(t("本地", "Local"))
        self.local.setStyleSheet(
            f"color:{colors()['text_2']};border:1px solid {colors()['line']};border-radius:999px;padding:4px 9px;font-size:9.5px;"
        )
        lay.addWidget(self.local)
        self.sidebar_btn = IconButton("sidebar", 30, t("折叠 / 展开侧栏", "Collapse / expand sidebar"))
        self.sidebar_btn.clicked.connect(self.sidebar_toggled)
        lay.addWidget(self.sidebar_btn)
        self.inspector_btn = IconButton("panel", 30, t("切换 Inspector", "Toggle inspector"))
        self.inspector_btn.clicked.connect(self.inspector_toggled)
        lay.addWidget(self.inspector_btn)
        self.theme_btn = IconButton("sun" if ThemeManager.instance().resolved_mode() == "dark" else "moon", 30, t("切换主题", "Toggle theme"))
        self.theme_btn.clicked.connect(self.theme_toggled)
        lay.addWidget(self.theme_btn)
        self.new_btn = QPushButton(t("新建会话", "New session"))
        self.new_btn.setObjectName("Primary")
        self.new_btn.setIcon(icon("plus", colors()["primary_fg"], 14))
        self.new_btn.clicked.connect(self.new_agent)
        lay.addWidget(self.new_btn)

    def set_breadcrumb(self, page: str, detail: str = "") -> None:
        self.crumb.setText(page)
        self.crumb_sub.setText(f"  ›  {detail}" if detail else "")


class WorkbenchPage(QWidget):
    def __init__(self, bridge=None, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.thread_head = QWidget()
        self.thread_head.setFixedHeight(42)
        self.thread_head.setStyleSheet(f"border-bottom:1px solid {colors()['line_soft']};")
        hl = QHBoxLayout(self.thread_head)
        hl.setContentsMargins(24, 0, 24, 0)
        self.thread_title = QLabel(t("未选择会话", "No session selected"))
        self.thread_title.setStyleSheet("font-size:11.5px;font-weight:600;")
        self.thread_meta = QLabel("")
        self.thread_meta.setStyleSheet(f"color:{colors()['text_3']};font-size:9.5px;")
        hl.addWidget(self.thread_title)
        hl.addWidget(self.thread_meta)
        hl.addStretch(1)
        self.peer = PeerStatusPill()
        hl.addWidget(self.peer)
        self.conn = Pill(t("连接 · 按需", "Link · on demand"), "idle")
        hl.addWidget(self.conn)
        self.subs = Pill(t("订阅 · 未订阅", "Subs · none"), "idle")
        hl.addWidget(self.subs)
        self.live = Pill(t("未连接", "Offline"), "idle")
        hl.addWidget(self.live)
        lay.addWidget(self.thread_head)
        self.chat = ChatView()
        lay.addWidget(self.chat, 1)
        self.status_bar = FloatingExecutionStatusBar(bridge, self)
        self.status_bar.set_maximum_width(920)
        status_row = QHBoxLayout()
        status_row.setContentsMargins(24, 2, 24, 0)
        status_row.addStretch(1)
        status_row.addWidget(self.status_bar, 20)
        status_row.addStretch(1)
        lay.addLayout(status_row)
        self.composer_wrap = QWidget()
        cl = QVBoxLayout(self.composer_wrap)
        cl.setContentsMargins(24, 2, 24, 10)
        cl.setSpacing(4)
        self.composer = Composer()
        self.composer.setMaximumWidth(920)
        composer_row = QHBoxLayout()
        composer_row.setContentsMargins(0, 0, 0, 0)
        composer_row.addStretch(1)
        composer_row.addWidget(self.composer, 20)
        composer_row.addStretch(1)
        cl.addLayout(composer_row)
        hint = QLabel(t("Enter 发送 · Shift+Enter 换行 · 本地工具在绑定工作目录内执行", "Enter to send · Shift+Enter for a new line · tools run inside the workspace"))
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hint.setStyleSheet(f"color:{colors()['text_3']};font-size:9px;")
        cl.addWidget(hint)
        lay.addWidget(self.composer_wrap)


class MainWindowV2(QMainWindow):
    quit_requested = Signal()

    def __init__(self, service: AppService, bridge: UiBridge, on_replace=None):
        super().__init__()
        self._on_replace = on_replace
        self.service = service
        self.bridge = bridge
        self.setWindowTitle("AgentWorkbench")
        self.resize(1440, 900)
        self.setMinimumSize(1120, 720)
        self._current_session_id: str | None = None
        self._stream_text = ""
        self._session_windows: dict[str, object] = {}
        self._tray_hint_shown = False
        self._really_quit = False
        self._busy = False
        self._filter = "all"
        self._workspace_required_at: dict[str, float] = {}
        self._sidebar_pref = True
        self._inspector_pref = False
        self._build()
        self.bridge.event_received.connect(self._on_event)
        self.refresh_sessions()
        self._install_shortcuts()

    # ---- shell ----------------------------------------------------------
    def _build(self) -> None:
        root = QWidget()
        root.setObjectName("AppRoot")
        root.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        outer = QHBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.rail = self._build_rail()
        outer.addWidget(self.rail)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setChildrenCollapsible(False)
        self.sidebar = self._build_sidebar()
        self.splitter.addWidget(self.sidebar)

        self.content = QWidget()
        cl = QVBoxLayout(self.content)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        self.topbar = TopBar()
        self.topbar.new_agent.connect(self._new_agent)
        self.topbar.palette_requested.connect(self._open_palette)
        self.topbar.inspector_toggled.connect(self._toggle_inspector)
        self.topbar.sidebar_toggled.connect(self._toggle_sidebar)
        self.topbar.theme_toggled.connect(self._toggle_theme)
        cl.addWidget(self.topbar)
        self.stack = QStackedWidget()
        self.workbench = WorkbenchPage(self.bridge)
        self.workbench.composer.submitted.connect(self._send)
        self.workbench.composer.bind_stop(self.bridge, self.service.stop_session)
        self.workbench.composer.project_clicked.connect(self._on_project_clicked)
        self.workbench.composer.workspace_chosen.connect(self._on_workspace_chosen)
        self.workbench.composer.permission_action.connect(self._on_permission_action)
        self.workbench.composer.memory_grant_requested.connect(self._on_memory_grant_requested)
        self.workbench.composer.memory_center_requested.connect(self._open_memory_center_for_session)
        self.workbench.composer.memory_settings_requested.connect(self._settings)
        self.workbench.composer.memory_inherit_requested.connect(self._on_memory_inherit_requested)
        self.workbench.status_bar.open_details_requested.connect(self._open_inspector_from_status_bar)
        self.workbench.chat.error_action_requested.connect(self._on_error_action)
        self.workbench.chat.continue_requested.connect(self._on_bubble_continue)
        self.stack.addWidget(self.workbench)
        from agent_workbench.ui.topology_v2 import TopologyPage

        self.topology = TopologyPage(self.service, self)
        self.topology.memory_space_requested.connect(self.open_memory_center)
        self.stack.addWidget(self.topology)
        from agent_workbench.ui.pages_v2 import TasksPage, SupervisionPage, MemoryPage, SettingsPage

        self.tasks_page = TasksPage(self.service, self)
        self.stack.addWidget(self.tasks_page)
        self.supervision_page = SupervisionPage(self.service, self)
        self.stack.addWidget(self.supervision_page)
        self.memory_page = MemoryPage(self.service, self)
        self.stack.addWidget(self.memory_page)
        self.settings_page = SettingsPage(self.service, self)
        self.stack.addWidget(self.settings_page)
        cl.addWidget(self.stack, 1)
        self.splitter.addWidget(self.content)

        self.inspector = RunInspector()
        self.inspector.setVisible(False)
        self.inspector.close_btn.clicked.connect(self._toggle_inspector)
        self.inspector.pause.clicked.connect(self._pause_task)
        self.inspector.stop.clicked.connect(self._stop)
        self.splitter.addWidget(self.inspector)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setStretchFactor(2, 0)
        self.splitter.setSizes([292, 1000, 320])
        self.splitter.splitterMoved.connect(lambda _p, _i: self._save_layout())
        outer.addWidget(self.splitter, 1)
        self.setCentralWidget(root)

        self.status_label = QLabel(t("就绪", "Ready"))
        self.status_label.setStyleSheet(f"color:{colors()['text_3']};font-size:9.5px;")
        self.statusBar().addWidget(self.status_label, 1)
        self.statusBar().setFixedHeight(22)
        self._build_tray()
        self._restore_layout()
        self._select_page(0)

    def _build_rail(self) -> QWidget:
        rail = QWidget()
        rail.setObjectName("Rail")
        rail.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        rail.setFixedWidth(64)
        lay = QVBoxLayout(rail)
        lay.setContentsMargins(0, 14, 0, 12)
        lay.setSpacing(7)
        lay.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        brand = QLabel("A")
        brand.setFixedSize(32, 32)
        brand.setAlignment(Qt.AlignmentFlag.AlignCenter)
        brand.setStyleSheet(
            f"background:{colors()['lime']};color:{colors()['primary_fg']};border-radius:9px;"
            "font-size:16px;font-weight:800;"
        )
        lay.addWidget(brand, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addSpacing(8)
        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        self.nav_buttons: list[RailButton] = []
        specs = [
            ("grid", t("工作台", "Workbench")),
            ("flow", t("拓扑", "Topology")),
            ("task", t("任务", "Tasks")),
            ("shield", t("监督", "Supervision")),
            ("brain", t("记忆中心", "Memory Center")),
        ]
        for index, (icon_name, tip) in enumerate(specs):
            btn = RailButton(icon_name, tip)
            btn.clicked.connect(lambda _c=False, i=index: self._select_page(i))
            self.nav_group.addButton(btn)
            self.nav_buttons.append(btn)
            lay.addWidget(btn, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addStretch(1)
        self.settings_btn = RailButton("settings", t("设置", "Settings"))
        self.settings_btn.clicked.connect(lambda: self._select_page(5))
        lay.addWidget(self.settings_btn, 0, Qt.AlignmentFlag.AlignHCenter)
        avatar = QLabel("AW")
        avatar.setFixedSize(30, 30)
        avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        avatar.setStyleSheet(
            f"background:{colors()['surface_3']};color:{colors()['text_2']};border-radius:15px;font-size:9px;font-weight:700;"
        )
        lay.addWidget(avatar, 0, Qt.AlignmentFlag.AlignHCenter)
        return rail

    def _build_sidebar(self) -> QWidget:
        side = QWidget()
        side.setObjectName("Sidebar")
        side.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        side.setMinimumWidth(236)
        side.setMaximumWidth(420)
        lay = QVBoxLayout(side)
        lay.setContentsMargins(12, 14, 12, 10)
        lay.setSpacing(8)
        head = QHBoxLayout()
        title = QLabel(t("会话", "Sessions"))
        title.setObjectName("Brand")
        self.session_count = QLabel("0")
        self.session_count.setStyleSheet(
            f"color:{colors()['text_3']};background:{colors()['surface_2']};border-radius:8px;padding:1px 6px;font-size:9px;"
        )
        head.addWidget(title)
        head.addWidget(self.session_count)
        head.addStretch(1)
        self.config_btn = QPushButton(t("配置库", "Profiles"))
        self.config_btn.setObjectName("Ghost")
        self.config_btn.setStyleSheet(
            f"QPushButton{{color:{colors()['text_2']};border:1px solid {colors()['line']};"
            "border-radius:6px;padding:2px 7px;font-size:9px;}}"
        )
        self.config_btn.clicked.connect(self._open_agent_config)
        head.addWidget(self.config_btn)
        lay.addLayout(head)
        self.search = QLineEdit()
        self.search.setPlaceholderText(t("搜索会话、任务、消息", "Search sessions, tasks, messages"))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter_sessions)
        lay.addWidget(self.search)
        filters = QHBoxLayout()
        filters.setSpacing(4)
        self.filter_group = QButtonGroup(self)
        self.filter_group.setExclusive(True)
        self.filter_buttons: dict[str, QPushButton] = {}
        for key, label in (("all", t("全部", "All")), ("running", t("运行中", "Running")), ("attention", t("需关注", "Attention"))):
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setStyleSheet(
                f"QPushButton{{border:none;background:transparent;color:{colors()['text_3']};font-size:10px;padding:3px 7px;border-radius:5px;}}"
                f"QPushButton:checked{{background:{colors()['surface_3']};color:{colors()['text']};}}"
            )
            btn.clicked.connect(lambda _c=False, k=key: self._set_filter(k))
            self.filter_group.addButton(btn)
            self.filter_buttons[key] = btn
            filters.addWidget(btn)
        filters.addStretch(1)
        lay.addLayout(filters)
        self.session_list = QListWidget()
        self.session_list.setItemDelegate(AgentListDelegate())
        self.session_list.setUniformItemSizes(True)
        self.session_list.setSpacing(0)
        self.session_list.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self.session_list.currentItemChanged.connect(self._select_session)
        self.session_list.itemDoubleClicked.connect(self._open_item_window)
        self.session_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.session_list.customContextMenuRequested.connect(self._session_menu)
        lay.addWidget(self.session_list, 1)
        self.sidebar_footer = QLabel(t("本地 Runtime · 源码运行", "Local runtime · source build"))
        self.sidebar_footer.setStyleSheet(f"color:{colors()['text_3']};font-size:9px;")
        lay.addWidget(self.sidebar_footer)
        self.filter_buttons["all"].setChecked(True)
        return side

    def _build_tray(self) -> None:
        icon_ = QApplication.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon)
        self.setWindowIcon(icon_)
        self.tray = QSystemTrayIcon(icon_, self)
        menu = QMenu()
        show = menu.addAction(t("显示主窗口", "Show window"))
        show.triggered.connect(self._show_from_tray)
        menu.addSeparator()
        quit_action = menu.addAction(t("退出", "Quit"))
        quit_action.triggered.connect(self._quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._tray_activated)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()

    def _install_shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl+K"), self, activated=self._open_palette)
        QShortcut(QKeySequence("Ctrl+Shift+N"), self, activated=self._new_agent)
        QShortcut(QKeySequence("Ctrl+Shift+I"), self, activated=self._toggle_inspector)
        for i in range(5):
            QShortcut(QKeySequence(f"Ctrl+{i + 1}"), self, activated=lambda idx=i: self._select_page(idx))

    def _select_page(self, index: int) -> None:
        if index < 0 or index >= self.stack.count():
            return
        self.stack.setCurrentIndex(index)
        for i, btn in enumerate(self.nav_buttons):
            btn.setChecked(i == index)
            btn.refresh()
        self.settings_btn.setChecked(index == 5)
        self.settings_btn.refresh()
        labels = [
            (t("工作台", "Workbench"), ""),
            (t("拓扑", "Topology"), t("多会话协作", "Multi-session collaboration")),
            (t("任务", "Tasks"), t("Task / Turn / Delivery", "Task / Turn / Delivery")),
            (t("监督", "Supervision"), t("Supervisor", "Supervisor")),
            (t("记忆中心", "Memory Center"), t("空间、条目、授权与审计", "Spaces, entries, grants and audit")),
            (t("设置", "Settings"), t("外观、连接与本地 Runtime", "Appearance, connections and runtime")),
        ]
        title, detail = labels[index] if index < len(labels) else ("", "")
        if index == 0 and self._current_session_id:
            session = self.service.get_session(self._current_session_id)
            detail = session.name if session else ""
        self.topbar.set_breadcrumb(title, detail)
        show_sidebar = index == 0 and self._sidebar_pref
        self.sidebar.setVisible(show_sidebar)
        if index != 0:
            self.inspector.setVisible(False)
        else:
            self.inspector.setVisible(self._inspector_pref)
        if index == 1:
            self.topology.refresh()
        elif index == 2:
            self.tasks_page.refresh()
        elif index == 3:
            self.supervision_page.refresh()
        elif index == 4:
            self.memory_page.refresh()
        elif index == 5:
            self.settings_page.refresh()

    # ---- data -----------------------------------------------------------
    def refresh_sessions(self) -> None:
        current = self._current_session_id
        self.session_list.blockSignals(True)
        self.session_list.clear()
        sessions = self.service.list_sessions()
        for session in sessions:
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, session)
            task = self._task_for(session.id)
            progress = 0
            task_text = status_text(session.status)
            if task is not None:
                task_text = task.title
                p = task.progress or {}
                progress = int(p.get("percent", 0) or 0)
                if not progress and p.get("step") and p.get("steps"):
                    progress = int(int(p["step"]) / max(1, int(p["steps"])) * 100)
            item.setData(Qt.ItemDataRole.UserRole + 1, task_text)
            item.setData(Qt.ItemDataRole.UserRole + 2, progress)
            item.setToolTip(f"{session.name}\n{session.workspace_path or '—'}\n{session.model_display_name}")
            self.session_list.addItem(item)
            if session.id == current:
                self.session_list.setCurrentItem(item)
        self.session_list.blockSignals(False)
        self.session_count.setText(str(len(sessions)))
        self._update_running_count()
        self._filter_sessions(self.search.text())
        if self._current_session_id is None and self.session_list.count():
            preferred = 0
            for index, session in enumerate(sessions):
                if session.status in ("running", "tool", "queued"):
                    preferred = index
                    break
            item = self.session_list.item(preferred)
            if item is not None and not item.isHidden():
                self.session_list.setCurrentItem(item)
        elif self._current_session_id:
            self._select_session(self.session_list.currentItem(), None)

    def _task_for(self, session_id: str):
        tasks = self.service.list_tasks(session_id=session_id)
        return tasks[0] if tasks else None

    def _update_running_count(self) -> None:
        sessions = self.service.list_sessions()
        running = sum(1 for s in sessions if s.status in ("running", "tool", "queued"))
        label = t(f"{running} 运行中", f"{running} running")
        self.topbar.running.setText(label)
        self.topbar.running.set_tone("live" if running else "idle", label)

    def _set_filter(self, key: str) -> None:
        self._filter = key
        self.filter_buttons[key].setChecked(True)
        self._filter_sessions(self.search.text())

    def _filter_sessions(self, text: str) -> None:
        needle = (text or "").strip().lower()
        for index in range(self.session_list.count()):
            item = self.session_list.item(index)
            session = item.data(Qt.ItemDataRole.UserRole)
            if session is None:
                continue
            hay = f"{session.name} {session.status} {session.model_display_name}".lower()
            hide = bool(needle) and needle not in hay
            if self._filter == "running":
                hide = hide or session.status not in ("running", "tool", "queued")
            elif self._filter == "attention":
                hide = hide or session.status not in ("failed", "paused")
            item.setHidden(hide)

    def _select_session(self, current: QListWidgetItem | None, previous) -> None:
        if current is None:
            return
        session = current.data(Qt.ItemDataRole.UserRole)
        if session is None:
            return
        if session.id != self._current_session_id:
            self.workbench.chat.scroll_bottom()
        self._current_session_id = session.id
        self._stream_text = ""
        self._load_chat()
        self._load_context(session)
        self._set_busy(session.status in ("running", "tool", "queued"))
        self.topbar.set_breadcrumb(t("工作台", "Workbench"), session.name)

    def _load_chat(self) -> None:
        if not self._current_session_id:
            return
        messages = self.service.messages(self._current_session_id)
        tools = self.service.tool_calls(self._current_session_id)
        self.workbench.chat.set_data(messages, tools, self._stream_text)
        self._restore_latest_error()

    def _restore_latest_error(self) -> None:
        sid = self._current_session_id
        if not sid:
            return
        getter = getattr(self.service, "latest_turn_error", None)
        if not callable(getter):
            logging.debug("service.latest_turn_error unavailable; skipping error card restore")
            return
        try:
            latest = getter(sid)
        except Exception:  # noqa: BLE001
            logging.debug("latest_turn_error lookup failed", exc_info=True)
            return
        if not isinstance(latest, dict):
            return
        payload = latest.get("payload")
        if not isinstance(payload, dict):
            payload = dict(latest)
        self.workbench.chat.add_error_card(payload)

    def _load_context(self, session) -> None:
        task = self._task_for(session.id)
        budget = self.service.task_budget(task.id) if task else None
        self.workbench.thread_title.setText(session.name)
        self.workbench.thread_meta.setText(f"· {session.model_display_name} · {session.adapter_type}")
        tone = {"running": "live", "tool": "live", "failed": "error", "paused": "warning"}.get(session.status, "idle")
        self.workbench.live.set_tone(tone, status_text(session.status))
        channel = {
            "connected": t("连接 · 已连接", "Link · connected"),
            "connecting": t("连接 · 连接中", "Link · connecting"),
            "reconnecting": t("连接 · 重连中", "Link · reconnecting"),
            "disconnected": t("连接 · 断开", "Link · disconnected"),
            "auth_expired": t("连接 · 授权过期", "Link · auth expired"),
            "auth_missing": t("连接 · 缺少凭据", "Link · no credential"),
            "unknown": t("连接 · 未探测", "Link · unknown"),
        }.get(session.connection_state, t("连接 · 未探测", "Link · unknown"))
        self.workbench.conn.set_tone(
            "error" if session.connection_state in ("disconnected", "auth_expired", "auth_missing") else "idle",
            channel,
        )
        self._refresh_subscription_status(session.id)
        self._refresh_peer_status(session.id)
        grants = self.service.session_permission_grants(session.id)
        self.workbench.composer.set_context(
            session.model_display_name, session.workspace_path or "", session.permissions or {}
        )
        self.workbench.composer.set_project_context(
            session.workspace_path or "", session.permissions or {}, grants
        )
        self.workbench.composer.set_memory_context(**self._memory_context_for(session))
        self.inspector.set_session(session, grants)
        self.inspector.set_task(task, budget)
        self.workbench.status_bar.set_session(session)

    def _refresh_subscription_status(self, session_id: str | None = None) -> None:
        sid = session_id or self._current_session_id
        if not sid:
            self.workbench.subs.set_tone("idle", t("订阅 · 未订阅", "Subs · none"))
            return
        try:
            status = self.service.subscription_status(sid)
        except Exception:
            status = {"state": "not_subscribed"}
        state = str(status.get("state") or "not_subscribed")
        if state == "watching":
            label = t(f"订阅 · 监听 {status.get('watching', 0)}", f"Subs · watching {status.get('watching', 0)}")
            tone = "live"
        elif state == "blocked":
            label = t(f"订阅 · 阻断 {status.get('blocked', 0)}", f"Subs · blocked {status.get('blocked', 0)}")
            tone = "error"
        elif state == "paused":
            label = t("订阅 · 暂停", "Subs · paused")
            tone = "warning"
        else:
            label = t("订阅 · 未订阅", "Subs · none")
            tone = "idle"
        self.workbench.subs.set_tone(tone, label)
        reasons = status.get("reasons") or []
        self.workbench.subs.setToolTip("\n".join(str(r) for r in reasons) if reasons else "")

    def _refresh_peer_status(self, session_id: str | None = None) -> None:
        sid = session_id or self._current_session_id
        if not sid:
            self.workbench.peer.set_signals([])
            return
        try:
            signals = self.service.peer_signals(sid)
        except Exception:
            signals = []
        self.workbench.peer.set_signals(signals)

    def _toggle_sidebar(self) -> None:
        self._sidebar_pref = not self.sidebar.isVisible()
        self.sidebar.setVisible(self._sidebar_pref)
        self._save_layout()

    def _save_layout(self) -> None:
        settings = QSettings("AgentWorkbench", "AgentWorkbench")
        if self.stack.currentIndex() == 0:
            settings.setValue("ui/layout/splitter", self.splitter.saveState())
        settings.setValue("ui/layout/sidebar", self._sidebar_pref)
        settings.setValue("ui/layout/inspector", self._inspector_pref)

    def _restore_layout(self) -> None:
        settings = QSettings("AgentWorkbench", "AgentWorkbench")
        state = settings.value("ui/layout/splitter")
        if state is not None:
            self.splitter.restoreState(state)
        sidebar_visible = settings.value("ui/layout/sidebar", True, type=bool)
        inspector_visible = settings.value("ui/layout/inspector", False, type=bool)
        self._sidebar_pref = bool(sidebar_visible)
        self._inspector_pref = bool(inspector_visible)
        self.sidebar.setVisible(self._sidebar_pref)
        self.inspector.setVisible(self._inspector_pref)

    def _toggle_inspector(self) -> None:
        visible = not self.inspector.isVisible()
        self._inspector_pref = visible
        self.inspector.setVisible(visible)
        if visible:
            self.splitter.setSizes([self.sidebar.width(), max(600, self.content.width() - 320), 320])
        else:
            self.splitter.setSizes([self.sidebar.width(), max(800, self.content.width()), 0])
        self._save_layout()

    def _open_inspector_from_status_bar(self, session_id: str) -> None:
        session = self.service.get_session(session_id)
        if session is not None:
            self.inspector.set_session(session, self.service.session_permission_grants(session_id))
        self._inspector_pref = True
        self.inspector.setVisible(True)
        self.splitter.setSizes([self.sidebar.width(), max(600, self.content.width() - 320), 320])

    def _toggle_theme(self) -> None:
        manager = ThemeManager.instance()
        new_mode = "light" if manager.resolved_mode() == "dark" else "dark"
        manager.set_mode(new_mode)
        # Inline colors are part of the component contracts. Rebuild the shell
        # against the new token set instead of trying to recolor hundreds of
        # already-constructed labels in place.
        QTimer.singleShot(0, self._rebuild_for_theme)

    def _rebuild_for_theme(self) -> None:
        page = self.stack.currentIndex()
        session_id = self._current_session_id
        geometry = self.geometry()
        focus_ids = list(self._session_windows.keys())
        self._save_layout()
        for window in list(self._session_windows.values()):
            try:
                window.close()
            except Exception:
                pass
        self._session_windows.clear()
        try:
            self.bridge.event_received.disconnect(self._on_event)
        except Exception:
            pass
        new = MainWindowV2(self.service, self.bridge, on_replace=self._on_replace)
        if self._on_replace is not None:
            self._on_replace(new)
        else:
            new.quit_requested.connect(self.quit_requested)
        new.setGeometry(geometry)
        new.show()
        if session_id:
            for i in range(new.session_list.count()):
                item = new.session_list.item(i)
                data = item.data(Qt.ItemDataRole.UserRole)
                if data and data.id == session_id:
                    new.session_list.setCurrentItem(item)
                    break
        new._select_page(page)
        for sid in focus_ids:
            try:
                new._open_session_window(sid)
            except Exception:
                pass
        self.tray.hide()
        self.hide()
        if self._on_replace is not None:
            self.deleteLater()

    # ---- actions --------------------------------------------------------
    def _new_agent(self) -> None:
        dialog = NewAgentDialog(self.service, self)
        if dialog.exec() and dialog.created is not None:
            self.refresh_sessions()
            for i in range(self.session_list.count()):
                item = self.session_list.item(i)
                session = item.data(Qt.ItemDataRole.UserRole)
                if session and session.id == dialog.created.id:
                    self.session_list.setCurrentItem(item)
                    break
            self._select_page(0)

    def _open_agent_config(self) -> None:
        dialog = AgentConfigDialog(self.service, self)
        dialog.exec()
        self.refresh_sessions()

    def _open_palette(self) -> None:
        actions: list[tuple[str, str, object]] = [
            (t("新建会话", "New session"), "Ctrl+Shift+N", self._new_agent),
            (t("Agent 配置库", "Agent profiles"), "", self._open_agent_config),
            (t("工作台", "Workbench"), "Ctrl+1", lambda: self._select_page(0)),
            (t("拓扑", "Topology"), "Ctrl+2", lambda: self._select_page(1)),
            (t("任务", "Tasks"), "Ctrl+3", lambda: self._select_page(2)),
            (t("监督", "Supervision"), "Ctrl+4", lambda: self._select_page(3)),
            (t("记忆中心", "Memory Center"), "Ctrl+5", lambda: self._select_page(4)),
            (t("设置", "Settings"), "", self._settings),
            (t("切换 Inspector", "Toggle inspector"), "Ctrl+Shift+I", self._toggle_inspector),
        ]
        for session in self.service.list_sessions():
            actions.append((f"{t('打开', 'Open')} {session.name}", t("独立窗口", "Focus window"), lambda sid=session.id: self._open_session_window(sid)))
        dlg = CommandPalette(actions, self)
        dlg.exec()

    def _settings(self) -> None:
        self._select_page(5)

    def _language_changed(self) -> None:
        QTimer.singleShot(0, self._rebuild_for_theme)

    def _manage_supervisors(self, *, preselected_session_id: str | None = None) -> None:
        from agent_workbench.ui.supervisor_dialog import SupervisorDialog

        if not self.service.list_api_models():
            QMessageBox.information(self, t("没有模型", "No model"), t("请先配置一个可用模型。", "Configure a model first."))
            return
        try:
            dialog = SupervisorDialog(self.service, self, preselected_session_id=preselected_session_id)
            dialog.open_session.connect(self._open_session_window)
            dialog.open_target.connect(self._open_session_window)
            dialog.exec()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, t("打开监督界面失败", "Supervisor error"), f"{type(exc).__name__}: {exc}")
            return
        self.refresh_sessions()

    def _send(self, text: str) -> None:
        if not self._current_session_id or not text.strip():
            return
        try:
            if self.service.is_supervisor_session(self._current_session_id):
                self.service.send_supervisor_question(self._current_session_id, text)
            else:
                self.service.send_message(self._current_session_id, text)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, t("发送失败", "Send failed"), str(exc))
            return
        self._stream_text = ""
        self._set_busy(True)
        self.status_label.setText(t("已提交，等待模型…", "Submitted, waiting for model…"))

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.workbench.composer.set_activity(self._current_session_id, busy)

    # ---- error card recovery actions ------------------------------------

    def _on_error_action(self, action: str, context: dict) -> None:
        sid = context.get("session_id") or self._current_session_id
        turn_id = context.get("turn_id")
        try:
            if action == "open_model_settings":
                self._open_agent_config()
            elif action == "compress_or_switch":
                self._open_agent_config()
            elif action == "retry_turn":
                self._retry_turn(sid, turn_id)
            elif action == "continue_new_request":
                self._continue_new_request(sid, turn_id)
            elif action == "inspect_logs":
                # No standalone logs panel in this version; the card already
                # copied the full diagnostics to the clipboard.
                self.status_label.setText(
                    t("完整诊断已复制到剪贴板", "Diagnostics copied to clipboard")
                )
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, t("操作失败", "Action failed"), str(exc))

    def _on_bubble_continue(self, metadata: dict) -> None:
        turn_id = metadata.get("turn_id") if isinstance(metadata, dict) else None
        self._continue_new_request(self._current_session_id, turn_id)

    def _find_user_text(self, sid: str, turn_id: str | None) -> str:
        try:
            messages = self.service.messages(sid)
        except Exception:  # noqa: BLE001
            return ""
        if turn_id:
            for msg in reversed(messages):
                if getattr(msg, "role", "") == "user" and str(getattr(msg, "turn_id", "") or "") == str(turn_id):
                    return str(getattr(msg, "content", "") or "")
        for msg in reversed(messages):
            if getattr(msg, "role", "") == "user":
                return str(getattr(msg, "content", "") or "")
        return ""

    def _retry_turn(self, sid: str | None, turn_id: str | None) -> None:
        if not sid:
            return
        lookup = getattr(self.service, "list_turn_errors", None)
        if callable(lookup):
            try:
                for err in lookup(sid):
                    if str(err.get("turn_id") or "") != str(turn_id or ""):
                        continue
                    payload = err.get("payload") or {}
                    if err.get("retryable") is False or payload.get("partial_text_saved"):
                        QMessageBox.warning(
                            self,
                            t("无法自动重试", "Cannot retry"),
                            t(
                                "本轮已保存部分输出，或错误不可重试；请发起新请求。",
                                "Partial output was saved or the error is not retryable; start a fresh request.",
                            ),
                        )
                        return
            except Exception:  # noqa: BLE001
                logging.debug("turn error lookup failed during retry", exc_info=True)
        text = self._find_user_text(sid, turn_id)
        if not text.strip():
            QMessageBox.warning(
                self,
                t("缺少原始请求", "Original prompt unavailable"),
                t("未找到该轮次的原始用户消息，无法自动重试。", "No original user message found for this turn."),
            )
            return
        self.service.send_message(sid, text)
        self._stream_text = ""
        self._set_busy(True)

    def _continue_new_request(self, sid: str | None, turn_id: str | None) -> None:
        if not sid:
            return
        # Fresh request, NOT a resume. The current send path has no metadata
        # parameter, so ``continuation_of`` cannot be persisted; the button
        # tooltip already states this is a new request, not a breakpoint resume.
        self.service.send_message(sid, "继续")
        self._stream_text = ""
        self._set_busy(True)
        self.status_label.setText(t("已发送新请求（非断点续传）", "Fresh request sent (not a resume)"))

    # ---- workspace & permissions (window layer owns the AppService calls) ----
    def _on_project_clicked(self, session_id: str) -> None:
        session = self.service.get_session(session_id)
        if session is None:
            return
        grants = self.service.session_permission_grants(session.id)
        self.workbench.composer.set_project_context(
            session.workspace_path or "", session.permissions or {}, grants
        )
        btn = self.workbench.composer.project_btn
        pos = btn.mapToGlobal(QPoint(0, btn.height() + 6))
        self.workbench.composer.show_project_menu(pos)

    def _on_workspace_chosen(self, session_id: str, action: str) -> None:
        if not session_id:
            return
        if action == "browse":
            path = QFileDialog.getExistingDirectory(
                self, t("选择工作目录", "Choose workspace"), str(Path.home())
            )
            if not path:
                return
            self._apply_workspace(session_id, path)
        else:
            self._apply_workspace(session_id, None)

    def _apply_workspace(self, session_id: str, path: str | None) -> None:
        try:
            self.service.set_session_workspace(session_id, path)
        except ValueError as exc:
            QMessageBox.warning(self, t("无法切换工作目录", "Cannot switch workspace"), str(exc))
            return
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, t("无法切换工作目录", "Cannot switch workspace"), str(exc))
            return
        session = self.service.get_session(session_id)
        if session:
            self._load_context(session)
            self._load_chat()
        self.refresh_sessions()

    def _on_permission_action(self, session_id: str, permission: str, grant: bool) -> None:
        if not session_id:
            return
        try:
            if grant:
                self.service.authorize_session_permission(session_id, permission)
            else:
                self.service.revoke_session_permission(session_id, permission)
        except ValueError as exc:
            QMessageBox.warning(self, t("权限变更失败", "Permission change failed"), str(exc))
            return
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, t("权限变更失败", "Permission change failed"), str(exc))
            return
        session = self.service.get_session(session_id)
        if session:
            self._load_context(session)

    # ---- long-term memory (M2): Composer snapshot + center navigation ----
    @staticmethod
    def _fmt_memory_time(value: str | None) -> str:
        if not value:
            return "—"
        try:
            dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            return dt.strftime("%m-%d %H:%M")
        except Exception:
            return str(value)[:16]

    def _memory_context_for(self, session) -> dict[str, Any]:
        sid = session.id
        settings = self.service.memory_settings()
        space = self.service.ensure_memory_space("session", owner_id=sid)
        entries = self.service.list_memory_entries(space["id"], include_deleted=False)
        grants = [
            g for g in self.service.list_memory_grants(session_id=sid, include_revoked=False)
            if g["permission"] == "read"
        ]
        last_updated = max((str(e.get("updated_at") or "") for e in entries), default="")
        return {
            "session_id": sid,
            "space_id": space["id"],
            "space_kind": "session",
            "space_name": session.name,
            "auto_record": bool(settings.get("auto_record", True)),
            "authorized": self.service.memory_authorized(sid),
            "grants": grants,
            "entry_count": len(entries),
            "last_updated": self._fmt_memory_time(last_updated),
        }

    def open_memory_center(self, *, space_id: str | None = None, kind: str | None = None) -> None:
        self._select_page(4)
        page = self.memory_page
        panels = {
            "session": page.session_panel,
            "project": page.project_panel,
            "workgroup": page.workgroup_panel,
        }
        panel = panels.get(kind or "")
        if panel is not None:
            if space_id:
                panel._space_id = space_id  # reuse M1 panel selection state
            panel.refresh()
        else:
            page.refresh()

    def _open_memory_center_for_session(self, session_id: str) -> None:
        if session_id:
            self.open_memory_center(space_id=session_id, kind="session")
        else:
            self.open_memory_center()

    def _on_memory_grant_requested(self, session_id: str, space_id: str, mode: str) -> None:
        from agent_workbench.ui.memory_center import GrantDialog

        session = self.service.get_session(session_id)
        if session is None:
            return
        dialog = GrantDialog(
            self.service, self,
            preset_session_id=session_id, preset_space_id=space_id or None,
        )
        idx = dialog.mode.findData(mode)
        if idx >= 0:
            dialog.mode.setCurrentIndex(idx)
        if not dialog.exec():
            return
        values = dialog.values()
        try:
            self.service.grant_memory_access(
                values["session_id"], values["space_id"], values["permission"],
                values["mode"], ttl_seconds=values["ttl_seconds"], reason=values["reason"],
            )
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, t("授权失败", "Grant failed"), str(exc))
            return
        self._load_context(session)
        self.memory_page.refresh()

    def _on_memory_inherit_requested(self, session_id: str, space_id: str) -> None:
        from agent_workbench.ui.memory_center import InheritDialog

        source = self.service.get_memory_space(space_id) if space_id else None
        if source is None and session_id:
            source = self.service.ensure_memory_space("session", owner_id=session_id)
        if source is None:
            return
        ids = [e["id"] for e in self.service.list_memory_entries(source["id"], include_deleted=False)]
        if not ids:
            QMessageBox.information(
                self, t("无可迁移条目", "No entries"), t("该空间暂无条目。", "This space has no entries.")
            )
            return
        dialog = InheritDialog(self.service, source, ids, self)
        if not dialog.exec():
            return
        asyncio.create_task(self._run_inherit(dialog))

    async def _run_inherit(self, dialog) -> None:
        try:
            result = await self.service.inherit_memory_entries(
                dialog.source["id"], dialog.target_id,
                entry_ids=dialog.selected_ids, mode=str(dialog.mode.currentData()),
            )
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, t("迁移失败", "Migration failed"), str(exc))
            return
        QMessageBox.information(
            self, t("迁移完成", "Migration done"),
            t(
                f"新增 {result['copied']} 条 · 跳过 {result['skipped']} 条 · 转移 {result['transferred']} 条",
                f"Added {result['copied']} · skipped {result['skipped']} · transferred {result['transferred']}",
            ),
        )
        self.memory_page.refresh()
        session = self.service.get_session(self._current_session_id or "")
        if session:
            self._load_context(session)

    def _prompt_workspace_required(self, session_id: str) -> None:
        now = time.monotonic()
        last = self._workspace_required_at.get(session_id, 0.0)
        if now - last < 60:
            return
        self._workspace_required_at[session_id] = now
        box = QMessageBox(self)
        box.setWindowTitle(t("需要项目文件夹", "Project folder needed"))
        box.setText(t("该任务需要访问项目文件，请选择项目文件夹。", "This task needs access to project files. Choose a project folder."))
        choose = box.addButton(t("选择文件夹", "Choose folder"), QMessageBox.ButtonRole.AcceptRole)
        box.addButton(t("取消", "Cancel"), QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is not choose:
            return
        path = QFileDialog.getExistingDirectory(
            self, t("选择工作目录", "Choose workspace"), str(Path.home())
        )
        if not path:
            return
        try:
            self.service.set_session_workspace(session_id, path, reason="workspace_required prompt")
        except ValueError as exc:
            QMessageBox.warning(self, t("无法切换工作目录", "Cannot switch workspace"), str(exc))
            return
        QMessageBox.information(
            self, t("已选择", "Folder selected"), t("将在下一轮生效。", "It takes effect on the next turn.")
        )
        session = self.service.get_session(session_id)
        if session:
            self._load_context(session)

    def _stop(self) -> None:
        if self._current_session_id and self.service.stop_session(self._current_session_id):
            self.status_label.setText(t("已请求停止当前轮次", "Stop requested"))

    def _pause_task(self) -> None:
        task = self._task_for(self._current_session_id or "")
        if task is None:
            return
        try:
            self.service.pause_task(task.id, t("用户从工作台暂停", "Paused from workbench"))
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, t("暂停失败", "Pause failed"), str(exc))
            return
        self.refresh_sessions()

    def _open_item_window(self, item: QListWidgetItem) -> None:
        session = item.data(Qt.ItemDataRole.UserRole)
        if session:
            self._open_session_window(session.id)

    def _open_session_window(self, session_id: str) -> None:
        existing = self._session_windows.get(session_id)
        if existing is not None:
            existing.showNormal()
            existing.raise_()
            existing.activateWindow()
            return
        from agent_workbench.ui.focus_window_v2 import FocusWindowV2

        window = FocusWindowV2(self.service, self.bridge, session_id)
        window.closed.connect(lambda sid: self._session_windows.pop(sid, None))
        window.open_supervisor.connect(self._manage_supervisors)
        window.open_memory_center.connect(self._open_memory_center_for_session)
        self._session_windows[session_id] = window
        window.show()

    def _session_menu(self, pos) -> None:
        item = self.session_list.itemAt(pos)
        if item is None:
            return
        session = item.data(Qt.ItemDataRole.UserRole)
        menu = QMenu(self)
        open_action = menu.addAction(t("打开独立窗口", "Open focus window"))
        sup_action = menu.addAction(t("监督此会话", "Supervise this session"))
        sub_action = menu.addAction(t("订阅 / 监听…", "Subscribe / listen…"))
        recover_action = menu.addAction(t("人工核验…", "Human review…"))
        menu.addSeparator()
        refresh_action = menu.addAction(t("刷新", "Refresh"))
        delete_action = menu.addAction(t("删除会话…", "Delete session…"))
        chosen = menu.exec(self.session_list.viewport().mapToGlobal(pos))
        if chosen == open_action:
            self._open_session_window(session.id)
        elif chosen == sup_action:
            self._manage_supervisors(preselected_session_id=session.id)
        elif chosen == sub_action:
            from agent_workbench.ui.subscription_dialog import SubscriptionDialog

            SubscriptionDialog(self.service, session.id, self).exec()
            self._refresh_subscription_status(session.id)
        elif chosen == recover_action:
            from agent_workbench.ui.task_dialogs import RecoveryDialog

            RecoveryDialog(self.service, self).exec()
        elif chosen == refresh_action:
            self.refresh_sessions()
        elif chosen == delete_action:
            self._prompt_delete_session(session)

    def _prompt_delete_session(self, session) -> None:
        box = QMessageBox(self)
        box.setWindowTitle(t("删除会话", "Delete session"))
        box.setText(t(f"确认删除「{session.name}」及其聊天记录？", f"Delete {session.name} and its chat history?"))
        box.setInformativeText(t(
            "当前轮次将停止，排队消息及关联投递将清除。双人协作将结束。请选择会话专属记忆的处理方式；项目 / 工作组共享记忆、外部平台历史及登录账号始终保留。",
            "The current turn will stop. Queued messages and related deliveries will be removed. Two-session collaborations will end. Choose how to handle session memory. Project / workgroup shared memory, external history and accounts are retained.",
        ))
        keep = box.addButton(t("删除并保留记忆", "Delete and archive memory"), QMessageBox.ButtonRole.AcceptRole)
        purge_session = box.addButton(
            t("只删除本会话专属记忆", "Delete session-only memory"), QMessageBox.ButtonRole.DestructiveRole,
        )
        purge_all = box.addButton(
            t("删除本会话记忆并归档", "Delete and archive session memory"), QMessageBox.ButtonRole.DestructiveRole,
        )
        cancel = box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(cancel)
        box.exec()
        clicked = box.clickedButton()
        if clicked is cancel:
            return
        if clicked is keep:
            memory_mode = "keep"
        elif clicked is purge_session:
            memory_mode = "purge_session_only"
        else:
            memory_mode = "purge_all"
        if memory_mode != "keep":
            confirm = QMessageBox.warning(
                self,
                t("永久删除记忆", "Permanently delete memory"),
                t(
                    "抹除 / 归档会话记忆后不可恢复。项目与工作组共享记忆不受影响。确认继续？",
                    "Session memory erased or archived cannot be restored. Project and workgroup shared memory stays untouched. Continue?",
                ),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            if confirm != QMessageBox.StandardButton.Yes:
                return
        asyncio.create_task(self._delete_session(session.id, memory_mode))

    async def _delete_session(self, sid, memory_mode: str) -> None:
        try:
            await self.service.delete_session(sid, memory_mode=memory_mode)
        except Exception as exc:
            QMessageBox.warning(self, t("删除未完成，可重试", "Deletion incomplete; retry available"), str(exc))
            return
        self.refresh_sessions()
        self.memory_page.refresh()

    # ---- events ---------------------------------------------------------
    def _on_event(self, event: RuntimeEvent) -> None:
        try:
            self._dispatch(event)
        except Exception as exc:  # noqa: BLE001
            self.status_label.setText(f"UI event error: {exc}")

    def _dispatch(self, event: RuntimeEvent) -> None:
        self.workbench.status_bar.feed(event)
        sid = event.session_id
        if event.kind == "session_deleted":
            self.workbench.status_bar.forget_session(sid)
            window = self._session_windows.get(sid)
            if window:
                window.close()
            if self._current_session_id == sid:
                self._current_session_id = None
                self._stream_text = ""
                self.workbench.chat.set_data([], [])
                self.workbench.composer.input.clear()
                self._set_busy(False)
                self.workbench.thread_title.clear()
                self.workbench.thread_meta.clear()
                self.workbench.composer.set_context("", "", {})
                self.workbench.composer.set_project_context("", {}, [])
                self.workbench.composer.set_memory_context(session_id="")
                self.inspector.hide()
            self.memory_page.on_event(event.kind, sid)
            self.refresh_sessions()
            return
        try:
            self.topology.update_event(event)
        except Exception:
            pass
        if event.kind in ("session_created", "session_deleted") or event.kind.startswith("memory"):
            self.memory_page.on_event(event.kind, sid)
        if event.kind in PEER_SIGNAL_EVENTS:
            self._refresh_peer_status()
        if event.kind == "collaboration" and self.stack.currentIndex() == 1:
            self.topology.refresh()
        elif event.kind in ("task", "delivery") and self.stack.currentIndex() == 2:
            self.tasks_page.refresh()
        elif event.kind in ("supervisor_alert", "session_status") and self.stack.currentIndex() == 3:
            self.supervision_page.refresh()
        if event.kind == "assistant_delta" and sid == self._current_session_id:
            self._stream_text += str(event.data.get("text") or "")
            self.workbench.chat.update_stream(self._stream_text)
        elif event.kind == "message_added" and sid == self._current_session_id:
            self._stream_text = ""
            self._load_chat()
        elif event.kind == "turn_error" and sid == self._current_session_id:
            payload = dict(event.data.get("payload") or event.data)
            payload.setdefault("turn_id", event.data.get("turn_id"))
            self.workbench.chat.add_error_card(payload)
        elif event.kind == "assistant_interrupted" and sid == self._current_session_id:
            # Partial output was persisted and rendered through message_added;
            # refresh the existing bubble badge, never insert a second message.
            self._load_chat()
        elif event.kind == "turn_started" and sid == self._current_session_id:
            self._set_busy(True)
            self.status_label.setText(t("执行中…", "Running…"))
        elif event.kind == "turn_finished" and sid == self._current_session_id:
            self._set_busy(False)
            self.status_label.setText(t("本轮结束", "Turn finished"))
            self._load_chat()
            session = self.service.get_session(sid)
            if session:
                self._load_context(session)
        elif event.kind == "session_status":
            if sid == self._current_session_id:
                self._set_busy(event.data.get("status") in ("running", "tool", "queued"))
            self._refresh_row(sid)
            self._update_running_count()
        elif event.kind == "session_connection" and sid == self._current_session_id:
            session = self.service.get_session(sid)
            if session:
                self._load_context(session)
        elif event.kind in ("tool_call", "tool_result") and sid == self._current_session_id:
            self._load_chat()
            self._set_busy(True)
        elif event.kind in ("task", "delivery", "collaboration") and sid == self._current_session_id:
            session = self.service.get_session(sid)
            if session:
                self._load_context(session)
        elif event.kind in ("subscription", "subscription_blocked") and sid == self._current_session_id:
            self._refresh_subscription_status(sid)
        elif event.kind in (
            "session_workspace_changed",
            "session_permission_granted",
            "session_permission_revoked",
        ):
            if sid == self._current_session_id:
                session = self.service.get_session(sid)
                if session:
                    self._load_context(session)
            self._refresh_row(sid)
        elif event.kind == "workspace_required" and sid == self._current_session_id:
            self._prompt_workspace_required(sid)
        elif event.kind == "error" and sid == self._current_session_id:
            self.status_label.setText(str(event.data.get("message") or "Runtime error"))

    def _refresh_row(self, session_id: str) -> None:
        session = self.service.get_session(session_id)
        if session is None:
            return
        for i in range(self.session_list.count()):
            item = self.session_list.item(i)
            old = item.data(Qt.ItemDataRole.UserRole)
            if old and old.id == session_id:
                item.setData(Qt.ItemDataRole.UserRole, session)
                task = self._task_for(session_id)
                item.setData(Qt.ItemDataRole.UserRole + 1, task.title if task else status_text(session.status))
                self.session_list.viewport().update()
                break
        if session_id == self._current_session_id:
            self._load_context(session)

    # ---- lifecycle ------------------------------------------------------
    def _show_from_tray(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _tray_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self._show_from_tray()

    def closeEvent(self, event: QCloseEvent) -> None:
        self._save_layout()
        if self._really_quit or not QSystemTrayIcon.isSystemTrayAvailable():
            event.accept()
            self.quit_requested.emit()
            return
        event.ignore()
        self.hide()
        if not self._tray_hint_shown:
            self._tray_hint_shown = True
            self.tray.showMessage("AgentWorkbench", t("窗口已隐藏，后台会话继续运行。", "Window hidden; sessions keep running."), QSystemTrayIcon.MessageIcon.Information, 2500)

    def _quit(self) -> None:
        self._really_quit = True
        for window in list(self._session_windows.values()):
            try:
                window.close()
            except Exception:
                pass
        self._session_windows.clear()
        self.quit_requested.emit()
