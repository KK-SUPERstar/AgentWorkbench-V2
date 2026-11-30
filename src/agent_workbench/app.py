from __future__ import annotations

import time

_PROCESS_STARTED = time.perf_counter()

import asyncio
import json
import os
import sys
import traceback
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QMessageBox, QSplashScreen
from qasync import QEventLoop

from agent_workbench.ui.design import install_theme

_IMPORTS_DONE = time.perf_counter()
_SPLASH_SHOWN = 0.0

# The design baseline is 13px text at 100% DPI, which reads small on a
# 2560x1440 desktop. Zoom the whole shell (text, icons, spacing) by 1.35x so
# the app keeps its proportions while becoming legible. Override per machine
# with AGENT_WORKBENCH_UI_SCALE=1.5 or an explicit QT_SCALE_FACTOR.
UI_SCALE = 1.35


def _os_scale_factor() -> float:
    """Windows DPI scale that Qt already applies on top of QT_SCALE_FACTOR."""
    if sys.platform != "win32":
        return 1.0
    try:
        import ctypes

        dpi = int(ctypes.windll.user32.GetDpiForSystem())
    except Exception:  # noqa: BLE001 - old Windows builds lack GetDpiForSystem
        return 1.0
    return dpi / 96.0 if dpi > 0 else 1.0


def _configure_ui_scale() -> float:
    """Apply UI_SCALE before QApplication reads QT_SCALE_FACTOR.

    Qt multiplies QT_SCALE_FACTOR with the OS DPI scale, so the requested
    zoom is divided by the OS factor to keep the result at UI_SCALE times the
    size the app renders today. Returns the effective zoom.
    """
    if "QT_SCALE_FACTOR" in os.environ:
        try:
            return float(os.environ["QT_SCALE_FACTOR"])
        except ValueError:
            pass
    try:
        zoom = float(os.environ.get("AGENT_WORKBENCH_UI_SCALE", UI_SCALE))
    except ValueError:
        zoom = UI_SCALE
    zoom = max(1.0, min(3.0, zoom))
    os.environ["QT_SCALE_FACTOR"] = f"{zoom / _os_scale_factor():.4f}"
    return zoom


def _splash_pixmap() -> QPixmap:
    pixmap = QPixmap(560, 320)
    pixmap.fill(QColor("#101828"))
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QColor("#ffffff"))
    title = QFont("Segoe UI Variable", 24)
    title.setBold(True)
    painter.setFont(title)
    painter.drawText(44, 118, "AgentWorkbench")
    painter.setPen(QColor("#b9c6dc"))
    subtitle = QFont("Segoe UI Variable", 11)
    painter.setFont(subtitle)
    painter.drawText(46, 152, "多 Agent 本地工作台")
    painter.setPen(QColor("#8fa6c8"))
    painter.drawText(46, 252, "正在启动本地 Runtime…")
    painter.setPen(QColor("#2563eb"))
    painter.fillRect(46, 272, 468, 3, QColor("#C8F26B"))
    painter.end()
    return pixmap


def _write_startup_probe() -> None:
    target = os.environ.get("AGENT_WORKBENCH_STARTUP_PROBE")
    if not target:
        return
    try:
        Path(target).write_text(
            json.dumps({
                "import_ms": round((_IMPORTS_DONE - _PROCESS_STARTED) * 1000, 1),
                "splash_ms": round((_SPLASH_SHOWN - _PROCESS_STARTED) * 1000, 1),
                "window_ms": round((time.perf_counter() - _IMPORTS_DONE) * 1000, 1),
                "startup_ms": round((time.perf_counter() - _PROCESS_STARTED) * 1000, 1),
                "pid": os.getpid(),
            }, ensure_ascii=False),
            encoding="utf-8",
        )
    except OSError:
        pass


def main() -> int:
    global _SPLASH_SHOWN

    _configure_ui_scale()
    app = QApplication(sys.argv)
    app.setApplicationName("AgentWorkbench")
    app.setOrganizationName("AgentWorkbench")
    app.setQuitOnLastWindowClosed(False)
    install_theme(app)
    splash = QSplashScreen(_splash_pixmap())
    splash.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
    splash.show()
    app.processEvents()
    _SPLASH_SHOWN = time.perf_counter()

    # Import the runtime only after a visible splash exists. The provider and
    # Pydantic AI imports take several seconds on a cold Windows start; the
    # user should see the product immediately rather than a blank desktop.
    from agent_workbench.application.service import AppService
    from agent_workbench.ui.bridge import UiBridge
    from agent_workbench.ui.main_window_v2 import MainWindowV2

    loop = QEventLoop(app)
    asyncio.set_event_loop(loop)

    try:
        service = AppService.create()
    except Exception as exc:  # noqa: BLE001
        splash.close()
        QMessageBox.critical(None, "启动失败", f"{type(exc).__name__}: {exc}")
        return 1
    service.event_bus.bind_loop(loop)
    bridge = UiBridge(service.event_bus)

    state = {"shutting_down": False, "window": None}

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

    def replace_window(new_window) -> None:
        state["window"] = new_window
        new_window.quit_requested.connect(request_quit)

    window = MainWindowV2(service, bridge, on_replace=replace_window)
    state["window"] = window
    window.quit_requested.connect(request_quit)
    # If the zoomed design window is larger than the desktop, fill the screen
    # instead of letting Windows clip the title bar.
    available = window.screen().availableGeometry() if window.screen() else app.primaryScreen().availableGeometry()
    if window.width() > available.width() or window.height() > available.height():
        window.showMaximized()
    else:
        window.show()
    window.raise_()
    window.activateWindow()
    splash.finish(window)
    _write_startup_probe()

    async def start_runtime() -> None:
        try:
            await service.start()
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            current = state.get("window")
            if current is not None:
                current.status_label.setText(f"运行时启动失败：{exc}")

    app.aboutToQuit.connect(lambda: asyncio.create_task(shutdown()))

    with loop:
        loop.create_task(start_runtime())
        loop.run_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
