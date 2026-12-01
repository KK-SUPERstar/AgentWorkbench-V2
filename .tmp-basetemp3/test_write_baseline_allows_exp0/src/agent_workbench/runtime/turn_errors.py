"""Turn-level control-flow errors shared by worker / lifecycle / pipeline.

Kept in its own module so the three collaborators can reference the type
without importing each other (R2.5 removes the import cycle).
"""

from __future__ import annotations

from agent_workbench.providers.errors import AgentError


class GuardBlockedError(Exception):
    """Raised after the execution guard fatally blocks the current turn."""

    def __init__(self, error: AgentError):
        super().__init__(error.title_zh)
        self.error = error
