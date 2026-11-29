from __future__ import annotations

import asyncio
import threading
from dataclasses import dataclass, field
from typing import Any, Callable

from agent_workbench.domain.entities import utc_now


@dataclass(frozen=True)
class RuntimeEvent:
    kind: str
    session_id: str | None = None
    data: dict[str, Any] = field(default_factory=dict)
    timestamp: str = field(default_factory=utc_now)


Listener = Callable[[RuntimeEvent], None]


class EventBus:
    """In-process event fan-out for the Qt layer and audit hooks.

    All runtime emits happen on the asyncio/Qt thread, but the bus tolerates
    emits from worker threads by hopping back to the captured loop.
    """

    def __init__(self, loop: asyncio.AbstractEventLoop | None = None):
        self._listeners: list[Listener] = []
        self._loop = loop
        self._lock = threading.RLock()

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def subscribe(self, listener: Listener) -> None:
        with self._lock:
            if listener not in self._listeners:
                self._listeners.append(listener)

    def unsubscribe(self, listener: Listener) -> None:
        with self._lock:
            if listener in self._listeners:
                self._listeners.remove(listener)

    def emit(self, kind: str, session_id: str | None = None, **data: Any) -> None:
        event = RuntimeEvent(kind=kind, session_id=session_id, data=data)
        loop = self._loop
        if loop is not None and loop.is_running() and threading.get_ident() != loop._thread_id:  # type: ignore[attr-defined]
            loop.call_soon_threadsafe(self._dispatch, event)
        else:
            self._dispatch(event)

    def _dispatch(self, event: RuntimeEvent) -> None:
        with self._lock:
            listeners = list(self._listeners)
        for listener in listeners:
            try:
                listener(event)
            except Exception as exc:  # noqa: BLE001
                # A broken UI listener must never take down a running turn.
                import sys
                print(f"[EventBus] listener error: {type(exc).__name__}: {exc}", file=sys.stderr)
