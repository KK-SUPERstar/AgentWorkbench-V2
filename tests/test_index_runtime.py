from __future__ import annotations

import asyncio
import time
from pathlib import Path

import pytest

from agent_workbench.runtime.index_builder import IndexBuildCoordinator
from agent_workbench.tools import file_index as fi
from agent_workbench.tools.file_index import FileIndex


@pytest.fixture(autouse=True)
def _isolated_data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_WORKBENCH_DATA_DIR", str(tmp_path / "data"))
    fi.close_all()
    yield
    fi.close_all()


def _workspace(tmp_path: Path) -> Path:
    root = tmp_path / "ws"
    (root / "src").mkdir(parents=True)
    for i in range(120):
        (root / "src" / f"m{i:03d}.py").write_text(f"def f{i}():\n    return {i}\n", encoding="utf-8")
    return root


def _index(tmp_path: Path, root: Path) -> FileIndex:
    return FileIndex(tmp_path / "idx" / "index.db", root, refresh_seconds=0.0)


def test_update_reports_progress_and_final_counts(tmp_path):
    root = _workspace(tmp_path)
    index = _index(tmp_path, root)
    seen: list[dict] = []

    result = index.update(force=True, progress=seen.append)

    assert result.total_files == 120 and result.indexed == 120
    assert seen, "progress must be reported for a non-trivial tree"
    assert seen[-1]["scanned"] == seen[-1]["total"] == 120
    assert {"indexed", "unchanged", "skipped"} <= set(seen[-1])
    assert all(0 <= item["scanned"] <= item["total"] for item in seen)


def test_concurrent_update_is_throttled_not_queued(tmp_path):
    root = _workspace(tmp_path)
    index = _index(tmp_path, root)
    index.update(force=True)

    assert index._update_lock.acquire(blocking=False)
    try:
        started = time.perf_counter()
        result = index.update(force=True)
        assert time.perf_counter() - started < 1.0
        assert result.throttled is True
        assert result.total_files == 120
    finally:
        index._update_lock.release()


def test_close_releases_connection_and_is_idempotent(tmp_path):
    root = _workspace(tmp_path)
    index = _index(tmp_path, root)
    index.update(force=True)
    index.close()
    index.close()
    assert (tmp_path / "idx" / "index.wal").exists() is False


class _Bus:
    def __init__(self) -> None:
        self.events: list[tuple[str, str | None, dict]] = []

    def emit(self, kind: str, session_id: str | None = None, **payload) -> None:
        self.events.append((kind, session_id, payload))

    def kinds(self) -> list[str]:
        return [event[0] for event in self.events]


def _wait(predicate, timeout: float = 20.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return False


def test_coordinator_emits_started_progress_completed(tmp_path):
    root = _workspace(tmp_path)
    bus = _Bus()
    coordinator = IndexBuildCoordinator(bus, progress_interval=0.0)

    async def scenario() -> None:
        assert coordinator.schedule(root, "s1") is True
        assert await asyncio.to_thread(lambda: _wait(lambda: "harness_index_completed" in bus.kinds()))
        await coordinator.close()

    asyncio.run(scenario())

    kinds = [kind for kind, _sid, _p in bus.events]
    assert kinds[0] == "harness_index_started"
    assert kinds[-1] == "harness_index_completed"
    assert "harness_index_progress" in kinds
    completed = [payload for kind, _sid, payload in bus.events if kind == "harness_index_completed"][-1]
    assert completed["files"] == 120 and completed["total_files"] == 120
    assert completed["workspace"] == str(root.resolve())
    assert all(sid == "s1" for _kind, sid, _p in bus.events)


def test_coordinator_dedupes_running_build_and_cooldown(tmp_path):
    root = _workspace(tmp_path)
    bus = _Bus()
    coordinator = IndexBuildCoordinator(bus, refresh_seconds=600.0)

    async def scenario() -> None:
        assert coordinator.schedule(root, "s1") is True
        assert coordinator.schedule(root, "s1") is False  # already running
        await asyncio.to_thread(lambda: _wait(lambda: "harness_index_completed" in bus.kinds()))
        assert coordinator.schedule(root, "s1") is False  # cooldown
        await coordinator.close()

    asyncio.run(scenario())
    assert sum(1 for kind, _sid, _p in bus.events if kind == "harness_index_started") == 1


def test_coordinator_reports_failure_without_raising(tmp_path, monkeypatch):
    bus = _Bus()
    coordinator = IndexBuildCoordinator(bus, progress_interval=0.0)

    def boom(_root):
        raise OSError("index unavailable")

    monkeypatch.setattr("agent_workbench.runtime.index_builder.index_for", boom)

    async def scenario() -> None:
        assert coordinator.schedule(tmp_path / "ws", "s1") is True
        assert await asyncio.to_thread(lambda: _wait(lambda: "harness_index_failed" in bus.kinds()))
        await coordinator.close()

    (tmp_path / "ws").mkdir()
    asyncio.run(scenario())
    failed = [payload for kind, _sid, payload in bus.events if kind == "harness_index_failed"][-1]
    assert "index unavailable" in failed["error"]


def test_coordinator_close_cancels_pending_build(tmp_path):
    root = _workspace(tmp_path)
    bus = _Bus()
    coordinator = IndexBuildCoordinator(bus, progress_interval=0.0)

    async def scenario() -> None:
        assert coordinator.schedule(root, "s1") is True
        await coordinator.close()
        await asyncio.sleep(0.05)

    asyncio.run(scenario())
    assert "harness_index_completed" not in bus.kinds()
