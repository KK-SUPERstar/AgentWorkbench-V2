"""Regression tests for _append_note silent exception swallowing fix (P1 #1).

Prove-It pattern: these tests fail before the fix (no error event, no log,
no failure counter) and pass after.
"""

from __future__ import annotations

import asyncio
import dataclasses
import logging
from unittest.mock import MagicMock

import pytest

from agent_workbench.runtime.session_worker import SessionWorker


@dataclasses.dataclass
class _FakeMessage:
    message_id: str
    session_id: str
    turn_id: str | None
    role: str
    kind: str
    content: str


def _make_worker(repo: MagicMock) -> SessionWorker:
    return SessionWorker(
        session_id="sess-test",
        repo=repo,
        bus=MagicMock(),
        event_bus=MagicMock(),
        conversations=MagicMock(),
        credentials=MagicMock(),
        manager=MagicMock(),
        inference_semaphore=asyncio.Semaphore(1),
    )


# AC-1 Happy path
def test_happy_path_emits_message_added_no_error():
    repo = MagicMock()
    repo.messages.add.return_value = _FakeMessage(
        message_id="msg-1", session_id="sess-test", turn_id=None,
        role="system", kind="note", content="hello",
    )
    worker = _make_worker(repo)
    worker._append_note("hello")

    added = [c for c in worker.event_bus.emit.call_args_list if c.args[0] == "message_added"]
    errors = [c for c in worker.event_bus.emit.call_args_list if c.args[0] == "error"]
    assert len(added) == 1
    assert len(errors) == 0
    assert worker._note_write_failures == 0


# AC-2 Error path
def test_error_path_emits_error_event_and_logs(caplog):
    repo = MagicMock()
    repo.messages.add.side_effect = RuntimeError("db locked")
    worker = _make_worker(repo)
    with caplog.at_level(logging.ERROR, logger="agent_workbench.runtime.session_worker"):
        worker._append_note("hello")

    errors = [c for c in worker.event_bus.emit.call_args_list if c.args[0] == "error"]
    assert len(errors) == 1
    error_msg = errors[0].kwargs["message"]
    assert "db locked" in error_msg
    assert any("NOTE" in r.message and "写入失败" in r.message for r in caplog.records)
    assert worker._note_write_failures == 1


# AC-3 Edge case — counter increments
def test_failure_counter_increments_on_repeated_failures():
    repo = MagicMock()
    repo.messages.add.side_effect = RuntimeError("db locked")
    worker = _make_worker(repo)
    worker._append_note("first")
    assert worker._note_write_failures == 1
    worker._append_note("second")
    assert worker._note_write_failures == 2
    worker._append_note("third")
    assert worker._note_write_failures == 3


# AC-4 Non-functional — redact prevents key leakage
def test_api_key_redacted_in_log_and_event(caplog):
    repo = MagicMock()
    repo.messages.add.side_effect = RuntimeError("auth failed key sk-test1234567890abcdef")
    worker = _make_worker(repo)
    with caplog.at_level(logging.ERROR, logger="agent_workbench.runtime.session_worker"):
        worker._append_note("hello")

    errors = [c for c in worker.event_bus.emit.call_args_list if c.args[0] == "error"]
    assert len(errors) == 1
    error_msg = errors[0].kwargs["message"]
    assert "sk-test1234567890abcdef" not in error_msg
    for record in caplog.records:
        assert "sk-test1234567890abcdef" not in record.getMessage()
