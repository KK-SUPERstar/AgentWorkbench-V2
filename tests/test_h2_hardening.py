"""H2 hardening: format drift, cancellation, freshness, safety, retention."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from agent_workbench.runtime.index_builder import IndexBuildCoordinator
from agent_workbench.tools import file_index as fi
from agent_workbench.tools.context import SessionDeps
from agent_workbench.tools.file_index import FileIndex
from agent_workbench.tools.middleware import parse_read_result
from agent_workbench.tools.workspace_tools import _save_attachment


@pytest.fixture(autouse=True)
def _isolated_data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_WORKBENCH_DATA_DIR", str(tmp_path / "data"))
    fi.close_all()
    yield
    fi.close_all()


def _root(tmp_path: Path, files: int = 3) -> Path:
    root = tmp_path / "ws"
    (root / "src").mkdir(parents=True)
    for i in range(files):
        (root / "src" / f"m{i:03d}.py").write_text(f"def f{i}():\n    return {i}\n", encoding="utf-8")
    return root


# ---------------------------------------------------------------- format drift
OFFICIAL_FULL = (
    "[src/app.py | 120 lines | hash:9a1fd5560147]\n"
    "     1\timport os\n"
    "     2\t\n"
)
OFFICIAL_TAIL = (
    "[a.py | 4 lines | hash:dce9b6eabf72]\n"
    "     2\tline2\r\n"
    "     3\tline3\r\n"
    "... (1 more lines. Use offset=4 to continue reading.)\n"
)


@pytest.mark.parametrize(
    "payload,expected_window,expected_version",
    [
        (OFFICIAL_FULL, (1, 2), "9a1fd5560147"),
        (OFFICIAL_TAIL, (2, 3), "dce9b6eabf72"),
        ("[dir with space/a.py | 1 lines | hash:0000AAAA1111]\n     1\tx\n", (1, 1), "0000aaaa1111"),
        ("[a.py | 0 lines | hash:abcdefabcdef]\n", (0, 0), "abcdefabcdef"),
    ],
)
def test_parse_read_result_accepts_official_variants(payload, expected_window, expected_version):
    parsed = parse_read_result(payload)
    assert parsed is not None
    assert (parsed["first_line"], parsed["last_line"]) == expected_window
    assert parsed["version"] == expected_version


def test_parse_read_result_ignores_unknown_formats_instead_of_guessing():
    # If pydantic-ai changes the header, the ledger must go quiet, not crash.
    assert parse_read_result("[a.py | 4 lines]\n     1\tx\n") is None
    assert parse_read_result("[a.py | 4 lines | hash:]\n     1\tx\n") is None
    assert parse_read_result("[a.py | 4 lines | hash:zzzz]\n     1\tx\n") is None
    assert parse_read_result("1\tx\n2\ty\n") is None
    assert parse_read_result("") is None
    assert parse_read_result(None) is None
    assert parse_read_result(b"[a.py | 4 lines | hash:ffff]") is None


@pytest.mark.skipif(__import__("sys").platform != "win32", reason="WindowsWorkspace capability is Windows-only")
def test_broken_observer_never_breaks_the_read(tmp_path, monkeypatch):
    from pydantic_ai.capabilities import Hooks
    from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart
    from pydantic_ai.models.function import AgentInfo, FunctionModel
    from pydantic_ai.usage import UsageLimits

    import agent_workbench.runtime.agent_builder as builder
    from agent_workbench.domain.entities import ModelConfig, Session
    from agent_workbench.tools import middleware

    root = tmp_path / "ws"
    root.mkdir()
    (root / "a.py").write_text("line1\nline2\n", encoding="utf-8")

    async def boom(*_args, **_kwargs):
        raise RuntimeError("observer exploded")

    hooks = Hooks()
    middleware.install(hooks, [middleware.ToolMiddleware(name="boom", tools=("read_file",), after=boom)])
    monkeypatch.setattr(builder, "build_tool_hooks", lambda _deps: hooks)

    rounds = {"n": 0}

    def model_fn(messages, info: AgentInfo):
        rounds["n"] += 1
        if rounds["n"] == 1:
            return ModelResponse(parts=[ToolCallPart("read_file", {"path": "a.py"}, tool_call_id="c1")])
        return ModelResponse(parts=[TextPart("done")])

    monkeypatch.setattr(builder, "build_model", lambda *a, **k: FunctionModel(model_fn))
    session = Session(
        id="s1", name="t", model_config_id="m", model_snapshot={},
        workspace_path=str(root), permissions={"read": True},
    )
    model_config = ModelConfig(
        id="m", display_name="t", provider="openai", base_url="", model_id="x", context_limit=8000,
    )
    deps = SessionDeps(
        session_id="s1", session_name="t", workspace_root=root,
        permissions={"read": True}, attachments_dir=root,
    )
    agent = builder.build_agent(session, model_config, "k", deps)
    result = asyncio.run(agent.run("read", deps=deps, usage_limits=UsageLimits(request_limit=4)))

    returns = [
        part for message in result.all_messages() for part in message.parts
        if type(part).__name__ == "ReadFileReturnPart"
    ]
    assert returns and "line1" in returns[0].content
    assert str(result.output) == "done"


# -------------------------------------------------------- cancellation/threads
@pytest.mark.asyncio
async def test_cancel_build_marks_state_and_releases_the_lock(tmp_path):
    root = _root(tmp_path, files=600)
    coordinator = IndexBuildCoordinator(_NullBus(), progress_interval=0.0)
    index = fi.index_for(root)

    assert coordinator.schedule(root, "s1") is True
    await asyncio.sleep(0.05)
    await coordinator.close()

    state = coordinator.state_for(root)
    assert state["building"] is False
    assert state["phase"] == "cancelled"

    # The worker thread cannot be interrupted mid-walk; it must still release
    # the update lock so the index stays usable afterwards.
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        result = await asyncio.to_thread(index.update, force=True)
        if not result.throttled:
            break
        await asyncio.sleep(0.1)
    else:
        pytest.fail("update lock was never released after cancellation")

    assert result.total_files == 600
    assert index.status()["files"] == 600


@pytest.mark.asyncio
async def test_close_is_idempotent_and_clears_tasks(tmp_path):
    root = _root(tmp_path, files=5)
    coordinator = IndexBuildCoordinator(_NullBus(), progress_interval=0.0)
    coordinator.schedule(root, "s1")
    await coordinator.close()
    await coordinator.close()
    assert coordinator._tasks == {}


class _NullBus:
    def emit(self, *args, **kwargs):
        return None


# ------------------------------------------------------------------ freshness
def test_same_size_edit_is_reindexed(tmp_path):
    root = tmp_path / "ws"
    root.mkdir()
    target = root / "a.py"
    target.write_text("alpha value\n", encoding="utf-8")
    index = FileIndex(tmp_path / "idx" / "index.db", root, refresh_seconds=0.0)
    index.update(force=True)
    assert index.search("alpha")

    target.write_text("alphb value\n", encoding="utf-8")  # same byte length
    result = index.update(force=True)
    assert result.updated == 1 and result.unchanged == 0
    assert index.search("alphb")
    assert index.search("alpha") == []


def test_plain_update_inside_refresh_window_is_throttled(tmp_path):
    root = _root(tmp_path)
    index = FileIndex(tmp_path / "idx" / "index.db", root, refresh_seconds=60.0)
    first = index.update(force=True)
    assert first.throttled is False
    second = index.update()
    assert second.throttled is True
    third = index.update(force=True)
    assert third.throttled is False


# ---------------------------------------------------------------- path safety
def _deps(root: Path) -> SessionDeps:
    return SessionDeps(
        session_id="s1", session_name="t", workspace_root=root,
        permissions={"read": True}, attachments_dir=root / "attachments",
    )


@pytest.mark.asyncio
async def test_read_symbol_rejects_escaping_paths(tmp_path):
    from agent_workbench.tools.file_tools import read_symbol

    root = _root(tmp_path)
    ctx = SimpleNamespace(deps=_deps(root))
    for bad in ("../../etc/passwd", "src/../../outside.py", str(tmp_path / "outside.py")):
        payload = await read_symbol(ctx, "f0", path=bad)
        assert '"status":"denied"' in payload.replace(" ", ""), bad


@pytest.mark.asyncio
async def test_file_tools_deny_without_read_permission(tmp_path):
    from agent_workbench.tools.file_tools import read_symbol, search_code

    root = _root(tmp_path)
    deps = _deps(root)
    deps.permissions = {"read": False}
    ctx = SimpleNamespace(deps=deps)
    assert '"denied"' in (await search_code(ctx, "f0")).replace(" ", "")
    assert '"denied"' in (await read_symbol(ctx, "f0")).replace(" ", "")


# -------------------------------------------------------------- ledger capacity
def test_read_ledger_is_bounded_and_keeps_newest(tmp_path):
    root = _root(tmp_path)
    index = FileIndex(tmp_path / "idx" / "index.db", root, refresh_seconds=0.0, max_read_rows=10)
    index.update(force=True)
    sha = index.file_sha256("src/m000.py")

    for line in range(1, 16):
        index.record_read(
            session_id="s1", path="src/m000.py", version=sha[:12],
            first_line=line, last_line=line, full_sha256=sha,
        )

    assert index.count_reads("s1") == 10
    newest = index.record_read(
        session_id="s1", path="src/m000.py", version=sha[:12],
        first_line=15, last_line=15, full_sha256=sha,
    )
    assert newest["repeat"] is True  # newest window survived pruning
    oldest = index.record_read(
        session_id="s1", path="src/m000.py", version=sha[:12],
        first_line=1, last_line=1, full_sha256=sha,
    )
    assert oldest["repeat"] is False


# ------------------------------------------------------------ attachment cleanup
def test_attachment_pruning_keeps_newest_twenty(tmp_path):
    root = _root(tmp_path)
    deps = _deps(root)
    kept: list[str] = []
    for i in range(25):
        path = _save_attachment(deps, "git_diff", f"diff {i}\n")
        assert path is not None
        kept.append(path)
        time.sleep(0.002)  # distinct mtimes for deterministic ordering

    folder = root / "attachments" / "s1"
    remaining = sorted(folder.glob("git_diff_*.log"))
    assert len(remaining) == 20
    assert Path(kept[-1]).exists()
    assert not Path(kept[0]).exists()


def test_attachment_pruning_is_tool_scoped(tmp_path):
    root = _root(tmp_path)
    deps = _deps(root)
    for i in range(22):
        _save_attachment(deps, "run_command", f"out {i}\n")
        time.sleep(0.002)
    _save_attachment(deps, "git_diff", "only diff\n")

    folder = root / "attachments" / "s1"
    assert len(list(folder.glob("run_command_*.log"))) == 20
    assert len(list(folder.glob("git_diff_*.log"))) == 1


# --------------------------------------------------------------- resource release
def test_close_all_releases_handles_and_reopen_works(tmp_path):
    root = _root(tmp_path, files=4)
    first = fi.index_for(root)
    first.update(force=True)
    assert first.status()["files"] == 4

    fi.close_all()

    db = fi.index_path_for(root)
    assert not Path(str(db) + "-wal").exists()

    second = fi.index_for(root)
    assert second is not first
    assert second.update(force=True).total_files == 4
    second.close()
