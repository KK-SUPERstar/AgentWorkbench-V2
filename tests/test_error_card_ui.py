"""ErrorCard + interrupted message bubble UI tests.

Real ``classify()`` payloads (httpx status errors, sqlite/Permission/ValueError),
real Qt widgets and the real ``QClipboard``. No service / model layer is started.
"""

from __future__ import annotations

import os
import sqlite3

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import httpx
import pytest
from PySide6.QtWidgets import QApplication, QLabel

from agent_workbench.providers.errors import classify
from agent_workbench.ui.components import ErrorCard, MessageWidget


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


_CREATED: list[ErrorCard] = []
_WIDGETS: list[MessageWidget] = []


@pytest.fixture(autouse=True)
def _cleanup_cards():
    yield
    for card in _CREATED:
        if card._countdown_timer is not None:
            card._countdown_timer.stop()
        card.deleteLater()
    for widget in _WIDGETS:
        widget.deleteLater()
    _CREATED.clear()
    _WIDGETS.clear()
    QApplication.processEvents()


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


def _build_card(exc: BaseException, **extra) -> tuple[ErrorCard, object]:
    # Classify inside an except block so traceback_text is a real stack.
    try:
        raise exc
    except type(exc) as caught:
        err = classify(caught, provider="openai", model="gpt-x", session_id="s1", turn_id="t1")
    payload = err.to_dict()
    payload.setdefault("turn_status", "failed")
    payload.setdefault("partial_text_saved", False)
    payload.setdefault("partial_chars", 0)
    payload.update(extra)
    card = ErrorCard(payload)
    _CREATED.append(card)
    return card, err


# --- 1. Every classified category renders Chinese + preserves English -------


def test_all_categories_render_chinese_and_keep_raw(app):
    cases = [
        _status_error(401, headers={"x-request-id": "req-401"}),
        _status_error(429, body={"error": {"type": "rate_limit_exceeded"}}, headers={"Retry-After": "3"}),
        _status_error(500),
        httpx.RemoteProtocolError("peer closed ... incomplete chunked read"),
        sqlite3.OperationalError("database is locked"),
        PermissionError("access denied"),
        ValueError("something unrecognized"),
    ]
    for exc in cases:
        card, err = _build_card(exc)
        payload = card.payload_dict()
        assert payload["title_zh"], err.category
        assert payload["explanation_zh"], err.category
        assert payload["suggestions_zh"], err.category
        # Raw layer keeps the English original and exception type.
        assert payload["message_raw"]
        assert payload["exception_type"]
        assert err.exception_type in payload["message_raw"]


# --- 2. Request ID extraction / missing fallback ----------------------------


def test_request_id_shown_when_present(app):
    card, _ = _build_card(_status_error(401, headers={"x-request-id": "req-abc-123"}))
    card._toggle_diag(True)
    texts = [lbl.text() for lbl in card.findChildren(QLabel)]
    assert any("req-abc-123" in text for text in texts)
    assert "req-abc-123" in card._full_text()


def test_missing_request_id_shown_not_provided(app):
    card, _ = _build_card(ValueError("plain failure"))
    card._toggle_diag(True)
    texts = [lbl.text() for lbl in card.findChildren(QLabel)]
    assert any("未提供" in text for text in texts)
    assert "未提供" in card._full_text()


# --- 3. Recovery actions dispatched by kind --------------------------------


def test_401_has_no_retry_actions(app):
    card, _ = _build_card(_status_error(401))
    actions = card.rendered_actions()
    assert "reauthenticate" in actions
    assert "open_settings" in actions
    assert "retry" not in actions
    assert "retry_after" not in actions
    assert "continue_stream" not in actions


def test_429_retry_after_countdown_ticks(app):
    card, _ = _build_card(
        _status_error(429, body={"error": {"type": "rate_limit_exceeded"}}, headers={"Retry-After": "3"}),
        retry_after_s=3,
    )
    actions = card.rendered_actions()
    assert "retry_after" in actions
    assert card.countdown_seconds() == 3
    assert card._countdown_timer is not None and card._countdown_timer.isActive()
    # Real tick: one second elapses, the counter drops; reaches zero -> enabled.
    retry_btn = next(
        w for w in card.findChildren(type(card._action_button("x")))
        if "s" in w.text()
    )
    card._tick_retry_after(retry_btn, "等待后重试")
    assert card.countdown_seconds() == 2
    for _ in range(2):
        card._tick_retry_after(retry_btn, "等待后重试")
    assert card.countdown_seconds() == 0
    assert retry_btn.isEnabled()


def test_context_length_offers_compress_context(app):
    body = {"error": {"message": "This model's maximum context length is 128000 tokens"}}
    card, _ = _build_card(_status_error(400, body=body))
    actions = card.rendered_actions()
    assert "compress_context" in actions
    assert "continue_stream" not in actions


def test_incomplete_stream_offers_continue(app):
    card, _ = _build_card(httpx.RemoteProtocolError("incomplete chunked read"))
    actions = card.rendered_actions()
    assert "continue_stream" in actions


# --- 4. Copy buttons write the right clipboard content ---------------------


def test_copy_chinese_writes_explanation(app):
    card, _ = _build_card(_status_error(401))
    card._copy(card._chinese_text())
    clipboard = QApplication.clipboard().text()
    assert "认证失败" in clipboard
    assert "API Key" in clipboard or "凭据" in clipboard


def test_copy_raw_writes_english_and_type(app):
    card, err = _build_card(_status_error(500, headers={"x-request-id": "req-500"}))
    card._copy(card._raw_text())
    clipboard = QApplication.clipboard().text()
    assert err.exception_type in clipboard
    assert "http_500" in clipboard or "500" in clipboard
    assert "req-500" in clipboard


def test_copy_full_writes_traceback_and_request_id(app):
    card, _ = _build_card(_status_error(500, headers={"x-request-id": "req-500"}))
    card._copy(card._full_text())
    clipboard = QApplication.clipboard().text()
    assert "Traceback" in clipboard
    assert "req-500" in clipboard


# --- 5. Degraded payload: only message_raw ----------------------------------


def test_minimal_payload_no_crash(app):
    card = ErrorCard({"message_raw": "boom: ValueError something broke"})
    _CREATED.append(card)
    assert card.rendered_actions() == []
    assert "ValueError" in card._raw_text()
    card.show()
    QApplication.processEvents()


# --- 6. Secrets redacted on screen and in clipboard ------------------------


def test_secrets_redacted_in_card_and_clipboard(app):
    card, _ = _build_card(_status_error(401, headers={"x-request-id": "req-secret-check"}))
    payload = card.payload_dict()
    payload["message_raw"] = (
        "Authorization: Bearer abc1234567890XYZ; Cookie: session=zzz9876; "
        "sk-leaked1234567890; connect https://admin:hunter2@db.example.com/x"
    )
    card = ErrorCard(payload)
    _CREATED.append(card)
    card._toggle_raw(True)
    card._toggle_diag(True)
    on_screen = " ".join(lbl.text() for lbl in card.findChildren(QLabel))
    card._copy(card._full_text())
    clipboard = QApplication.clipboard().text()

    for secret in ("abc1234567890XYZ", "zzz9876", "sk-leaked1234567890", "hunter2", "admin:hunter2"):
        assert secret not in on_screen, secret
        assert secret not in clipboard, secret
    # Classification info survives redaction.
    assert "401" in clipboard
    assert "req-secret-check" in clipboard


# --- 7. Interrupted message bubble ------------------------------------------


def test_interrupted_bubble_shows_badge_and_continue(app):
    mw = MessageWidget("assistant", "partial answer", metadata={"interrupted": True})
    _WIDGETS.append(mw)
    assert mw.interrupted is True
    assert hasattr(mw, "continue_btn")
    texts = [lbl.text() for lbl in mw.findChildren(QLabel)]
    assert any("已中断" in text for text in texts)
    assert mw.continue_btn.text()


def test_normal_bubble_has_no_interrupted_badge(app):
    mw = MessageWidget("assistant", "complete answer")
    _WIDGETS.append(mw)
    assert mw.interrupted is False
    assert not hasattr(mw, "continue_btn")
