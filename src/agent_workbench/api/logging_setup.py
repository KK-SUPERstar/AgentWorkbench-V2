"""Seven-category structured logging with cross-process correlation IDs.

Categories (JSONL, one object per line, append-only):

- ``comm``    request/response, disconnect, timeout, reconnect
- ``process`` pid, start, exit, heartbeat, crash
- ``agent``   session, task, model call, execution state
- ``tool``    call args, result, duration, error
- ``perf``    cpu, memory, threads, handles, queue backlog
- ``audit``   permission change, memory access, sensitive action
- ``crash``   stack traces, failure snapshot, last execution point

Every line carries ``ts, side, cat, event, level, pid, trace_id, span_id,
session_id, task_id, turn_id`` so one ID joins frontend and backend records.
"""

from __future__ import annotations

import contextlib
import contextvars
import json
import os
import threading
import time
from pathlib import Path
from typing import Any, Iterator

CATEGORIES = ("comm", "process", "agent", "tool", "perf", "audit", "crash")

trace_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("aw_trace_id", default=None)
span_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("aw_span_id", default=None)
session_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("aw_session_id", default=None)
task_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("aw_task_id", default=None)
turn_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("aw_turn_id", default=None)


class LogHub:
    """Thread-safe JSONL writer, one file per category."""

    def __init__(self, log_dir: Path, *, side: str = "backend") -> None:
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.side = side
        self.pid = os.getpid()
        self._lock = threading.Lock()
        self._files: dict[str, Any] = {}
        for category in CATEGORIES:
            self._files[category] = open(self.log_dir / f"{category}.log", "a", encoding="utf-8", buffering=1)

    def write(self, category: str, event: str, level: str = "info", **data: Any) -> None:
        if category not in self._files:
            category = "comm"
        record = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()) + f".{int(time.time() * 1000) % 1000:03d}Z",
            "side": self.side,
            "cat": category,
            "event": event,
            "level": level,
            "pid": self.pid,
            "trace_id": trace_var.get(),
            "span_id": span_var.get(),
            "session_id": session_var.get(),
            "task_id": task_var.get(),
            "turn_id": turn_var.get(),
        }
        record.update(data)
        line = json.dumps(record, ensure_ascii=False, default=str)
        with self._lock:
            handle = self._files.get(category)
            if handle is not None:
                handle.write(line + "\n")

    def close(self) -> None:
        with self._lock:
            for handle in self._files.values():
                with contextlib.suppress(Exception):
                    handle.close()
            self._files.clear()

    def tail(self, category: str, limit: int = 200) -> list[dict[str, Any]]:
        """Merge the backend file and the UI's ``<category>.ui.log`` by time.

        Two processes appending to one JSONL interleave lines on Windows, so
        each side owns its file; readers merge them here (``side`` keeps them
        distinguishable while trace/session ids keep them joinable).
        """
        limit = max(1, min(limit, 5000))
        rows: list[dict[str, Any]] = []
        with self._lock:
            for name in (f"{category}.log", f"{category}.ui.log"):
                path = self.log_dir / name
                if not path.exists():
                    continue
                with open(path, "r", encoding="utf-8", errors="replace") as handle:
                    for line in handle:
                        line = line.strip()
                        if not line:
                            continue
                        with contextlib.suppress(ValueError):
                            rows.append(json.loads(line))
        rows.sort(key=lambda row: str(row.get("ts") or ""))
        return rows[-limit:]

    def by_trace(self, trace_id: str, limit_per_category: int = 200) -> dict[str, list[dict[str, Any]]]:
        result: dict[str, list[dict[str, Any]]] = {}
        for category in CATEGORIES:
            result[category] = [
                row for row in self.tail(category, limit_per_category)
                if str(row.get("trace_id") or "") == trace_id
            ]
        return result


@contextlib.contextmanager
def trace_scope(
    trace_id: str | None = None,
    *,
    span_id: str | None = None,
    session_id: str | None = None,
    task_id: str | None = None,
    turn_id: str | None = None,
) -> Iterator[str]:
    """Bind correlation IDs for the duration of a block; returns the trace id."""
    tokens = []
    if trace_id is not None:
        tokens.append((trace_var, trace_var.set(trace_id)))
    if span_id is not None:
        tokens.append((span_var, span_var.set(span_id)))
    if session_id is not None:
        tokens.append((session_var, session_var.set(session_id)))
    if task_id is not None:
        tokens.append((task_var, task_var.set(task_id)))
    if turn_id is not None:
        tokens.append((turn_var, turn_var.set(turn_id)))
    try:
        yield trace_id or trace_var.get() or ""
    finally:
        for variable, token in reversed(tokens):
            variable.reset(token)