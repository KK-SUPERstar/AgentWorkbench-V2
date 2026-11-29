from __future__ import annotations

from PySide6.QtCore import QObject, Signal

from agent_workbench.runtime.events import EventBus, RuntimeEvent


class UiBridge(QObject):
    """Queues runtime events onto the Qt thread without importing Qt into runtime."""

    event_received = Signal(object)

    def __init__(self, event_bus: EventBus):
        super().__init__()
        self._event_bus = event_bus
        self._event_bus.subscribe(self._on_event)

    def _on_event(self, event: RuntimeEvent) -> None:
        self.event_received.emit(event)

    def close(self) -> None:
        self._event_bus.unsubscribe(self._on_event)
