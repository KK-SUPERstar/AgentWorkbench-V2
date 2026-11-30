from __future__ import annotations

import asyncio
import random
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import httpx
import pytest

from agent_workbench.providers.errors import classify
from agent_workbench.providers.retry import (
    ProviderLimiters,
    RetryExhausted,
    RetryPolicy,
    SideEffectState,
    TokenBucket,
    backoff_delay,
    run_with_retry,
    should_retry,
)


# ---------------------------------------------------------------------------
# Policy + backoff
# ---------------------------------------------------------------------------


def test_retry_policy_defaults():
    policy = RetryPolicy.from_params({})
    assert policy.attempts == 3
    assert policy.base_delay_s == 0.5
    assert policy.max_delay_s == 8.0
    assert policy.jitter_ratio == 0.2
    assert policy.respect_retry_after is True
    assert policy.cap_total_s == 60.0


def test_retry_policy_overrides_and_invalid_fallback():
    policy = RetryPolicy.from_params({"retry": {"attempts": 5, "base_delay_s": 0.2, "jitter_ratio": 5}})
    assert policy.attempts == 5
    assert policy.base_delay_s == 0.2
    assert policy.jitter_ratio == 1.0  # clamped to [0, 1]

    bad = RetryPolicy.from_params({"retry": {"attempts": "not-a-number", "base_delay_s": -1}})
    assert bad.attempts == 3
    assert bad.base_delay_s == 0.5


def test_backoff_delay_jitter_stays_in_range():
    policy = RetryPolicy(base_delay_s=0.5, max_delay_s=8.0, jitter_ratio=0.2, cap_total_s=60.0)
    rand = random.Random(42)
    for attempt in (1, 2, 3):
        delay = backoff_delay(attempt, policy, rand=rand)
        exp = min(0.5 * (2 ** (attempt - 1)), 8.0)
        assert exp * 0.8 <= delay <= exp * 1.2


def test_backoff_delay_retry_after_wins_and_cap_applies():
    policy = RetryPolicy(base_delay_s=0.1, max_delay_s=2.0, jitter_ratio=0.0, cap_total_s=0.3)
    delay = backoff_delay(1, policy, retry_after=2.0)
    assert 0.3 <= delay <= 0.3  # capped at cap_total_s even though Retry-After was 2s

    no_cap = RetryPolicy(base_delay_s=0.1, max_delay_s=2.0, jitter_ratio=0.0, cap_total_s=60.0)
    assert backoff_delay(1, no_cap, retry_after=2.0) >= 2.0


# ---------------------------------------------------------------------------
# Token bucket
# ---------------------------------------------------------------------------


async def test_token_bucket_real_time_refill():
    bucket = TokenBucket(rate_per_s=50, burst=1)
    loop = asyncio.get_running_loop()
    t0 = loop.time()
    for _ in range(3):
        assert await bucket.acquire()
    elapsed = loop.time() - t0
    # 3 tokens at 50/s, burst 1: roughly 0.04s; generous bounds for CI scheduling.
    assert 0.02 <= elapsed <= 0.15
    assert bucket.available() < 1.0


async def test_token_bucket_try_acquire_and_timeout():
    bucket = TokenBucket(rate_per_s=100, burst=1)
    assert bucket.try_acquire() is True
    assert bucket.try_acquire() is False
    assert await bucket.acquire(timeout=0.05) is True


def test_provider_limiters_share_bucket_per_provider_base_url():
    limiters = ProviderLimiters.instance()
    try:
        b1 = limiters.for_key("openai", "https://api.openai.com/v1", {"rate_limit_per_s": 5, "burst": 2})
        b2 = limiters.for_key("openai", "https://api.openai.com/v1", None)
        assert b1 is b2
        b3 = limiters.for_key("openai", "https://other.example.com/v1", None)
        assert b3 is not b1
    finally:
        limiters.reset_for_tests()


# ---------------------------------------------------------------------------
# should_retry guard
# ---------------------------------------------------------------------------


def test_should_retry_blocks_uncertain_effects():
    error = classify(httpx.ConnectError("refused"))
    assert should_retry(error) is True
    assert should_retry(error, side_effects=SideEffectState(has_uncertain=True)) is False
    assert should_retry(error, side_effects=SideEffectState(has_non_idempotent_write=True)) is False


def test_should_retry_rejects_non_retryable_category():
    error = classify(PermissionError("denied"))
    assert error.category == "Permission"
    assert should_retry(error) is False


# ---------------------------------------------------------------------------
# run_with_retry against a real local HTTP server
# ---------------------------------------------------------------------------


class _SequenceHandler(BaseHTTPRequestHandler):
    sequence: list[int] = [200]
    calls = 0

    def do_GET(self):
        type(self).calls += 1
        status = type(self).sequence[min(type(self).calls - 1, len(type(self).sequence) - 1)]
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"ok": true}')

    def log_message(self, *args):
        pass


@pytest.fixture()
def local_server():
    _SequenceHandler.sequence = [200]
    _SequenceHandler.calls = 0
    server = HTTPServer(("127.0.0.1", 0), _SequenceHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}/v1/chat"
    server.shutdown()
    server.server_close()
    thread.join(timeout=2)


async def test_run_with_retry_succeeds_on_third_attempt(local_server):
    _SequenceHandler.sequence = [500, 500, 200]
    policy = RetryPolicy(attempts=3, base_delay_s=0.01, max_delay_s=0.05, jitter_ratio=0.0)
    limiter = ProviderLimiters.instance().for_key("retry-test", local_server, {"burst": 10})

    async def operation() -> int:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(local_server)
            response.raise_for_status()
            return response.status_code

    result = await run_with_retry(operation, policy=policy, limiter=limiter, classifier=classify)
    assert result == 200
    assert _SequenceHandler.calls == 3


async def test_run_with_retry_refuses_retry_after_uncertain_effect(local_server):
    _SequenceHandler.sequence = [500, 500, 200]
    policy = RetryPolicy(attempts=3, base_delay_s=0.01, jitter_ratio=0.0)
    limiter = ProviderLimiters.instance().for_key("retry-test", local_server, {"burst": 10})

    async def operation() -> int:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(local_server)
            response.raise_for_status()
            return response.status_code

    with pytest.raises(RetryExhausted) as exc_info:
        await run_with_retry(
            operation,
            policy=policy,
            limiter=limiter,
            classifier=classify,
            side_effects=SideEffectState(has_uncertain=True),
        )
    assert _SequenceHandler.calls == 1
    assert exc_info.value.last_error.category == "ServerError"


async def test_run_with_retry_exhausts_when_permanent_error(local_server):
    _SequenceHandler.sequence = [401, 401]
    policy = RetryPolicy(attempts=2, base_delay_s=0.01, jitter_ratio=0.0)
    limiter = ProviderLimiters.instance().for_key("retry-test", local_server, {"burst": 10})

    async def operation() -> int:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(local_server)
            response.raise_for_status()
            return response.status_code

    with pytest.raises(RetryExhausted) as exc_info:
        await run_with_retry(operation, policy=policy, limiter=limiter, classifier=classify)
    assert _SequenceHandler.calls == 1
    assert exc_info.value.last_error.category == "Authentication"
