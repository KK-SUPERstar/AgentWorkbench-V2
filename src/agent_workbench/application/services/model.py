"""Model domain: model configs, agents and web/codex accounts."""

from __future__ import annotations

from agent_workbench.application.service_base import ServiceBase


class ModelService(ServiceBase):
    """Owns model configuration, agent profiles and account lifecycle."""

    domain = "model"

