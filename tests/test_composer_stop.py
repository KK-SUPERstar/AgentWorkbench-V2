from unittest.mock import Mock

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from agent_workbench.runtime.events import EventBus
from agent_workbench.ui.bridge import UiBridge
from agent_workbench.ui.components import Composer
from agent_workbench.ui.i18n import t


@pytest.fixture
def running():
    app = QApplication.instance() or QApplication([])
    bus = EventBus()
    bridge = UiBridge(bus)
    stop = Mock(return_value=True)
    composer = Composer()
    composer.bind_stop(bridge, stop)
    composer.set_activity("a", True)
    yield composer, stop, bus
    composer.close()
    bridge.close()
    app.processEvents()


def test_first_click_and_input_do_not_stop(running):
    composer, stop, _ = running
    composer.send.click()
    assert composer.send.text() == t("确认停止？", "Confirm stop?")
    QTest.mouseClick(composer.input.viewport(), Qt.MouseButton.LeftButton)
    QTest.keyClicks(composer.input, "draft")
    QTest.keyClick(composer.input, Qt.Key.Key_Return)
    assert composer.input.toPlainText() == "draft"
    stop.assert_not_called()


def test_second_click_requests_stop(running):
    composer, stop, _ = running
    composer.send.click()
    composer.set_activity("a", True)
    composer.send.click()
    stop.assert_called_once_with("a")
    assert composer.send.text() == t("停止中", "Stopping")


def test_confirmation_expires_without_stopping(running):
    composer, stop, _ = running
    composer.send.click()
    QTest.qWait(3100)
    assert composer.send.text() == t("停止", "Stop")
    composer.send.click()
    stop.assert_not_called()


def test_pending_stop_blocks_repeated_clicks_until_finished(running):
    composer, stop, bus = running
    for _ in range(4):
        composer.send.click()
    stop.assert_called_once_with("a")
    assert not composer.send.isEnabled()
    bus.emit("turn_finished", "a")
    composer.set_activity("a", False)
    assert composer.send.isEnabled()
    assert not composer.send.text()
    assert not composer.send.icon().isNull()


def test_switch_discards_confirmation_and_preserves_pending_session(running):
    composer, stop, _ = running
    composer.send.click()
    composer.set_activity("b", True)
    composer.send.click()
    stop.assert_not_called()
    composer.send.click()
    composer.set_activity("a", True)
    assert composer.send.text() == t("停止", "Stop")
    composer.set_activity("b", True)
    composer.send.click()
    stop.assert_called_once_with("b")
    assert not composer.send.isEnabled()
