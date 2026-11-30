"""Integration: ErrorCard + interrupted bubble wired into the real windows.

Real ``AppService`` + SQLite + real Qt widgets; no live model. The async fixture
lets ``create_session`` start its session worker on the running pytest loop;
no model call is awaited. The runtime persistence seam (the worker writing the
queued prompt when a turn starts) is substituted in the continue test through
the real repo.
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox

from agent_workbench.application.service import AppService
from agent_workbench.domain.entities import ModelConfig
from agent_workbench.runtime.events import RuntimeEvent
from agent_workbench.ui.bridge import UiBridge
from agent_workbench.ui.components import MessageWidget
from agent_workbench.ui.main_window_v2 import MainWindowV2


@pytest.fixture
async def env(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_WORKBENCH_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    QApplication.instance() or QApplication([])
    service = AppService.create()
    model = service.save_model(ModelConfig("", "Int", "openai", "", "local"))
    session = service.create_session(name="Int session", model_config_id=model.id)
    yield service, session
    await service.shutdown()


def _seed(service, session, *, turn_id: str = "turn-1", partial_saved: bool = True) -> dict:
    service.repo.turns.create(
        turn_id=turn_id, session_id=session.id, trigger="user", status="failed",
    )
    service.repo.messages.add(
        message_id="m-user", session_id=session.id, turn_id=turn_id,
        role="user", kind="text", content="帮我写个脚本",
    )
    service.repo.messages.add(
        message_id="m-partial", session_id=session.id, turn_id=turn_id,
        role="assistant", kind="text", content="部分回复，未完成",
        metadata={
            "interrupted": True,
            "partial": True,
            "turn_status": "interrupted",
            "finish_reason": "RateLimit",
            "turn_id": turn_id,
        },
    )
    payload = {
        "category": "RateLimit",
        "code": "429",
        "http_status": 429,
        "request_id": "req-abc-123",
        "retryable": True,
        "partial_text_saved": partial_saved,
        "partial_chars": 6,
        "title_zh": "触发突发保护",
        "explanation_zh": "请求过于频繁，请稍后再试",
        "turn_id": turn_id,
        "session_id": session.id,
        "provider": "openai",
        "model": "gpt-test",
    }
    service.repo.turn_errors.add(session.id, turn_id, payload)
    return payload


def _open_window(service, session) -> tuple[MainWindowV2, UiBridge]:
    bridge = UiBridge(service.event_bus)
    window = MainWindowV2(service, bridge)
    window._current_session_id = session.id
    window._load_chat()
    QApplication.processEvents()
    return window, bridge


# 1. Restored latest error card appears on open, with stored fields + badge ----


async def test_error_card_restored_on_open(env):
    service, session = env
    _seed(service, session)
    window, bridge = _open_window(service, session)
    try:
        cards = window.workbench.chat.error_cards()
        assert len(cards) == 1
        card = cards[0]
        diag = card.payload_dict()
        assert diag["request_id"] == "req-abc-123"
        assert diag["category"] == "RateLimit"
        texts = [lbl.text() for lbl in card.findChildren(QLabel)]
        assert any("触发突发保护" in text for text in texts)

        bubbles = window.workbench.chat.findChildren(MessageWidget)
        partial = [b for b in bubbles if b.interrupted]
        assert len(partial) == 1
        assert hasattr(partial[0], "continue_btn")
    finally:
        bridge.close()
        window.close()


# 2. Duplicate turn_error events produce one card ------------------------------


async def test_turn_error_event_dedup(env):
    service, session = env
    _seed(service, session)
    window, bridge = _open_window(service, session)
    try:
        payload = {
            "category": "Auth",
            "code": "401",
            "request_id": "req-dup",
            "title_zh": "认证失败",
            "turn_id": "turn-2",
            "session_id": session.id,
        }
        for _ in range(2):
            window._dispatch(
                RuntimeEvent(
                    kind="turn_error",
                    session_id=session.id,
                    data={"turn_id": "turn-2", "payload": payload},
                )
            )
        QApplication.processEvents()
        cards = [
            c for c in window.workbench.chat.error_cards()
            if c.payload_dict().get("turn_id") == "turn-2"
        ]
        assert len(cards) == 1
    finally:
        bridge.close()
        window.close()


# 3. adapter_retry shows attempt number and wait seconds on the status bar -----


async def test_adapter_retry_shows_attempt_and_delay(env):
    service, session = env
    bridge = UiBridge(service.event_bus)
    window = MainWindowV2(service, bridge)
    window._current_session_id = session.id
    session_obj = service.get_session(session.id)
    window._load_context(session_obj)
    window._dispatch(
        RuntimeEvent(
            kind="adapter_retry",
            session_id=session.id,
            data={
                "attempt": 2,
                "delay_s": 5,
                "category": "RateLimit",
                "message_zh": "触发突发保护",
            },
        )
    )
    QApplication.processEvents()
    try:
        bar = window.workbench.status_bar
        assert bar.is_shown()
        assert "2" in bar.title_label.text()
        assert "5" in bar.detail_label.text()
    finally:
        bridge.close()
        window.close()


# 4. continue_new_request produces a fresh user message "继续" ----------------


async def test_continue_new_request_sends_fresh_message(env, monkeypatch):
    service, session = env
    _seed(service, session)
    window, bridge = _open_window(service, session)

    # Substitute the runtime persistence seam: the worker normally writes the
    # queued prompt to the repo when the turn starts; no live loop runs here.
    def fake_send(sid: str, text: str) -> None:
        service.repo.messages.add(
            message_id=f"m-cont-{len(service.messages(sid))}",
            session_id=sid,
            turn_id=None,
            role="user",
            kind="text",
            content=text,
            metadata={"continuation_of": "turn-1"},
        )

    monkeypatch.setattr(service, "send_message", fake_send)
    try:
        before = len(service.messages(session.id))
        window._continue_new_request(session.id, "turn-1")
        after = service.messages(session.id)
        assert len(after) == before + 1
        last = after[-1]
        assert last.role == "user"
        assert last.content == "继续"
        assert last.metadata.get("continuation_of") == "turn-1"
    finally:
        bridge.close()
        window.close()


# 5. retry_turn blocked when partial output was saved -------------------------


async def test_retry_turn_blocked_when_partial_saved(env, monkeypatch):
    service, session = env
    _seed(service, session, partial_saved=True)
    window, bridge = _open_window(service, session)

    sent: list[str] = []
    warnings: list[tuple[str, str]] = []

    class _RecordingMessageBox:
        # ``QMessageBox.warning`` is modal: it spins a nested event loop and
        # never returns without a click, which hangs the whole suite. Record
        # the call instead so the guard is asserted, not bypassed.
        @staticmethod
        def warning(parent, title, text, *args, **kwargs):
            warnings.append((title, text))
            return 0

    monkeypatch.setattr(service, "send_message", lambda sid, text: sent.append(text))
    monkeypatch.setattr(
        "agent_workbench.ui.main_window_v2.QMessageBox", _RecordingMessageBox
    )
    try:
        window._retry_turn(session.id, "turn-1")
        assert sent == []
        assert [title for title, _ in warnings] == ["无法自动重试"]
    finally:
        bridge.close()
        window.close()
