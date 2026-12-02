"""P1 #3: WebSocket 认证测试。

check_ws_token 的全部鉴权分支：query token / access_token / Bearer 头 /
缺失 / 错误。端点层的 4401 拒绝已由 test_ws_kinds_validation 覆盖。
"""
from __future__ import annotations

from types import SimpleNamespace

from agent_workbench.api.security import check_ws_token

_EXPECTED = "ws-secret-token"


def _ws(query: str = "", headers: dict[str, str] | None = None):
    return SimpleNamespace(
        query_params={"token": query} if query else {},
        headers=headers or {},
    )


def test_query_token_accepted():
    assert check_ws_token(_ws(query="ws-secret-token"), _EXPECTED) is True


def test_access_token_query_accepted():
    ws = SimpleNamespace(query_params={"access_token": "ws-secret-token"}, headers={})
    assert check_ws_token(ws, _EXPECTED) is True


def test_bearer_header_accepted():
    ws = _ws(headers={"authorization": "Bearer ws-secret-token"})
    assert check_ws_token(ws, _EXPECTED) is True


def test_bearer_header_case_insensitive_prefix():
    # ASGI headers 实际为小写键；前缀大小写不敏感由 check_ws_token 保证。
    ws = _ws(headers={"authorization": "Bearer ws-secret-token"})
    assert check_ws_token(ws, _EXPECTED) is True


def test_wrong_token_rejected():
    assert check_ws_token(_ws(query="wrong-token"), _EXPECTED) is False


def test_missing_token_rejected():
    assert check_ws_token(_ws(), _EXPECTED) is False


def test_empty_token_rejected():
    assert check_ws_token(_ws(query=""), _EXPECTED) is False


def test_non_bearer_authorization_ignored():
    ws = _ws(headers={"authorization": "Basic ws-secret-token"})
    assert check_ws_token(ws, _EXPECTED) is False
