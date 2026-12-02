"""WS /events kinds 枚举校验与事件注册表契约（P2）。

- ?kinds= 只接受 events.catalog 登记的事件类型，未知类型以 4404 拒绝并留痕。
- 不传 kinds 时不过滤（向后兼容：Web 前端 WsClient 不使用该参数）。
- EVENT_KINDS 必须与 catalog 登记全集一致（唯一登记处原则）。
"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from agent_workbench.api.events import EVENT_KINDS
from agent_workbench.api.routers import ws as ws_router
from agent_workbench.events.catalog import CATALOG


def _app() -> FastAPI:
    app = FastAPI()

    async def _serve(websocket, session_id, kinds):
        await websocket.accept()

    hub = MagicMock()
    hub.serve = AsyncMock(side_effect=_serve)
    app.state.rt = MagicMock(
        token="ws-test-token",
        log=MagicMock(),
        hub=hub,
    )
    app.include_router(ws_router.router)
    return app


def _connect(app: FastAPI, query: str = "token=ws-test-token"):
    """连上 WS 并容忍服务端正常/拒绝关闭（handler 结束即 1000，拒绝即 44xx）。

    TestClient 必须作为上下文管理器使用，否则 portal 线程在多测试间不清理会挂起。
    """
    with TestClient(app) as client:
        try:
            with client.websocket_connect(f"/events?{query}"):
                pass
        except WebSocketDisconnect:
            pass
    return app.state.rt


def test_known_kinds_pass_through_to_hub():
    rt = _connect(_app(), "token=ws-test-token&kinds=turn_started,tool_call")
    rt.hub.serve.assert_called_once()
    assert rt.hub.serve.call_args[0][2] == {"turn_started", "tool_call"}


def test_no_kinds_param_means_no_filter():
    rt = _connect(_app())
    rt.hub.serve.assert_called_once()
    assert rt.hub.serve.call_args[0][2] is None


def test_unknown_kinds_rejected_with_4404():
    rt = _connect(_app(), "token=ws-test-token&kinds=turn_started,bogus_kind")
    rt.hub.serve.assert_not_called()
    rt.log.write.assert_any_call(
        "comm", "ws_rejected", level="warn", reason="unknown_kinds",
        kinds=["bogus_kind"],
    )


def test_missing_token_rejected_with_4401():
    rt = _connect(_app(), "")
    rt.hub.serve.assert_not_called()
    rt.log.write.assert_any_call("comm", "ws_rejected", level="warn", reason="token")


def test_event_kinds_registry_matches_catalog():
    assert EVENT_KINDS == frozenset(CATALOG)
