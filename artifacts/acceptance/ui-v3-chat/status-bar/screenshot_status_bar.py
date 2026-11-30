"""状态条截图脚本：真实组件 + 真实窗口布局（ChatView / Composer / 状态条）。

输出到 screenshots/：
- 01-thinking.png … 06-failed.png：各运行状态（组件 + 简化容器，事件由脚本合成）；
- 07-dark-workbench-card.png：深色工作台背景下状态条仍为浅色卡；
- 08-main-layout.png：真实 MainWindowV2 布局（消息区 ↔ 状态条 ↔ Composer）；
- 09-focus-layout.png：真实 FocusWindowV2 布局（侧栏 + 消息区 ↔ 状态条 ↔ Composer）。

08/09 使用临时数据目录下的真实 AppService + 真实 EventBus/UiBridge，实例化真实
MainWindowV2 / FocusWindowV2；事件由脚本经总线合成，不接真实上游模型。

运行：
    .venv/Scripts/python.exe artifacts/acceptance/ui-v3-chat/status-bar/screenshot_status_bar.py
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
from unittest.mock import Mock

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from agent_workbench.domain.entities import ModelConfig, Session
from agent_workbench.runtime.events import EventBus
from agent_workbench.ui.bridge import UiBridge
from agent_workbench.ui.components import ChatView, Composer
from agent_workbench.ui.execution_status_bar import FloatingExecutionStatusBar

OUT = os.path.join(os.path.dirname(__file__), "screenshots")

DARK_CANVAS = "#0B0D10"
LIGHT_CANVAS = "#F6F7F9"


def _session(sid: str = "s1") -> Session:
    return Session(
        id=sid,
        name="Demo Agent",
        model_config_id="",
        model_snapshot={"display_name": "gpt-demo"},
        adapter_type="pydantic_ai",
        agent_snapshot={"name": "Demo Agent"},
        status="running",
    )


def _build_container(bridge: UiBridge, *, dark: bool, focus: bool = False) -> tuple[QWidget, FloatingExecutionStatusBar]:
    root = QWidget()
    root.setObjectName("AppRoot")
    root.setStyleSheet(f"background:{DARK_CANVAS if dark else LIGHT_CANVAS};")
    outer = QHBoxLayout(root)
    outer.setContentsMargins(0, 0, 0, 0)
    outer.setSpacing(0)

    if focus:
        side = QWidget()
        side.setFixedWidth(220)
        side.setStyleSheet(f"background:{('#111419' if dark else '#FFFFFF')};")
        sl = QVBoxLayout(side)
        sl.addWidget(QLabel("Focus 侧栏"))
        outer.addWidget(side)

    center = QWidget()
    cl = QVBoxLayout(center)
    cl.setContentsMargins(20, 14, 20, 14)
    cl.setSpacing(10)

    head = QLabel("Workbench · Demo session")
    head.setStyleSheet(f"color:{'#EDF0F4' if dark else '#15181D'};font-size:13px;font-weight:700;")
    cl.addWidget(head)

    chat = ChatView()
    chat.setMinimumHeight(170)
    cl.addWidget(chat, 1)

    bar = FloatingExecutionStatusBar(bridge)
    bridge.event_received.connect(bar.feed)
    cl.addWidget(bar, 0)

    composer = Composer()
    cl.addWidget(composer)

    outer.addWidget(center, 1)
    root.resize(920, 560)
    return root, bar


def _grab(root: QWidget, bar: FloatingExecutionStatusBar, name: str) -> None:
    root.show()
    QApplication.processEvents()
    bar.settle()
    root.repaint()
    QApplication.processEvents()
    pix = root.grab()
    path = os.path.join(OUT, name)
    pix.save(path)
    print(f"saved {path}")


def _feed_state(bar: FloatingExecutionStatusBar, bus: EventBus, bridge: UiBridge, state: str) -> None:
    bus.emit("turn_started", "s1", turn_id="t1")
    if state in ("generating", "tool", "completed"):
        bus.emit("assistant_delta", "s1", turn_id="t1", text="正在整理任务目标与可用工具…")
    if state == "tool":
        bus.emit(
            "tool_call",
            "s1",
            turn_id="t1",
            tool_call={"call_id": "c1", "tool_name": "shell", "args": {"cmd": "ls -la /workspace"}},
        )
    elif state == "stopping":
        bridge.request_stop("s1", Mock(return_value=True))
    elif state == "completed":
        bus.emit("turn_finished", "s1", turn_id="t1", status="completed")
    elif state == "failed":
        bus.emit(
            "turn_finished",
            "s1",
            turn_id="t1",
            status="failed",
            error="连接上游模型超时：401 unauthorized（凭据已 redact）",
        )


def _build_service():
    """临时数据目录下的真实 AppService（不接上游模型）。需在运行中的 asyncio 循环内调用。"""
    from agent_workbench.application.service import AppService

    tmp = tempfile.mkdtemp(prefix="awb-statusbar-shot-")
    os.environ["AGENT_WORKBENCH_DATA_DIR"] = tmp
    service = AppService.create()
    model = service.save_model(ModelConfig("", "Shot model", "openai", "", "local"))
    session = service.create_session(name="Shot session", model_config_id=model.id)
    return service, session


async def _capture_real() -> None:
    from agent_workbench.ui.focus_window_v2 import FocusWindowV2
    from agent_workbench.ui.main_window_v2 import MainWindowV2

    service, session = _build_service()
    bridge = UiBridge(service.event_bus)
    bus = service.event_bus

    # 08：真实 MainWindowV2 布局（generating 态）。
    main = MainWindowV2(service, bridge)
    bus.emit("turn_started", session.id, turn_id="t1")
    bus.emit("assistant_delta", session.id, turn_id="t1", text="正在整理任务目标与可用工具…")
    QApplication.processEvents()
    _grab_real(main, main.workbench.status_bar, "08-main-layout.png")

    # 09：真实 FocusWindowV2 布局（tool 态）。
    focus = FocusWindowV2(service, bridge, session.id)
    bus.emit("turn_started", session.id, turn_id="t1")
    bus.emit("assistant_delta", session.id, turn_id="t1", text="正在读取工作区…")
    bus.emit(
        "tool_call",
        session.id,
        turn_id="t1",
        tool_call={"call_id": "c1", "tool_name": "shell", "args": {"cmd": "ls -la /workspace"}},
    )
    QApplication.processEvents()
    _grab_real(focus, focus.status_bar, "09-focus-layout.png")

    focus.close()
    main.close()
    bridge.close()
    await service.runtime.shutdown()


def _grab_real(window: QWidget, bar: FloatingExecutionStatusBar, name: str) -> None:
    window.show()
    QApplication.processEvents()
    bar.settle()
    window.repaint()
    QApplication.processEvents()
    pix = window.grab()
    path = os.path.join(OUT, name)
    pix.save(path)
    print(f"saved {path}")


def main() -> int:
    app = QApplication.instance() or QApplication([])
    os.makedirs(OUT, exist_ok=True)

    state_files = {
        "thinking": "01-thinking.png",
        "generating": "02-generating.png",
        "tool": "03-tool-running.png",
        "stopping": "04-stopping.png",
        "completed": "05-completed.png",
        "failed": "06-failed.png",
    }

    for state, fname in state_files.items():
        bus = EventBus()
        bridge = UiBridge(bus)
        root, bar = _build_container(bridge, dark=True)
        bar.set_session(_session())
        _feed_state(bar, bus, bridge, state)
        _grab(root, bar, fname)
        root.close()
        bridge.close()

    # 深色工作台下浅色卡对比（thinking 态）。
    bus = EventBus()
    bridge = UiBridge(bus)
    root, bar = _build_container(bridge, dark=True)
    bar.set_session(_session())
    _feed_state(bar, bus, bridge, "thinking")
    _grab(root, bar, "07-dark-workbench-card.png")
    root.close()
    bridge.close()

    # 08/09：真实 MainWindowV2 / FocusWindowV2 布局（需运行中的 asyncio 循环）。
    asyncio.run(_capture_real())

    return 0


if __name__ == "__main__":
    sys.exit(main())
