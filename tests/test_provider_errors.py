from __future__ import annotations

import asyncio
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import httpx
import httpx2
import pytest

from agent_workbench.providers.errors import (
    AgentError,
    classify,
    extract_provider_code,
    extract_request_id,
    is_cancellation,
)


def _status_error(status: int, body: dict | None = None, headers: dict | None = None) -> httpx.HTTPStatusError:
    request = httpx.Request("GET", "https://api.example.com/v1/chat")
    response = httpx.Response(status, request=request, json=body)
    for name, value in (headers or {}).items():
        response.headers[name] = value
    try:
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        return exc
    raise AssertionError("raise_for_status did not raise")


def _assert_common(error: AgentError) -> None:
    assert error.message_raw
    assert error.exception_type
    assert error.chain, "exception chain must be preserved"
    assert error.traceback_text
    assert error.title_zh
    assert error.explanation_zh
    assert error.causes_zh
    assert error.suggestions_zh
    assert error.recovery_actions


def test_connect_error_classified_as_connection():
    exc = httpx.ConnectError("connection refused")
    error = classify(exc, provider="deepseek", model="deepseek-v4-pro", session_id="s1", turn_id="t1")
    assert error.category == "Connection"
    assert error.code == "connect_error"
    assert error.retryable is True
    assert error.http_status is None
    assert error.provider == "deepseek"
    assert error.model == "deepseek-v4-pro"
    assert error.session_id == "s1"
    assert error.turn_id == "t1"
    _assert_common(error)


def test_read_timeout_classified_as_timeout():
    exc = httpx.ReadTimeout("read timed out")
    error = classify(exc)
    assert error.category == "Timeout"
    assert error.code == "http_timeout"
    assert error.retryable is True
    _assert_common(error)


def test_incomplete_chunked_stream_classified_separately():
    exc = httpx.RemoteProtocolError(
        "peer closed connection without sending complete message body (incomplete chunked read)"
    )
    error = classify(exc)
    assert error.category == "IncompleteStream"
    assert error.code == "incomplete_chunked"
    assert error.retryable is True
    _assert_common(error)


def test_generic_remote_protocol_classified_as_protocol():
    exc = httpx.RemoteProtocolError("unexpected end of data")
    error = classify(exc)
    assert error.category == "RemoteProtocol"
    assert error.code == "remote_protocol"
    _assert_common(error)


@pytest.mark.parametrize(
    "status,category,code,retryable",
    [
        (401, "Authentication", "http_401", False),
        (403, "Authorization", "http_403", False),
        (404, "ModelNotFound", "http_404", False),
        (429, "RateLimit", "http_429", True),
        (500, "ServerError", "http_500", True),
        (503, "ServerError", "http_503", True),
    ],
)
def test_http_status_mapping(status, category, code, retryable):
    error = classify(_status_error(status))
    assert error.category == category
    assert error.code == code
    assert error.http_status == status
    assert error.retryable is retryable
    _assert_common(error)


def test_400_context_length_detected_from_body():
    body = {"error": {"message": "This model's maximum context length is 128000 tokens", "type": "invalid_request_error"}}
    error = classify(_status_error(400, body=body))
    assert error.category == "ContextLength"
    assert error.code == "http_400_context"
    assert error.retryable is False
    _assert_common(error)


def test_400_content_filter_detected_from_body():
    body = {"error": {"message": "Request blocked by content_filter policy", "type": "invalid_request_error"}}
    error = classify(_status_error(400, body=body))
    assert error.category == "ContentFilter"
    assert error.code == "http_400_content_filter"
    _assert_common(error)


def test_429_quota_distinguished_from_rate_limit():
    body = {"error": {"message": "insufficient_quota: billing balance exhausted", "type": "billing_error"}}
    error = classify(_status_error(429, body=body))
    assert error.category == "Quota"
    assert error.retryable is False
    _assert_common(error)


def test_429_burst_protection_with_retry_after():
    body = {"error": {"type": "rate_limit_exceeded"}}
    error = classify(_status_error(429, body=body, headers={"Retry-After": "1"}))
    assert error.category == "BurstProtection"
    assert error.retryable is True
    _assert_common(error)


def test_sqlite_error_classified_as_database():
    exc = sqlite3.OperationalError("database is locked")
    error = classify(exc)
    assert error.category == "Database"
    assert error.code == "database_error"
    _assert_common(error)


def test_permission_error_classified_as_permission():
    exc = PermissionError("access denied")
    error = classify(exc)
    assert error.category == "Permission"
    _assert_common(error)


def test_os_error_classified_as_workspace():
    exc = OSError("no such file or directory")
    error = classify(exc)
    assert error.category == "Workspace"
    _assert_common(error)


def test_adapter_internal_runtime_error_classified_as_adapter():
    exc = RuntimeError("模型运行结束但没有返回最终结果")
    error = classify(exc)
    assert error.category == "Adapter"
    assert error.code == "adapter_internal"
    _assert_common(error)


def test_unknown_exception_keeps_type_and_message():
    exc = ValueError("something unrecognized")
    error = classify(exc)
    assert error.category == "Unknown"
    assert error.title_zh == "未知错误"
    assert "ValueError" in error.exception_type
    assert "something unrecognized" in error.message_raw
    _assert_common(error)


def test_is_cancellation():
    assert is_cancellation(asyncio.CancelledError()) is True
    assert is_cancellation(httpx.ConnectError("x")) is False


def test_extract_request_id_header_priority():
    headers = httpx.Headers({
        "x-request-id": "req-1",
        "cf-ray": "ray-2",
        "x-amzn-requestid": "amzn-3",
    })
    assert extract_request_id(headers) == "req-1"

    # x-amzn-requestid precedes cf-ray in the documented priority order.
    headers = httpx.Headers({"cf-ray": "ray-2", "x-amzn-requestid": "amzn-3"})
    assert extract_request_id(headers) == "amzn-3"

    headers = httpx.Headers({"cf-ray": "ray-2"})
    assert extract_request_id(headers) == "ray-2"

    headers = httpx.Headers({"x-amzn-requestid": "amzn-3"})
    assert extract_request_id(headers) == "amzn-3"


def test_extract_request_id_body_fallback():
    assert extract_request_id(None, body={"request_id": "body-req-1"}) == "body-req-1"
    assert extract_request_id(None, body={"id": "body-id-1"}) == "body-id-1"
    assert extract_request_id(None, body={"error": {"request_id": "err-req-1"}}) == "err-req-1"
    assert extract_request_id(None, body=None) is None


def test_extract_provider_code():
    assert extract_provider_code({"error": {"code": "invalid_api_key"}}) == "invalid_api_key"
    assert extract_provider_code({"error": {"type": "rate_limit_exceeded"}}) == "rate_limit_exceeded"
    assert extract_provider_code({"code": "quota_exceeded"}) == "quota_exceeded"
    assert extract_provider_code(None) is None


def test_to_dict_redacts_secret_and_round_trips():
    exc = ValueError("api key sk-abcdefghijklmnop1234 leaked")
    error = classify(exc)
    data = error.to_dict()
    assert "sk-abcdefghijklmnop1234" not in data["message_raw"]
    assert "[REDACTED]" in data["message_raw"]
    restored = AgentError.from_dict(data)
    assert restored.category == data["category"]
    assert restored.exception_type == data["exception_type"]
    assert restored.retryable == data["retryable"]


def test_local_http_429_real_request_extracts_request_id_and_respects_retry_after():
    from agent_workbench.providers.retry import RetryPolicy, backoff_delay

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(429)
            self.send_header("x-request-id", "local-req-429")
            self.send_header("Retry-After", "1")
            self.send_header("content-type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"error": {"type": "rate_limit_exceeded"}}')

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}/v1/chat"
        real_error: httpx.HTTPStatusError | None = None
        with httpx.Client(timeout=5.0) as client:
            try:
                client.get(url).raise_for_status()
            except httpx.HTTPStatusError as exc:
                real_error = exc
        assert real_error is not None
        error = classify(real_error, response=real_error.response)
        assert error.category in {"RateLimit", "BurstProtection"}
        assert error.request_id == "local-req-429"

        policy = RetryPolicy(base_delay_s=0.1, max_delay_s=2.0, jitter_ratio=0.0)
        delay = backoff_delay(1, policy, retry_after=1.0)
        assert delay >= 1.0  # Retry-After wins over the computed backoff
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


# --- httpx2: the SDK flavor the pydantic-ai 0.77 Anthropic provider uses ---


def _httpx2_status_error() -> httpx2.HTTPStatusError:
    req = httpx2.Request("POST", "http://127.0.0.1/x")
    resp = httpx2.Response(
        429,
        headers={"retry-after": "2", "x-request-id": "req_2"},
        request=req,
        json={"error": {"code": "rate_limit_exceeded"}},
    )
    try:
        resp.raise_for_status()
    except httpx2.HTTPStatusError as exc:
        return exc
    raise AssertionError("raise_for_status did not raise")


def test_httpx2_connect_error_classified():
    error = classify(httpx2.ConnectError("connection refused"))
    assert error.category == "Connection"
    assert error.code == "connect_error"
    assert error.retryable is True
    _assert_common(error)


def test_httpx2_read_timeout_classified():
    error = classify(httpx2.ReadTimeout("read timed out"))
    assert error.category == "Timeout"
    assert error.code == "http_timeout"
    _assert_common(error)


def test_httpx2_incomplete_chunked_stream_classified():
    exc = httpx2.RemoteProtocolError(
        "peer closed connection without sending complete message body (incomplete chunked read)"
    )
    error = classify(exc)
    assert error.category == "IncompleteStream"
    assert error.code == "incomplete_chunked"
    _assert_common(error)


def test_httpx2_sse_error_is_incomplete_stream():
    error = classify(httpx2.SSEError("stream ended before event"))
    assert error.category == "IncompleteStream"
    assert error.code == "sse_incomplete"
    _assert_common(error)


def test_httpx2_transport_errors_are_remote_protocol():
    for exc in (httpx2.ReadError("reset by peer"), httpx2.DecodingError("bad bytes")):
        error = classify(exc)
        assert error.category == "RemoteProtocol"
        assert error.code == "transport_error"
        _assert_common(error)


def test_httpx2_http_status_error_extracts_fields():
    exc = _httpx2_status_error()
    error = classify(exc, response=exc.response)
    assert error.category == "BurstProtection"
    assert error.http_status == 429
    assert error.request_id == "req_2"
    assert error.provider_code == "rate_limit_exceeded"
    assert error.retryable is True
    _assert_common(error)


def test_httpx2_headers_share_extract_interface():
    headers = httpx2.Headers({"x-request-id": "h2-req"})
    assert extract_request_id(headers) == "h2-req"


async def test_httpx2_real_local_500_request_classified_as_server_error():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(500)
            self.send_header("x-request-id", "h2-local-500")
            self.send_header("content-type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"error": {"message": "internal failure"}}')

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}/v1/chat"
        real_error: httpx2.HTTPStatusError | None = None
        async with httpx2.AsyncClient(timeout=5.0) as client:
            try:
                (await client.get(url)).raise_for_status()
            except httpx2.HTTPStatusError as exc:
                real_error = exc
        assert real_error is not None
        error = classify(real_error, response=real_error.response)
        assert error.category == "ServerError"
        assert error.code == "http_500"
        assert error.request_id == "h2-local-500"
        assert error.retryable is True
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
