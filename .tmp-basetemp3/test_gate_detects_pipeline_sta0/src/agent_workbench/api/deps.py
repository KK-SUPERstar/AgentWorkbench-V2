"""FastAPI dependencies shared by routers."""

from __future__ import annotations

from fastapi import Request

from agent_workbench.api.state import RuntimeState


def get_state(request: Request) -> RuntimeState:
    return request.app.state.rt


def get_service(request: Request):
    return request.app.state.rt.service


def get_log(request: Request):
    return request.app.state.rt.log