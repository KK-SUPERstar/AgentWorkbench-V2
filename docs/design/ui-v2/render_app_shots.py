r"""Render real Qt screenshots of the V2 workbench against the demo library.

Usage:
    $env:AGENT_WORKBENCH_DATA_DIR="G:\AgentWorkbench\.p0tmp\uiv2demo-home"
    .\.venv\Scripts\python.exe docs\design\ui-v2\render_app_shots.py
"""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from agent_workbench.application.service import AppService
from agent_workbench.ui.bridge import UiBridge
from agent_workbench.ui.design import ThemeManager, install_theme
from agent_workbench.ui.dialogs_v2 import NewAgentDialog
from agent_workbench.ui.i18n import set_language
from agent_workbench.ui.main_window_v2 import MainWindowV2

OUT = Path(__file__).resolve().parent / "app-shots"
OUT.mkdir(parents=True, exist_ok=True)


def settle(app: QApplication, rounds: int = 4) -> None:
    for _ in range(rounds):
        app.processEvents()


def find_main() -> MainWindowV2:
    candidates = [w for w in QApplication.topLevelWidgets() if isinstance(w, MainWindowV2) and w.isVisible()]
    if not candidates:
        raise RuntimeError("no visible MainWindowV2")
    return candidates[-1]


def session_id_for(window: MainWindowV2, name: str) -> str:
    for i in range(window.session_list.count()):
        item = window.session_list.item(i)
        session = item.data(256)
        if session is not None and session.name == name:
            return session.id
    raise RuntimeError(f"session not found: {name}")


def select(app: QApplication, window: MainWindowV2, name: str) -> None:
    for i in range(window.session_list.count()):
        item = window.session_list.item(i)
        session = item.data(256)
        if session is not None and session.name == name:
            window.session_list.setCurrentItem(item)
            break
    settle(app)


def grab(app: QApplication, window: MainWindowV2, name: str) -> None:
    settle(app)
    path = OUT / name
    window.grab().save(str(path))
    print("saved", path)


def main() -> int:
    app = QApplication(sys.argv)
    install_theme(app)
    ThemeManager.instance().set_mode("dark")
    set_language("zh")
    settings = QSettings("AgentWorkbench", "AgentWorkbench")
    settings.remove("ui/layout")
    settings.remove("ui/topology")

    service = AppService.create()
    bridge = UiBridge(service.event_bus)
    window = MainWindowV2(service, bridge)
    window.resize(1600, 1000)
    window.show()
    settle(app)
    select(app, window, "Docs Index Agent")
    window.workbench.chat.verticalScrollBar().setValue(0)
    settle(app)

    grab(app, window, "workspace-dark.png")

    dialog = NewAgentDialog(service, window)
    dialog.name.setText("Atlas Researcher")
    dialog.workspace.setText(r"G:\AgentWorkbench")
    dialog.show()
    settle(app)
    dialog.grab().save(str(OUT / "new-agent.png"))
    print("saved", OUT / "new-agent.png")
    dialog.close()

    window._select_page(1)
    settle(app)
    window.topology.refresh()
    node = window.topology.view.nodes.get(session_id_for(window, "Docs Index Agent"))
    if node is not None:
        node.setSelected(True)
        window.topology.show_node(node)
        window.topology.view.fit()
    grab(app, window, "topology.png")

    window._select_page(2)
    settle(app)
    if window.tasks_page.table.rowCount() > 2:
        window.tasks_page.table.selectRow(2)
    grab(app, window, "tasks.png")

    window._select_page(3)
    settle(app)
    grab(app, window, "supervision.png")

    window._select_page(4)
    settle(app)
    grab(app, window, "memory.png")

    window._select_page(5)
    settle(app)
    grab(app, window, "settings.png")

    window._select_page(0)
    select(app, window, "Docs Index Agent")
    docs_id = session_id_for(window, "Docs Index Agent")
    window._open_session_window(docs_id)
    settle(app)
    focus = window._session_windows.get(docs_id)
    if focus is not None:
        focus.resize(1180, 820)
        focus.show()
        settle(app)
        focus.chat.verticalScrollBar().setValue(0)
        settle(app)
        focus.grab().save(str(OUT / "focus-dark.png"))
        print("saved", OUT / "focus-dark.png")
        focus.close()

    # Rebuild in light mode and keep the same selected agent for a direct comparison.
    ThemeManager.instance().set_mode("light")
    window._rebuild_for_theme()
    settle(app)
    light = find_main()
    select(app, light, "Docs Index Agent")
    light.workbench.chat.verticalScrollBar().setValue(0)
    settle(app)
    grab(app, light, "workspace-light.png")

    # Leave the next manual launch on "follow system" as requested by the product decision.
    ThemeManager.instance().set_mode("system")
    set_language("system")
    QSettings("AgentWorkbench", "AgentWorkbench").sync()
    print("done", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
