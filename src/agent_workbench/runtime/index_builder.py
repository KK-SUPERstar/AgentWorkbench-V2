"""Background builder for the workspace code index.

The first build over a large repository is I/O bound and can take seconds to
minutes. Doing it inside the first tool call would add that latency to the
Agent's turn, so the runtime schedules it once per workspace in the background
and reports progress through the existing EventBus.

Events (all best-effort, never fatal):

* ``harness_index_started``  – build scheduled and beginning;
* ``harness_index_progress`` – scanned/indexed counters, throttled;
* ``harness_index_completed``– final counters, duration and coverage;
* ``harness_index_failed``   – error text; the index stays usable (old rows).
"""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import Any

from agent_workbench.runtime.events import EventBus
from agent_workbench.tools.file_index import index_for


class IndexBuildCoordinator:
    def __init__(
        self,
        event_bus: EventBus,
        *,
        refresh_seconds: float = 600.0,
        progress_interval: float = 1.0,
    ) -> None:
        self.event_bus = event_bus
        self.refresh_seconds = refresh_seconds
        self.progress_interval = progress_interval
        self._last_started: dict[str, float] = {}
        self._tasks: dict[str, asyncio.Task[Any]] = {}

    def schedule(self, workspace: str | Path, session_id: str | None = None) -> bool:
        """Start a build if one is not already running and the cooldown passed."""
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return False
        try:
            resolved = Path(workspace).expanduser().resolve()
        except (OSError, RuntimeError):
            return False
        key = str(resolved).casefold()
        running = self._tasks.get(key)
        if running is not None and not running.done():
            return False
        now = time.monotonic()
        if now - self._last_started.get(key, 0.0) < self.refresh_seconds:
            return False
        self._last_started[key] = now
        task = loop.create_task(self._build(resolved, key, session_id), name=f"index-build:{key[-12:]}")
        self._tasks[key] = task
        task.add_done_callback(lambda _task, _key=key: self._tasks.pop(_key, None))
        return True

    async def _build(self, workspace: Path, key: str, session_id: str | None) -> None:
        loop = asyncio.get_running_loop()
        self._emit("harness_index_started", workspace, session_id, {"workspace": str(workspace)})
        last_emit = 0.0

        def progress(stats: dict[str, Any]) -> None:
            nonlocal last_emit
            now = time.monotonic()
            if now - last_emit < self.progress_interval and stats.get("scanned") != stats.get("total"):
                return
            last_emit = now
            loop.call_soon_threadsafe(
                self._emit, "harness_index_progress", workspace, session_id, dict(stats),
            )

        try:
            index = index_for(workspace)
            result = await asyncio.to_thread(index.update, progress=progress)
            status = await asyncio.to_thread(index.status)
            payload = result.to_dict()
            payload.update({
                "workspace": str(workspace),
                "files": status["files"],
                "symbols": status["symbols"],
                "languages": status["languages"],
                "parser": status["parser"],
            })
            self._emit("harness_index_completed", workspace, session_id, payload)
        except Exception as exc:  # noqa: BLE001
            self._emit(
                "harness_index_failed", workspace, session_id,
                {"workspace": str(workspace), "error": f"{type(exc).__name__}: {exc}"},
            )

    def _emit(self, kind: str, workspace: Path, session_id: str | None, payload: dict[str, Any]) -> None:
        try:
            self.event_bus.emit(kind, session_id, **payload)
        except Exception:  # noqa: BLE001
            pass

    async def close(self) -> None:
        tasks = [task for task in self._tasks.values() if not task.done()]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._tasks.clear()
