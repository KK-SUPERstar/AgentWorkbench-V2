"""Collaboration domain: collaborations, edges, subscriptions and signals."""

from __future__ import annotations

from agent_workbench.application.service_base import ServiceBase


class CollaborationService(ServiceBase):
    """Owns multi-session collaboration lifecycle and subscription fan-out."""

    domain = "collaboration"

