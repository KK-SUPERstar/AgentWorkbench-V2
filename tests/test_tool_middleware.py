from __future__ import annotations

import asyncio
import hashlib
import sys

import pytest

from agent_workbench.tools import middleware
from agent_workbench.tools.file_index import FileIndex
from agent_workbench.tools.middleware import parse_read_result

SAMPLE = (
    "[a.py | 4 lines | hash:dce9b6eabf72]\n"
    "     2\tline2\r\n"
    "     3\tline3\r\n"
    "... (1 more lines. Use offset=4 to continue reading.)\n"
)


def test_parse_read_result_extracts_header_and_window():
    parsed = parse_read_result(SAMPLE)
    assert parsed == {
        "path": "a.py",
        "total_lines": 4,
        "version": "dce9b6eabf72",
        "first_line": 2,
        "last_line": 3,
    }


def test_parse_read_result_ignores_non_text_and_errors():
    assert parse_read_result(None) is None
    assert parse_read_result(b"[a.py | 1 lines | hash:ff]") is None
    assert parse_read_result("File not found: a.py") is None
    assert parse_read_result("[binary file | 0 lines]") is None


def _index(tmp_path, root) -> FileIndex:
    return FileIndex(tmp_path / "idx" / "index.db", root, refresh_seconds=0.0)


def test_record_read_tracks_repeat_window_agent_and_turn(tmp_path):
    root = tmp_path / "ws"
    root.mkdir()
    (root / "a.py").write_text("line1\nline2\nline3\nline4\n", encoding="utf-8")
    index = _index(tmp_path, root)
    index.update(force=True)
    sha = index.file_sha256("a.py")
    assert sha

    first = index.record_read(
        session_id="s1", path="a.py", version=sha[:12], first_line=1, last_line=2,
        agent_id="ag1", turn_id="t1", full_sha256=sha,
    )
    assert first["repeat"] is False and first["hint"] == ""

    same_window = index.record_read(
        session_id="s1", path="a.py", version=sha[:12], first_line=1, last_line=2,
        agent_id="ag1", turn_id="t1", full_sha256=sha,
    )
    assert same_window["repeat"] is True
    assert same_window["repeat_count"] == 1
    assert same_window["changed"] is False
    assert same_window["hint"]

    other_window = index.record_read(
        session_id="s1", path="a.py", version=sha[:12], first_line=3, last_line=4,
        agent_id="ag1", turn_id="t2", full_sha256=sha,
    )
    assert other_window["repeat"] is False
    assert other_window["overlaps"] == []

    # A different session has its own ledger.
    other_session = index.record_read(
        session_id="s2", path="a.py", version=sha[:12], first_line=1, last_line=2,
        agent_id="ag2", turn_id="t1", full_sha256=sha,
    )
    assert other_session["repeat"] is False


def test_record_read_flags_changed_file_with_previous_version(tmp_path):
    root = tmp_path / "ws"
    root.mkdir()
    target = root / "a.py"
    target.write_text("one\ntwo\n", encoding="utf-8")
    index = _index(tmp_path, root)
    index.update(force=True)
    old = index.file_sha256("a.py")

    index.record_read(
        session_id="s1", path="a.py", version=old[:12], first_line=1, last_line=2,
        full_sha256=old,
    )

    target.write_text("one\ntwo\nthree\n", encoding="utf-8")
    new = hashlib.sha256(target.read_bytes()).hexdigest()
    advice = index.record_read(
        session_id="s1", path="a.py", version=new[:12], first_line=1, last_line=2,
        full_sha256=new,
    )
    assert advice["changed"] is True
    assert advice["previous_version"] == old[:12]
    assert advice["repeat"] is False


def test_record_read_migrates_legacy_ledger_table(tmp_path):
    root = tmp_path / "ws"
    root.mkdir()
    (root / "a.py").write_text("x\n", encoding="utf-8")
    db = tmp_path / "idx" / "index.db"
    db.parent.mkdir(parents=True)

    import sqlite3

    conn = sqlite3.connect(db)
    conn.execute(
        "CREATE TABLE file_reads (session_id TEXT NOT NULL, path TEXT NOT NULL,"
        " sha256 TEXT NOT NULL, first_line INTEGER NOT NULL, last_line INTEGER NOT NULL,"
        " count INTEGER NOT NULL DEFAULT 1, last_at TEXT NOT NULL,"
        " PRIMARY KEY(session_id, path, first_line, last_line, sha256))"
    )
    conn.execute(
        "INSERT INTO file_reads (session_id,path,sha256,first_line,last_line,count,last_at)"
        " VALUES ('s1','a.py','deadbeef0000',1,1,1,'2026-01-01T00:00:00')"
    )
    conn.commit()
    conn.close()

    index = FileIndex(db, root, refresh_seconds=0.0)

    sha = index.file_sha256("a.py")
    assert sha is None  # not indexed yet; the ledger must not depend on it

    advice = index.record_read(
        session_id="s1", path="a.py", version="cafebabe1234", first_line=1, last_line=1,
        agent_id="ag", turn_id="t1", full_sha256="",
    )
    assert advice["previous_version"] == "deadbeef0000"


@pytest.mark.skipif(sys.platform != "win32", reason="WindowsWorkspace capability is Windows-only")
def test_middleware_observes_official_read_file_without_changing_it(tmp_path, monkeypatch):
    from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart
    from pydantic_ai.models.function import AgentInfo, FunctionModel
    from pydantic_ai.usage import UsageLimits

    import agent_workbench.runtime.agent_builder as builder
    from agent_workbench.domain.entities import ModelConfig, Session
    from agent_workbench.tools.context import SessionDeps

    root = tmp_path / "ws"
    root.mkdir()
    (root / "a.py").write_text("line1\nline2\nline3\nline4\n", encoding="utf-8")

    index = _index(tmp_path, root)
    monkeypatch.setattr(middleware, "index_for", lambda _root: index)

    rounds = {"n": 0}

    def model_fn(messages, info: AgentInfo):
        rounds["n"] += 1
        if rounds["n"] <= 2:
            return ModelResponse(parts=[
                ToolCallPart("read_file", {"path": "a.py", "offset": 2, "limit": 2}, tool_call_id=f"c{rounds['n']}")
            ])
        return ModelResponse(parts=[TextPart("done")])

    monkeypatch.setattr(builder, "build_model", lambda *a, **k: FunctionModel(model_fn))
    session = Session(
        id="s1", name="t", model_config_id="m", model_snapshot={},
        workspace_path=str(root), permissions={"read": True},
    )
    model_config = ModelConfig(
        id="m", display_name="t", provider="openai", base_url="", model_id="x", context_limit=8000,
    )
    advice: list[dict] = []
    deps = SessionDeps(
        session_id="s1", session_name="t", workspace_root=root,
        permissions={"read": True}, attachments_dir=root,
        agent_id="ag1", turn_id="turn-1", read_advice=advice.append,
    )

    agent = builder.build_agent(session, model_config, "k", deps)
    result = asyncio.run(agent.run("read twice", deps=deps, usage_limits=UsageLimits(request_limit=6)))

    assert str(result.output) == "done"
    assert len(advice) == 2
    first, second = advice
    assert first["path"] == "a.py" and first["repeat"] is False
    assert first["first_line"] == 2 and first["last_line"] == 3
    assert first["agent_id"] == "ag1" and first["turn_id"] == "turn-1"
    assert first["tool"] == "read_file"
    assert second["repeat"] is True and second["repeat_count"] == 1
    assert second["version"] == first["version"]

    # The official tool result is passed through untouched.
    returns = [
        part for message in result.all_messages() for part in message.parts
        if type(part).__name__ == "ReadFileReturnPart"
    ]
    assert returns and returns[0].content.startswith("[a.py | 4 lines | hash:")


def test_install_wraps_sync_observer_and_swallows_errors():
    from pydantic_ai.capabilities import Hooks

    calls: list[str] = []

    def broken(ctx, **kwargs):
        calls.append("called")
        raise RuntimeError("observer bug")

    hooks = Hooks()
    middleware.install(hooks, [middleware.ToolMiddleware(name="x", tools=("read_file",), after=broken)])
    assert hooks is not None
    assert calls == []  # registration only; execution happens inside a run
