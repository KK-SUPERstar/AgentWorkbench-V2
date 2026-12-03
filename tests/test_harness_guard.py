from __future__ import annotations

import json

import pytest

from agent_workbench.runtime.guard import (
    ExecutionGuard,
    GuardConfig,
)
from agent_workbench.storage.database import Database
from agent_workbench.storage.migrations import apply_migrations
from agent_workbench.storage.repositories import Repository


@pytest.fixture()
def repo(tmp_path):
    db = Database(tmp_path / "test.db")
    apply_migrations(db)
    return Repository(db)


def _guard(repo, **config_overrides) -> ExecutionGuard:
    config = GuardConfig(**config_overrides)
    return ExecutionGuard(repo.db, config=config, session_id="s1", turn_id="t1")


def test_fingerprint_strips_volatile_args_and_is_stable():
    fp_a = ExecutionGuard.tool_fingerprint("read_file", {"path": "a.txt", "timestamp": 1})
    fp_b = ExecutionGuard.tool_fingerprint("read_file", {"path": "a.txt", "nonce": "x"})
    assert fp_a == fp_b
    fp_c = ExecutionGuard.tool_fingerprint("read_file", {"path": "b.txt"})
    assert fp_c != fp_a


def test_repeat_blocked_on_third_same_fingerprint_without_progress(repo):
    guard = _guard(repo, repeat_tool_threshold=3, repeat_window=100)
    args = {"path": "a.txt"}

    first = guard.before_tool("read_file", args, side_effect="read")
    assert first.allowed and first.kind == "allow"
    guard.note_tool_result(first and ExecutionGuard.tool_fingerprint("read_file", args), progressed=False)

    second = guard.before_tool("read_file", args, side_effect="read")
    assert second.allowed
    guard.note_tool_result(ExecutionGuard.tool_fingerprint("read_file", args), progressed=False)

    third = guard.before_tool("read_file", args, side_effect="read")
    assert not third.allowed
    assert third.kind == "repeat_blocked"
    assert third.count == 3
    assert "重复" in third.message_zh or "结果未变化" in third.message_zh

    events = repo.db.query(
        "SELECT * FROM harness_guard_events WHERE kind='repeat_blocked'",
    )
    assert len(events) == 1


def test_read_only_tool_is_guarded_like_writes(repo):
    guard = _guard(repo, repeat_tool_threshold=2, repeat_window=100)
    args = {"path": "note.md"}
    fp = ExecutionGuard.tool_fingerprint("read_file", args)

    d1 = guard.before_tool("read_file", args, side_effect="read")
    assert d1.allowed
    guard.note_tool_result(fp, progressed=False)

    d2 = guard.before_tool("read_file", args, side_effect="read")
    assert not d2.allowed and d2.kind == "repeat_blocked"
    # Read-specific explanation mentions already-read / unchanged result.
    assert "读取" in d2.message_zh


def test_repeat_not_blocked_when_progress_reported(repo):
    guard = _guard(repo, repeat_tool_threshold=3, repeat_window=100)
    args = {"path": "a.txt"}
    fp = ExecutionGuard.tool_fingerprint("read_file", args)

    for _ in range(3):
        d = guard.before_tool("read_file", args, side_effect="read")
        assert d.allowed, d.message_zh
        guard.note_tool_result(fp, progressed=True)


def test_repeated_non_file_tools_are_not_blocked(repo):
    guard = _guard(repo, repeat_tool_threshold=2, repeat_window=100)
    args = {"query": "same query"}
    fingerprint = ExecutionGuard.tool_fingerprint("search_files", args)
    for _ in range(10):
        decision = guard.before_tool("search_files", args, side_effect="read")
        assert decision.allowed
        guard.note_tool_result(fingerprint, progressed=False)


def test_total_step_count_does_not_block_distinct_tools(repo):
    guard = _guard(repo, max_steps=2, repeat_tool_threshold=100, no_progress_turns=100)
    decisions = [
        guard.before_tool("shell", {"cmd": f"echo {index}"}, side_effect="command")
        for index in range(100)
    ]
    assert all(decision.allowed for decision in decisions)
    events = repo.db.query("SELECT * FROM harness_guard_events WHERE kind='step_limit'")
    assert events == []


def test_distinct_no_progress_tools_do_not_trigger_generic_loop_block(repo):
    guard = _guard(repo, repeat_tool_threshold=100, no_progress_turns=3)
    # Distinct fingerprints so repetition alone never blocks.
    for i in range(3):
        d = guard.before_tool("search", {"query": f"q{i}"}, side_effect="read")
        assert d.allowed, d.message_zh
        guard.note_turn_progress(False)

    d = guard.before_tool("search", {"query": "q-final"}, side_effect="read")
    assert d.allowed
    events = repo.db.query("SELECT * FROM harness_guard_events WHERE kind='loop_blocked'")
    assert events == []


def test_disabled_guard_passes_everything(repo):
    guard = _guard(repo, enabled=False, repeat_tool_threshold=1, no_progress_turns=1, max_steps=1)
    for i in range(5):
        d = guard.before_tool("read_file", {"path": "x.txt"}, side_effect="read")
        assert d.allowed and d.kind == "allow"
    events = repo.db.query("SELECT COUNT(*) AS n FROM harness_guard_events")
    assert events[0]["n"] == 0


def test_checkpoint_write_read_clear_and_truncation(repo):
    guard = _guard(repo)
    cid = guard.write_checkpoint("s1", "t1", 1, {"step": 1, "note": "started"})
    assert cid
    latest = guard.latest_checkpoint("s1", "t1")
    assert latest is not None
    assert latest["step"] == 1
    assert latest["state"]["note"] == "started"

    # Oversize state > 64 KB must be truncated and flagged.
    huge = {"blob": "x" * (128 * 1024)}
    guard.write_checkpoint("s1", "t1", 2, huge)
    latest = guard.latest_checkpoint("s1", "t1")
    assert latest["step"] == 2
    assert latest["state"].get("truncated") is True

    cleared = guard.clear_checkpoints("s1", "t1")
    assert cleared >= 2
    assert guard.latest_checkpoint("s1", "t1") is None


def test_checkpoint_disabled_returns_empty_id(repo):
    guard = _guard(repo, checkpoints_enabled=False)
    assert guard.write_checkpoint("s1", "t1", 1, {"a": 1}) == ""


def test_from_params_falls_back_on_illegal_values():
    cfg = GuardConfig.from_params({"guard": {"max_steps": "not-a-number", "enabled": "yes"}})
    assert cfg.max_steps == 0
    assert cfg.enabled is True
    cfg2 = GuardConfig.from_params({"guard": {"enabled": False, "max_steps": 7}})
    assert cfg2.enabled is False and cfg2.max_steps == 7
    cfg3 = GuardConfig.from_params(None)
    assert cfg3.enabled is True and cfg3.repeat_tool_threshold == 3


def test_guard_events_detail_is_redacted(repo):
    guard = _guard(repo, repeat_tool_threshold=2, repeat_window=100)
    args = {"path": "a.txt", "api_key": "sk-secretvalue1234567890"}
    d1 = guard.before_tool("read_file", args, side_effect="read")
    guard.note_tool_result(ExecutionGuard.tool_fingerprint("read_file", args), progressed=False)
    d2 = guard.before_tool("read_file", args, side_effect="read")
    assert not d2.allowed
    row = repo.db.query_one("SELECT detail_json FROM harness_guard_events ORDER BY rowid DESC")
    detail = json.loads(row["detail_json"])
    assert "sk-secretvalue1234567890" not in json.dumps(detail)
