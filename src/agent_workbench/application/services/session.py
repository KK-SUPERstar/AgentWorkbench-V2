"""Session domain: sessions, messages, permissions, workspace, lifecycle."""

from __future__ import annotations

from agent_workbench.application.service_base import ServiceBase


class SessionService(ServiceBase):
    """Owns session CRUD, message fan-out and workspace/permission state.

    Skeleton in R2.1: method bodies live in ``application/service.py`` until the
    R2.2 batch moves them here unchanged.
    """

    domain = "session"

