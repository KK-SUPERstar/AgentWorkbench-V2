"""H1 module C — interrupt/partial-output, tool-call boundary, guard wiring,
finalization idempotency over a real local OpenAI-compatible HTTP endpoint.

Real ``AppService`` + ``RuntimeManager`` + SQLite + ``PydanticAIAdapter``; the
only fake is the threaded local SSE server in ``_harness_e2e``.
"""

from __future__ import annotations

import pytest

from agent_workbench.runtime.session_worker import TurnRequest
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

TRANSIENT = {"Connection", "Timeout", "RemoteProtocol", "IncompleteStream", "ServerError"}


def _open(tmp_path, monkeypatch, *, scenario, params=None, workspace=False, guard=None):
    server = MockLLMServer(scenario)
    permissions = {"read": True, "write": False, "terminal": False} if workspace else None
    service, _model, session, events = build_service(
        tmp_path, monkeypatch, base_url=server.base_url, params=params,
        workspace=tmp_path if workspace else None, permissions=permissions,
    )
    if guard:
        service.update_harness_guard_settings(**guard)
    return server, service, session, events


# --- 2. Stream drops after partial text -> INTERRUPTED ----------------------


@pytest.mark.asyncio
async def test_partial_stream_interrupted_persists_partial(tmp_path, monkeypatch):
    server, service, session, events = _open(
        tmp_path, monkeypatch, scenario="partial_stream", params=FAST_RETRY,
    )
    try:
        service.send_message(session.id, "hello")
        turn = await wait_terminal(service, session.id)

        assert turn.status == "interrupted"
        assistant = [m for m in service.messages(session.id) if m.role == "assistant"]
        assert len(assistant) == 1
        meta = assistant[0].metadata or {}
        assert meta["interrupted"] is True
        assert meta["partial"] is True
        assert meta["turn_status"] == "interrupted"
        assert "Hello" in assistant[0].content and "partial" in assistant[0].content

        err = service.latest_turn_error(session.id)
        assert err is not None
        assert err["category"] in TRANSIENT
        assert err["payload"]["chain"]  # exception chain preserved
        assert events_of(events, "assistant_interrupted")
        # No completed-assistant event for an interrupted turn.
        assert events_of(events, "assistant_done") == []
    finally:
        server.stop()
        await service.shutdown()


# --- 3. Chunked framing cut mid-chunk -> IncompleteStream, INTERRUPTED -------


@pytest.mark.asyncio
async def test_chunked_half_interrupted(tmp_path, monkeypatch):
    server, service, session, events = _open(
        tmp_path, monkeypatch, scenario="chunked_half", params=FAST_RETRY,
    )
    try:
        service.send_message(session.id, "hello")
        turn = await wait_terminal(service, session.id)

        assert turn.status == "interrupted"
        assistant = [m for m in service.messages(session.id) if m.role == "assistant"]
        assert len(assistant) == 1
        assert assistant[0].metadata and assistant[0].metadata["interrupted"] is True
        assert "truncated" in assistant[0].content

        err = service.latest_turn_error(session.id)
        assert err is not None
        assert err["category"] in TRANSIENT
        assert events_of(events, "assistant_interrupted")
    finally:
        server.stop()
        await service.shutdown()


# --- 6. Tool call already emitted: no automatic replay -----------------------


@pytest.mark.asyncio
async def test_tool_then_close_does_not_replay(tmp_path, monkeypatch):
    server, service, session, events = _open(
        tmp_path, monkeypatch, scenario="tool_then_close",
        params=FAST_RETRY, workspace=True,
    )
    try:
        service.send_message(session.id, "hello")
        turn = await wait_terminal(service, session.id)

        # The runner must not replay: no adapter_retry event. The SDK may send
        # one continuation request after the local tool result; that is the
        # model loop, not our retry boundary.
        assert events_of(events, "adapter_retry") == []
        tool_rows = service.repo.tool_calls.list_by_turn(turn.id)
        assert len(tool_rows) == 1
        assert tool_rows[0].tool_name.startswith("git_status")

        # No partial text -> FAILED (not INTERRUPTED). A read-only tool creates
        # no reserved external-effect row; uncertainty only marks rows that
        # actually exist, so the effect table stays consistent with the tool row.
        assert turn.status == "failed"
        effects = service.repo.db.query(
            "SELECT status FROM external_effects WHERE turn_id=?", (turn.id,),
        )
        assert effects == []

        err = service.latest_turn_error(session.id)
        assert err is not None
    finally:
        server.stop()
        await service.shutdown()


# --- 8. Guard: repeated same tool blocked; denial visible to the model -------


@pytest.mark.asyncio
async def test_guard_repeat_blocked_records_denied_result(tmp_path, monkeypatch):
    guard = {"repeat_tool_threshold": 2}
    server, service, session, events = _open(
        tmp_path, monkeypatch, scenario="repeat_tool",
        params=FAST_RETRY, workspace=True, guard=guard,
    )
    try:
        service.send_message(session.id, "hello")
        turn = await wait_terminal(service, session.id)

        assert turn.status == "failed"
        guard_events = service.harness_guard_events(session.id)
        blocked = [e for e in guard_events if e["kind"] == "repeat_blocked"]
        assert blocked, "expected at least one repeat_blocked guard event"

        # Denied calls are persisted as denied tool calls and fed back to the
        # model as denied tool results.
        tool_rows = service.repo.tool_calls.list_by_turn(turn.id)
        denied = [r for r in tool_rows if r.status == "denied"]
        assert denied
        assert all(r.result_text for r in denied)
        denied_results = [
            d for d in events_of(events, "tool_result") if d.get("outcome") == "denied"
        ]
        assert denied_results
        assert denied_results[0]["content"]["status"] == "denied"
    finally:
        server.stop()
        await service.shutdown()


@pytest.mark.asyncio
async def test_guard_disabled_passes_through(tmp_path, monkeypatch):
    guard = {"enabled": False}
    server, service, session, events = _open(
        tmp_path, monkeypatch, scenario="repeat_tool",
        params=FAST_RETRY, workspace=True, guard=guard,
    )
    try:
        service.send_message(session.id, "hello")
        turn = await wait_terminal(service, session.id)

        # Guard off: no guard events, no denied tool rows; the mock returns a
        # final text answer after the repeated tool calls.
        assert service.harness_guard_events(session.id) == []
        tool_rows = service.repo.tool_calls.list_by_turn(turn.id)
        assert not [r for r in tool_rows if r.status == "denied"]
        assert turn.status == "completed"
    finally:
        server.stop()
        await service.shutdown()


# --- 10. Finalization is idempotent per turn ---------------------------------


@pytest.mark.asyncio
async def test_double_finalize_writes_partial_message_once(tmp_path, monkeypatch):
    server, service, session, events = _open(
        tmp_path, monkeypatch, scenario="tool_then_close",
        params=FAST_RETRY, workspace=True,
    )
    try:
        service.send_message(session.id, "hello")
        turn = await wait_terminal(service, session.id)

        worker = service.runtime.workers[session.id]
        request = TurnRequest(text="hello", trigger="user")
        before = [m for m in service.messages(session.id) if m.role == "assistant"]
        # Simulate a duplicated finalization for the same turn.
        worker._finalize_error(turn, request, RuntimeError("duplicated finalize"))
        worker._finalize_error(turn, request, RuntimeError("duplicated finalize"))

        after = [m for m in service.messages(session.id) if m.role == "assistant"]
        assert len(after) == len(before)
    finally:
        server.stop()
        await service.shutdown()
