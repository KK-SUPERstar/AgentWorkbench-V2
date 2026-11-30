from __future__ import annotations

from agent_workbench.utils.redact import (
    redact,
    redact_error_payload,
    redact_obj,
)


# --- Authorization header / bare bearer -----------------------------------


def test_authorization_bearer_header_redacted():
    text = 'Authorization: Bearer sk-secretvalue123456'
    out = redact(text)
    assert "sk-secretvalue123456" not in out
    assert "Bearer" in out
    assert "[REDACTED]" in out


def test_authorization_basic_header_redacted():
    out = redact("Authorization: Basic QWxhZGRpbjpvcGVuIHNlc2FtZQ==")
    assert "QWxhZGRpbjpvcGVuIHNlc2FtZQ==" not in out
    assert "Basic" in out
    assert "[REDACTED]" in out


def test_authorization_token_header_redacted():
    out = redact("Authorization: Token tok_abcdef1234567890")
    assert "tok_abcdef1234567890" not in out
    assert "Token" in out


def test_bare_bearer_token_redacted():
    out = redact("error: Bearer abc1234567890 token rejected")
    assert "abc1234567890" not in out
    assert "[REDACTED]" in out


# --- Cookies ----------------------------------------------------------------


def test_cookie_header_redacted_whole_value():
    out = redact("Cookie: session=abc123; csrf=def456; lang=zh")
    assert "session=abc123" not in out
    assert "csrf=def456" not in out
    assert "Cookie:" in out
    assert "[REDACTED]" in out


def test_set_cookie_header_redacted():
    out = redact("Set-Cookie: refresh_token=zzz9876; Path=/; HttpOnly")
    assert "refresh_token=zzz9876" not in out
    assert "Set-Cookie:" in out


# --- Key/value: JSON and query string --------------------------------------


def test_json_key_values_redacted():
    payload = {
        "password": "hunter2",
        "passwd": "pw-123",
        "pwd": "short",
        "secret": "supersecret",
        "token": "tok-1234567890",
        "api_key": "key-1234567890",
        "apikey": "key-0987654321",
    }
    out = redact_obj(payload)
    for key in ("password", "passwd", "pwd", "secret", "token", "api_key", "apikey"):
        assert out[key] == "[REDACTED]", key
    # Keys are preserved.
    assert list(out.keys()) == list(payload.keys())


def test_query_string_key_values_redacted():
    out = redact("GET /v1/chat?password=abc123&token=def456&model=gpt-4")
    assert "abc123" not in out
    assert "def456" not in out
    assert "model=gpt-4" in out


def test_key_value_quoted_json_redacted():
    out = redact('{"api_key": "sk-quoted123456789", "model": "gpt-4"}')
    assert "sk-quoted123456789" not in out
    assert '"api_key"' in out
    assert "gpt-4" in out


# --- URL embedded credentials ----------------------------------------------


def test_url_embedded_credentials_redacted():
    out = redact("connect to https://admin:hunter2@db.example.com:5432/x")
    assert "admin:hunter2" not in out
    assert "https://" in out
    assert "db.example.com" in out
    assert "[REDACTED]@" in out


# --- Vendor key prefixes ----------------------------------------------------


def test_vendor_key_prefixes_redacted():
    cases = [
        ("AKIAIOSFODNN7EXAMPLE", "AKIAIOSFODNN7EXAMPLE"),
        ("ASIAIOSFODNN7EXAMPLE", "ASIAIOSFODNN7EXAMPLE"),
        ("ghp_abcdefghijklmnopqrstuvwxyz123456", "ghp_abcdefghijklmnopqrstuvwxyz123456"),
        ("github_pat_11ABCDEFG0abcdefghijklmnopqrstuvwxyz", "github_pat_11ABCDEFG0abcdefghijklmnopqrstuvwxyz"),
        ("xoxb-1234567890-abcdefghij", "xoxb-1234567890-abcdefghij"),
        ("sk-legacy123456789", "sk-legacy123456789"),
        ("ark-legacy123456789", "ark-legacy123456789"),
        ("AIzaSyA1234567890abcdefghijklmno", "AIzaSyA1234567890abcdefghijklmno"),
    ]
    for text, secret in cases:
        out = redact(text)
        assert secret not in out, text
        assert "[REDACTED]" in out, text


# --- Negative cases: classification info must survive ------------------------


def test_http_status_codes_preserved():
    text = "HTTP 401 Unauthorized; rate limit 429; server 500 internal error"
    out = redact(text)
    assert "401" in out
    assert "429" in out
    assert "500" in out


def test_provider_error_code_preserved():
    out = redact("invalid_api_key: your key is not valid")
    assert "invalid_api_key" in out


def test_plain_prose_not_redacted():
    text = "The model replied about token usage in this turn"
    assert redact(text) == text


def test_redact_none_returns_none():
    assert redact(None) is None


def test_redact_empty_string():
    assert redact("") == ""


# --- Idempotency -------------------------------------------------------------


def test_redaction_is_idempotent():
    text = 'Authorization: Bearer abc1234567890; password="hunter2"; sk-repeat123456789'
    once = redact(text)
    twice = redact(once)
    assert once == twice


# --- Nested structures and payload guard ------------------------------------


def test_redact_obj_nested_dict_and_list():
    value = {
        "nested": {"token": "tok-1234567890", "ok": "visible"},
        "items": [{"secret": "sec-1234567890"}, "plain"],
    }
    out = redact_obj(value)
    assert out["nested"]["token"] == "[REDACTED]"
    assert out["nested"]["ok"] == "visible"
    assert out["items"][0]["secret"] == "[REDACTED]"
    assert out["items"][1] == "plain"


def test_redact_error_payload_is_deep_copy_and_keeps_original():
    original = {
        "message_raw": "token=tok-1234567890 leaked",
        "http_status": 401,
        "request_id": "req-1",
        "chain": ["password=hunter2 in setup"],
        "nested": {"apikey": "key-1234567890"},
    }
    out = redact_error_payload(original)
    assert "tok-1234567890" not in out["message_raw"]
    assert "hunter2" not in out["chain"][0]
    assert out["nested"]["apikey"] == "[REDACTED]"
    assert out["http_status"] == 401
    assert out["request_id"] == "req-1"
    # Original dict must not be mutated.
    assert original["message_raw"] == "token=tok-1234567890 leaked"
    assert original["chain"] == ["password=hunter2 in setup"]
    assert original["nested"]["apikey"] == "key-1234567890"
