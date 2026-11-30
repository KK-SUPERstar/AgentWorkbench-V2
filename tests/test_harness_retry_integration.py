"""H1 module C — retry / classification / usage integration over a real local
OpenAI-compatible HTTP endpoint.

Every test drives the real ``AppService`` + real ``RuntimeManager`` + real
SQLite + real ``PydanticAIAdapter`` against a threaded local SSE server; the
only fake is the server itself.
"""

from __future__ import annotations

import pytest

from tests._harness_e2e import MockLLMServer, build_service, events_of, wait_terminal

FAST_RETRY = {
    "retry": {
        "attempts": 2,
        "base_delay_s": 0.01,
        "max_delay_s": 0.01,
        "jitter_ratio": 0.0,
        "respect_retry_after": True,
    }
}


@pytest.mark.asyncio
async def test_connect_refused_failed_no_partial(tmp_path, monkeypatch):
    server = MockLLMServer("ok")
    closed_url = server.base_url
    server.stop()

    service, _model, session, events = build_service(
        tmp_path, monkeypatch, base_url=closed_url, params=FAST_RETRY,
    )
    try:
        service.send_message(session.id, "hello")
        turn = await wait_terminal(service, session.id)

        # Connection refused never reaches the server (request_count stays 0);
        # the retry policy still attempts `attempts` times, emitting one
        # adapter_retry between attempts, then ends FAILED with no partial output.
        assert turn.status == "failed"
        assert server.request_count == 0
        retries = events_of(events, "adapter_retry")
        assert len(retries) == 1
        errors = service.list_turn_errors(session.id)
        assert len(errors) == 1
        err = errors[0]
        assert err["category"] == "Connection"
        assert err["retryable"] is True

        assistant = [m for m in service.messages(session.id) if m.role == "assistant"]
        assert assistant == []
        assert events_of(events, "assistant_interrupted") == []
        latest = service.latest_turn_error(session.id)
        assert latest is not None and latest["turn_id"] == turn.id
    finally:
        await service.shutdown()


@pytest.mark.asyncio
async def test_rate_limit_retries_then_fails(tmp_path, monkeypatch):
    server = MockLLMServer("rate_limit")
    service, _model, session, events = build_service(
        tmp_path, monkeypatch, base_url=server.base_url, params=FAST_RETRY,
    )
    try:
        service.send_message(session.id, "hello")
        turn = await wait_terminal(service, session.id)

        assert turn.status == "failed"
        # attempts == 2, one adapter_retry between the two attempts.
        assert server.request_count == 2
        retries = events_of(events, "adapter_retry")
        assert len(retries) == 1
        assert retries[0]["attempt"] == 1
        err = service.latest_turn_error(session.id)
        assert err is not None
        assert err["category"] in {"RateLimit", "BurstProtection"}
        assert err["retryable"] is True
    finally:
        server.stop()
        await service.shutdown()


@pytest.mark.asyncio
async def test_500_then_success_single_assistant_message(tmp_path, monkeypatch):
    server = MockLLMServer("flip_500")
    params = {"retry": {"attempts": 3, "base_delay_s": 0.01, "max_delay_s": 0.01,
                         "jitter_ratio": 0.0}}
    service, _model, session, events = build_service(
        tmp_path, monkeypatch, base_url=server.base_url, params=params,
    )
    try:
        service.send_message(session.id, "hello")
        turn = await wait_terminal(service, session.id)

        assert turn.status == "completed"
        # Two 500s retried, third request answered normally.
        assert server.request_count == 3
        retries = events_of(events, "adapter_retry")
        assert len(retries) == 2

        assistant = [m for m in service.messages(session.id) if m.role == "assistant"]
        # Exactly one persisted assistant message; no duplicated streamed text.
        assert len(assistant) == 1
        assert assistant[0].content == "Hello world!"
        assert "Hello world!Hello world!" not in assistant[0].content
    finally:
        server.stop()
        await service.shutdown()


@pytest.mark.asyncio
async def test_401_authentication_single_request_auth_expired(tmp_path, monkeypatch):
    server = MockLLMServer("auth_401")
    service, _model, session, events = build_service(
        tmp_path, monkeypatch, base_url=server.base_url, params=FAST_RETRY,
    )
    try:
        service.send_message(session.id, "hello")
        turn = await wait_terminal(service, session.id)

        assert turn.status == "failed"
        # 401 is non-retryable: exactly one request reaches the server.
        assert server.request_count == 1
        err = service.latest_turn_error(session.id)
        assert err is not None
        assert err["category"] == "Authentication"
        actions = [a.get("action") for a in err["payload"].get("recovery_actions", [])]
        assert "reauthenticate" in actions

        updated = service.get_session(session.id)
        assert updated.connection_state == "auth_expired"
        assert err["payload"].get("request_id") == "req-401-e2e"
    finally:
        server.stop()
        await service.shutdown()


@pytest.mark.asyncio
async def test_success_records_real_usage(tmp_path, monkeypatch):
    server = MockLLMServer("ok")
    service, _model, session, _events = build_service(
        tmp_path, monkeypatch, base_url=server.base_url, params=FAST_RETRY,
    )
    try:
        service.send_message(session.id, "hello")
        turn = await wait_terminal(service, session.id)
        assert turn.status == "completed"

        summary = service.harness_budget_summary("session", session.id)
        # SSE carries an explicit usage block, so token numbers must match it.
        assert summary["requests"] >= 1
        assert summary["input_tokens"] == 10
        assert summary["output_tokens"] == 4

        provider_summary = service.harness_budget_summary("provider", "openai")
        assert provider_summary["requests"] >= 1
        assert provider_summary["input_tokens"] == 10
        model_summary = service.harness_budget_summary("model", "openai:local-model")
        assert model_summary["requests"] >= 1
        assert model_summary["output_tokens"] == 4
    finally:
        server.stop()
        await service.shutdown()
