"""Bearer-token auth for the local REST/WS surface.

The server listens on 127.0.0.1 and the frontend injects a random token at
process start. Rejecting unauthenticated calls keeps other local processes from
driving an Agent runtime that has filesystem and shell tools.
"""

from __future__ import annotations

import hmac
import secrets

from fastapi import Header, HTTPException, Query, WebSocket


def new_token() -> str:
    return secrets.token_urlsafe(32)


def check_bearer(authorization: str | None, expected: str) -> bool:
    if not authorization or not authorization.lower().startswith("bearer "):
        return False
    provided = authorization.split(" ", 1)[1].strip()
    return hmac.compare_digest(provided, expected)


def make_http_dependency(expected_token: str):
    async def dependency(authorization: str | None = Header(default=None)) -> None:
        if not check_bearer(authorization, expected_token):
            raise HTTPException(status_code=401, detail="invalid or missing token")

    return dependency


def check_ws_token(websocket: WebSocket, expected_token: str) -> bool:
    token = websocket.query_params.get("token") or websocket.query_params.get("access_token")
    if not token:
        header = websocket.headers.get("authorization")
        if header and header.lower().startswith("bearer "):
            token = header.split(" ", 1)[1].strip()
    return bool(token) and hmac.compare_digest(token, expected_token)


def token_query(token: str = Query(default="")) -> str:
    return token