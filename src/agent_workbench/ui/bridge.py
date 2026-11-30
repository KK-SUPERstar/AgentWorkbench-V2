from __future__ import annotations

from PySide6.QtCore import QObject, Signal

from agent_workbench.runtime.events import EventBus, RuntimeEvent


class UiBridge(QObject):
    """Queues runtime events onto the Qt thread without importing Qt into runtime."""

    event_received = Signal(object)
    stop_state_changed = Signal(str)

    def __init__(self, event_bus: EventBus):
        super().__init__()
        self._event_bus = event_bus
        self._stopping: set[str] = set()
        self.event_received.connect(self._track_stop)
        self._event_bus.subscribe(self._on_event)

    def _on_event(self, event: RuntimeEvent) -> None:
        self.event_received.emit(event)

    def is_stopping(self, session_id: str) -> bool:
        return session_id in self._stopping

    def request_stop(self, session_id: str, stop_session) -> None:
        if session_id in self._stopping:
            return
        self._stopping.add(session_id)
        self.stop_state_changed.emit(session_id)
        accepted = False
        try:
            accepted = stop_session(session_id)
        finally:
            if not accepted:
                self._clear_stop(session_id)

    def _track_stop(self, event: RuntimeEvent) -> None:
        if event.kind == "turn_finished" or (
            event.kind == "session_status" and event.data.get("status") in ("idle", "failed", "paused", "ended")
        ):
            self._clear_stop(event.session_id)

    def _clear_stop(self, session_id: str) -> None:
        if session_id in self._stopping:
            self._stopping.remove(session_id)
            self.stop_state_changed.emit(session_id)

    def close(self) -> None:
        self._event_bus.unsubscribe(self._on_event)
