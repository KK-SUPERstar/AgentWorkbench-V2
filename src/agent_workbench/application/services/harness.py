"""Harness governance reads: tool capabilities, index status, turn errors.

First real slice of R2.1. Only read-only methods moved; no SQL moved yet
(``list_turn_errors`` stays in ``service.py`` until R2.3 owns the query).
"""

from __future__ import annotations

import dataclasses
from typing import Any

from agent_workbench.application.service_base import ServiceBase
from agent_workbench.tools.registry import default_registry


class HarnessService(ServiceBase):
    """Engine capability surface consumed by the Flutter harness pages."""

    domain = "harness"

    def harness_tool_capabilities(self) -> dict[str, Any]:
        """Registered tools and sources, with executability kept explicit.

        The UI must never present a registered-but-unavailable source as a
        working switch, so counts are computed separately and every row keeps
        its own ``executable`` flag and ``boundary`` text.
        """
        registry = default_registry()
        tools = registry.describe()
        sources = [dataclasses.asdict(source) for source in registry.sources()]
        executable = [tool for tool in tools if tool["executable"]]
        return {
            "items": tools,
            "sources": sources,
            "counts": {
                "registered": len(tools),
                "executable": len(executable),
                "local_executable": sum(1 for tool in executable if tool["source"] == "local"),
                "sources": len(sources),
                "unavailable_sources": sum(1 for source in sources if not source["executable"]),
            },
        }

    def harness_index_status(self, session_id: str) -> dict[str, Any]:
        """Index coverage plus live build state for one session's workspace."""
        from agent_workbench.tools.file_index import index_for

        session = self.repo.sessions.get(session_id)
        if session is None:
            raise KeyError(f"session not found: {session_id}")
        workspace = session.workspace_path
        if not workspace:
            return {
                "available": False,
                "reason": "workspace_not_set",
                "session_id": session_id,
                "index": None,
                "build": None,
            }
        index = index_for(workspace)
        status = index.status()
        return {
            "available": True,
            "session_id": session_id,
            "workspace": workspace,
            "index": status,
            "build": self.runtime.index_builder.state_for(workspace),
        }

    def latest_turn_error(self, session_id: str) -> dict[str, Any] | None:
        return self.repo.turn_errors.latest_for_session(session_id)

