from unittest.mock import Mock

import pytest
from PySide6.QtWidgets import QApplication

from agent_workbench.domain.entities import Session
from agent_workbench.runtime.events import EventBus
from agent_workbench.ui.bridge import UiBridge
from agent_workbench.ui.execution_status_bar import (
    COMPLETED,
    FAILED,
    GENERATING,
    IDLE,
    STOPPING,
    THINKING,
    TOOL_RUNNING,
    FloatingExecutionStatusBar,
)


@pytest.fixture
def env():
    app = QApplication.instance() or QApplication([])
    bus = EventBus()
    bridge = UiBridge(bus)
    bar = FloatingExecutionStatusBar(bridge)
    # 模拟窗口 _on_event 转发：组件自身不订阅总线。
    bridge.event_received.connect(bar.feed)
    yield bar, bridge, bus
    bar.close()
    bridge.close()
    app.processEvents()


def _session(
    sid="a",
    name="Alpha",
    adapter="pydantic_ai",
    snapshot_name="",
    status="running",
) -> Session:
    return Session(
        id=sid,
        name=name,
        model_config_id="",
        model_snapshot={"display_name": "model"},
        adapter_type=adapter,
        agent_snapshot={"name": snapshot_name},
        status=status,
    )


def test_turn_started_maps_to_thinking(env):
    bar, _, bus = env
    session = _session("a")
    bar.set_session(session)
    bus.emit("turn_started", session.id, turn_id="t1")
    assert bar.current_state() == THINKING
    assert bar.is_shown()


def test_first_delta_maps_to_generating(env):
    bar, _, bus = env
    session = _session("a")
    bar.set_session(session)
    bus.emit("turn_started", session.id, turn_id="t1")
    bus.emit("assistant_delta", session.id, turn_id="t1", text="hello")
    assert bar.current_state() == GENERATING
    assert bar.is_shown()


def test_tool_call_running_and_tool_result_reverts(env):
    bar, _, bus = env
    session = _session("a")
    bar.set_session(session)
    bus.emit("turn_started", session.id, turn_id="t1")
    bus.emit("assistant_delta", session.id, turn_id="t1", text="hi")
    bus.emit(
        "tool_call",
        session.id,
        turn_id="t1",
        tool_call={"call_id": "c1", "tool_name": "shell", "args": {"cmd": "ls"}},
    )
    assert bar.current_state() == TOOL_RUNNING
    bus.emit(
        "tool_result",
        session.id,
        turn_id="t1",
        tool_call={"call_id": "c1", "tool_name": "shell", "args": {}},
    )
    assert bar.current_state() == GENERATING


def test_completed_shows_then_hides_on_timer(env):
    bar, _, bus = env
    session = _session("a")
    bar.set_session(session)
    bus.emit("turn_started", session.id, turn_id="t1")
    bus.emit("assistant_delta", session.id, turn_id="t1", text="hi")
    bus.emit("turn_finished", session.id, turn_id="t1", status="completed")
    assert bar.current_state() == COMPLETED
    assert bar.is_shown()
    assert bar._done_timer.isActive()
    assert bar._done_timer.interval() == 2500
    bar._on_done_timer()
    assert not bar.is_shown()


def test_failed_state_is_retained(env):
    bar, _, bus = env
    session = _session("a")
    bar.set_session(session)
    bus.emit("turn_started", session.id, turn_id="t1")
    bus.emit("turn_finished", session.id, turn_id="t1", status="failed", error="boom")
    assert bar.current_state() == FAILED
    assert bar.is_shown()
    # 后续 idle 状态事件不清除 FAILED（保留到新 turn / 关闭）。
    bus.emit("session_status", session.id, status="idle")
    assert bar.current_state() == FAILED


def test_bridge_stop_state_maps_to_stopping(env):
    bar, bridge, bus = env
    session = _session("a")
    bar.set_session(session)
    bus.emit("turn_started", session.id, turn_id="t1")
    stop = Mock(return_value=True)
    bridge.request_stop(session.id, stop)
    assert bridge.is_stopping(session.id)
    assert bar.current_state() == STOPPING


def test_other_session_events_do_not_render(env):
    bar, bridge, bus = env
    bar.set_session(_session("a", status="idle"))
    bus.emit("turn_started", "b", turn_id="t1")
    assert bar.current_state() == IDLE
    assert not bar.is_shown()

    bar2 = FloatingExecutionStatusBar(bridge)
    bar2.set_session(_session("b", status="idle"))
    bus.emit("turn_started", "a", turn_id="t2")
    assert bar2.current_state() == IDLE
    bar2.close()


def test_switching_session_restores_cached_state(env):
    bar, _, bus = env
    sa = _session("a", status="running")
    sb = _session("b", status="idle")
    bar.set_session(sa)
    bus.emit("turn_started", sa.id, turn_id="t1")
    bus.emit(
        "tool_call",
        sa.id,
        turn_id="t1",
        tool_call={"call_id": "c1", "tool_name": "shell", "args": {}},
    )
    assert bar.current_state() == TOOL_RUNNING
    bar.set_session(sb)
    assert bar.current_state() == IDLE
    bar.set_session(sa)
    assert bar.current_state() == TOOL_RUNNING


def test_agent_name_resolution_fallback(env):
    bar, _, _ = env
    s1 = _session("a", snapshot_name="Snap Agent")
    bar.set_session(s1)
    assert bar._states["a"]["agent"] == "Snap Agent"

    s2 = _session("b", name="Named Agent", snapshot_name="")
    bar.set_session(s2)
    assert bar._states["b"]["agent"] == "Named Agent"

    s3 = _session("c", name="", adapter="codex", snapshot_name="")
    bar.set_session(s3)
    assert bar._states["c"]["agent"] == "Codex Agent"

    s4 = _session("d", name="", adapter="web_playwright", snapshot_name="")
    bar.set_session(s4)
    assert bar._states["d"]["agent"] == "Web Agent"


def test_long_tool_name_elides_and_tooltip_keeps_full_text(env):
    bar, _, bus = env
    session = _session("a")
    bar.set_session(session)
    long_name = "tool_" + "x" * 60
    long_path = "y" * 60
    bus.emit("turn_started", session.id, turn_id="t1")
    bus.emit(
        "tool_call",
        session.id,
        turn_id="t1",
        tool_call={"call_id": "c1", "tool_name": long_name, "args": {"path": long_path}},
    )
    assert "…" in bar.detail_label.text()
    assert long_name in bar.toolTip()
    assert long_path in bar.toolTip()


def test_codex_approval_does_not_enter_waiting_state(env):
    bar, _, bus = env
    session = _session("a")
    bar.set_session(session)
    bus.emit("turn_started", session.id, turn_id="t1")
    bus.emit(
        "codex_approval",
        session.id,
        turn_id="t1",
        decision="granted",
        summary="allow",
    )
    assert bar.current_state() == THINKING
    assert all(v["state"] != "waiting_approval" for v in bar._states.values())


def test_subscription_count_does_not_grow_on_session_switch(env):
    bar, bridge, bus = env
    listeners_before = len(bus._listeners)
    bar.set_session(_session("a", status="running"))
    bar.set_session(_session("b", status="idle"))
    bar.set_session(_session("a", status="running"))
    assert len(bus._listeners) == listeners_before
    # 状态条自身不持有总线订阅；切会话不重复连接停止信号。
    assert not hasattr(bar, "_event_bus")
    assert bar._bridge is bridge
