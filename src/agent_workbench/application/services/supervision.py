"""Supervision domain: supervisor profiles, alerts and digests."""

from __future__ import annotations

from agent_workbench.application.service_base import ServiceBase


class SupervisionService(ServiceBase):
    """Owns supervisor configuration and its alert/digest reads."""

    domain = "supervision"

