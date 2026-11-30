import asyncio
import os
from pathlib import Path
import subprocess
import sys


def test_chat_scroll_after_restart(tmp_path):
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", AGENT_WORKBENCH_DATA_DIR=str(tmp_path))
    for phase in ("create", "reopen"):
        subprocess.run([sys.executable, str(Path(__file__).resolve()), phase], env=env, check=True, timeout=60)


async def exercise_windows(create):
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QLabel
    from agent_workbench.application.service import AppService
    from agent_workbench.domain.entities import ModelConfig
    from agent_workbench.ui.bridge import UiBridge
    from agent_workbench.ui.components import ToolCard
    from agent_workbench.ui.focus_window_v2 import FocusWindowV2
    from agent_workbench.ui.main_window_v2 import MainWindowV2

    app = QApplication([])
    service = AppService.create()
    if create:
        model = service.save_model(ModelConfig("", "Scroll test", "openai", "", "local"))
        session = service.create_session(name="Scroll test", model_config_id=model.id)
        for seq in range(1, 101):
            text = "print(123)\n" * 75 if seq == 50 else str(seq)
            service.repo.messages.add(message_id=f"m{seq}", session_id=session.id, turn_id=None,
                                      role="assistant", kind="text", content=text)
        service.repo.tool_calls.start(tool_call_id="tool", session_id=session.id, turn_id=None,
                                      call_id="call", tool_name="read_file", args={})
    session = next(s for s in service.list_sessions() if s.name == "Scroll test")
    bridge = UiBridge(service.event_bus)
    main = MainWindowV2(service, bridge)
    focus = FocusWindowV2(service, bridge, session.id)
    for window, chat in ((main, main.workbench.chat), (focus, focus.chat)):
        window.show()
        QTest.qWait(100)
        bar = chat.verticalScrollBar()
        assert bar.value() == bar.maximum() > 0
        latest = next(label for label in chat.findChildren(QLabel) if label.text() == "100")
        assert latest.visibleRegion().intersects(latest.rect())
        previous = bar.maximum()
        chat.update_stream("stream\n" * 100)
        QTest.qWait(100)
        assert bar.value() == bar.maximum() > previous
        bar.setValue(bar.maximum() // 2)
        position = bar.value()
        chat.update_stream("stream\n" * 140)
        QTest.qWait(100)
        assert bar.value() == position
        chat.findChild(ToolCard).head.click()
        QTest.qWait(100)
        assert bar.value() == position
        window._load_chat()
        QTest.qWait(100)
        assert bar.value() == position, (bar.value(), position, bar.maximum(), previous)
        assert chat.latest_button.isVisible()
        chat.latest_button.click()
        assert bar.value() == bar.maximum()
        assert not chat.latest_button.isVisible()
        window.hide()
    app.processEvents()


if __name__ == "__main__":
    asyncio.run(exercise_windows(sys.argv[1] == "create"))
