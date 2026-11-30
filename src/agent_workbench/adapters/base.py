from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class AdapterEvent:
    kind: str
    data: dict[str, Any] = field(default_factory=dict)


EventHandler = Callable[[AdapterEvent], None]


class AgentAdapter(ABC):
    """Uniform boundary between the runtime and any agent backend.

    API agents (Pydantic AI), future web agents (Playwright) and local
    executors all expose the same five operations. The runtime never imports
    a provider SDK directly.
    """

    def __init__(self) -> None:
        self._handler: EventHandler | None = None
        self._status = "idle"
        self._output = ""

    def set_event_handler(self, handler: EventHandler | None) -> None:
        self._handler = handler

    @property
    def connection_state(self) -> str:
        """Adapter-observed connection state; never inferred from window state."""
        if self._status == "completed":
            return "connected"
        if self._status == "failed":
            return "disconnected"
        return "unknown"

    def _emit(self, kind: str, **data: Any) -> None:
        if self._handler is not None:
            self._handler(AdapterEvent(kind=kind, data=data))

    @abstractmethod
    async def send_message(self, message: str) -> None:
        ...

    @abstractmethod
    async def wait_for_completion(self) -> None:
        ...

    @abstractmethod
    async def get_output(self) -> str:
        ...

    @abstractmethod
    async def get_status(self) -> str:
        ...

    @abstractmethod
    async def cancel(self) -> None:
        ...


class AdapterNotAvailable(RuntimeError):
    pass
