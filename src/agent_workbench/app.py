from __future__ import annotations

import asyncio
import sys
import traceback

from PySide6.QtWidgets import QApplication, QMessageBox
from qasync import QEventLoop

from agent_workbench.application.service import AppService
from agent_workbench.ui.bridge import UiBridge
from agent_workbench.ui.main_window import MainWindow


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("AgentWorkbench")
    app.setQuitOnLastWindowClosed(False)
    loop = QEventLoop(app)
    asyncio.set_event_loop(loop)

    try:
        service = AppService.create()
    except Exception as exc:  # noqa: BLE001
        QMessageBox.critical(None, "启动失败", f"{type(exc).__name__}: {exc}")
        return 1
    service.event_bus.bind_loop(loop)
    bridge = UiBridge(service.event_bus)
    window = MainWindow(service, bridge)
    window.show()

    state = {"shutting_down": False}

    async def start_runtime() -> None:
        try:
            await service.start()
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            window.status_label.setText(f"运行时启动失败：{exc}")

    async def shutdown() -> None:
        if state["shutting_down"]:
            return
        state["shutting_down"] = True
        try:
            await service.shutdown()
        finally:
            bridge.close()
            app.quit()

    def request_quit() -> None:
        asyncio.create_task(shutdown())

    window.quit_requested.connect(request_quit)
    app.aboutToQuit.connect(lambda: asyncio.create_task(shutdown()))

    with loop:
        loop.create_task(start_runtime())
        loop.run_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
