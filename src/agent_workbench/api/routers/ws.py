"""WebSocket event stream."""

from __future__ import annotations

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from agent_workbench.api.logging_setup import trace_scope
from agent_workbench.api.security import check_ws_token
from agent_workbench.api.webboot import validate_local_headers

router = APIRouter()


@router.websocket("/events")
async def events(websocket: WebSocket, session_id: str | None = None, kinds: str | None = None) -> None:
    state = websocket.app.state.rt
    if getattr(state, "web_mode", False):
        reason = validate_local_headers(websocket.headers, tuple(state.allowed_hosts))
        if reason:
            state.log.write("comm", "ws_rejected", level="warn", reason=reason)
            await websocket.close(code=4403)
            return
    if getattr(state, "web_mode", False):
        reason = validate_local_headers(websocket.headers, tuple(state.allowed_hosts))
        if reason:
            state.log.write("comm", "ws_rejected", level="warn", reason=reason)
            await websocket.close(code=4403)
            return
    if not check_ws_token(websocket, state.token):
        state.log.write("comm", "ws_rejected", level="warn", reason="token")
        await websocket.close(code=4401)
        return
    kind_set = {k.strip() for k in kinds.split(",") if k.strip()} if kinds else None
    try:
        with trace_scope():
            await state.hub.serve(websocket, session_id, kind_set)
    except WebSocketDisconnect:
        state.log.write("comm", "ws_disconnect", session_id=session_id)
    except Exception as exc:  # noqa: BLE001
        state.log.write("comm", "ws_error", level="error", error=f"{type(exc).__name__}: {exc}")
        state.log.write("crash", "ws_crash", level="error", error=f"{type(exc).__name__}: {exc}")