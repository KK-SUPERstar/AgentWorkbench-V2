"""Shared constructor and registry for the R2 application services."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from agent_workbench.runtime.events import EventBus
from agent_workbench.storage.repositories import Repository


class ServiceBase:
    """Common dependencies. Everything else must be passed explicitly.

    Services receive the repository and the runtime facade, never the routers
    and never :class:`~agent_workbench.application.service.ApplicationService`,
    so the dependency graph stays acyclic.
    """

    #: Human-readable domain name; used by tests and diagnostics only.
    domain = "base"

    def __init__(
        self,
        *,
        repo: Repository,
        runtime: Any | None = None,
        event_bus: EventBus | None = None,
    ) -> None:
        self.repo = repo
        self.runtime = runtime
        self.event_bus = event_bus


@dataclass(frozen=True)
class Services:
    """The seven application services, in dependency order."""

    session: Any
    task: Any
    memory: Any
    collaboration: Any
    supervision: Any
    model: Any
    harness: Any

    def as_dict(self) -> dict[str, Any]:
        return {
            "session": self.session,
            "task": self.task,
            "memory": self.memory,
            "collaboration": self.collaboration,
            "supervision": self.supervision,
            "model": self.model,
            "harness": self.harness,
        }
