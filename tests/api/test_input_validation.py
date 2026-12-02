"""P3 输入校验回归：memory 搜索 q 长度上限与 Web 账号 URL 格式。"""
from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from agent_workbench.api.deps import get_service
from agent_workbench.api.routers import memory as memory_router
from agent_workbench.api.schemas import GroupCreatePayload, WebAccountPayload


def _memory_app() -> FastAPI:
    app = FastAPI()
    app.include_router(memory_router.router)

    class _StubService:
        def search_memory(self, q, space_kind=None):
            return [{"id": "e1", "q": q}]

    app.dependency_overrides[get_service] = lambda: _StubService()
    return app


def test_memory_search_q_length_capped():
    client = TestClient(_memory_app())
    resp = client.get("/memory/search", params={"q": "x" * 201})
    assert resp.status_code == 422
    resp = client.get("/memory/search", params={"q": "x" * 200})
    assert resp.status_code == 200


def test_web_account_url_requires_http_scheme():
    with pytest.raises(ValidationError):
        WebAccountPayload(label="wb", url="not-a-url")
    with pytest.raises(ValidationError):
        WebAccountPayload(label="wb", url="ftp://openwebui.example.com")
    payload = WebAccountPayload(label="wb", url="https://openwebui.example.com")
    assert payload.url == "https://openwebui.example.com"


def test_new_group_defaults_to_message_handoff():
    payload = GroupCreatePayload(name="chat", member_agent_ids=["a", "b"])
    assert payload.handoff == "message"
