"""Transport layer: FastAPI REST + WebSocket over the unchanged AppService."""

from __future__ import annotations

__all__ = ["create_app", "main"]


def __getattr__(name: str):
    if name == "create_app":
        from agent_workbench.api.app import create_app

        return create_app
    if name == "main":
        from agent_workbench.api.server import main

        return main
    raise AttributeError(name)