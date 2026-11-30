from __future__ import annotations

import asyncio
import sqlite3
from dataclasses import dataclass
from pathlib import Path


AGENT_NAME = "workbench"
MAIN_FILE = "MEMORY.md"
MAX_INJECT_CHARS = 6_000


@dataclass(slots=True)
class MemoryRecord:
    path: str
    scope: str
    name: str
    content: str
    version: str


def _scope_path(scope: str) -> str:
    return f"{scope}/{AGENT_NAME}"


def _record(path: str, content: str, version: str) -> MemoryRecord:
    marker = f"/{AGENT_NAME}/"
    if marker in path:
        scope, name = path.split(marker, 1)
    else:
        scope, name = "unknown", path.rsplit("/", 1)[-1]
    return MemoryRecord(path=path, scope=scope, name=name, content=content, version=str(version))


class MemoryService:
    """Project, task-shared and session memory over the official SQLite store.

    The official `Memory` capability still owns session memory injection. This
    service adds durable project/task context, a management surface and a
    handoff journal written at the end of every task turn.
    """

    def __init__(self, database: str | Path, *, project_id: str = "default"):
        self.database = Path(database)
        self.database.parent.mkdir(parents=True, exist_ok=True)
        self.project_id = project_id
        self._store = None
        self._ready = False
        self._lock = asyncio.Lock()

    @property
    def store(self):
        if self._store is None:
            # The Harness memory capability imports a large tool graph; load it
            # on first memory access, not when the GUI starts.
            from pydantic_ai_harness.memory import SqliteMemoryStore

            self._store = SqliteMemoryStore(database=self.database)
        return self._store

    async def _ensure(self) -> None:
        if self._ready:
            return
        async with self._lock:
            if not self._ready:
                # Creating the schema through the official store avoids a second
                # definition drifting from the SDK.
                await self.store.list_paths("", limit=1)
                self._ready = True

    @property
    def project_scope(self) -> str:
        return f"project-{self.project_id}"

    @staticmethod
    def task_scope(task_id: str) -> str:
        return f"task-{task_id}"

    @staticmethod
    def session_scope(session_id: str) -> str:
        return f"session-{session_id}"

    async def list_records(self, scope_prefix: str | None = None) -> list[MemoryRecord]:
        await self._ensure()
        conn = sqlite3.connect(self.database, timeout=30.0)
        conn.row_factory = sqlite3.Row
        try:
            if scope_prefix:
                rows = conn.execute(
                    "SELECT path, content, version FROM memory_files WHERE path >= ? AND path < ? "
                    "ORDER BY path",
                    (scope_prefix, scope_prefix + "\uffff"),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT path, content, version FROM memory_files ORDER BY path"
                ).fetchall()
        finally:
            conn.close()
        return [_record(r["path"], r["content"], r["version"]) for r in rows]

    async def read(self, scope: str, name: str = MAIN_FILE) -> MemoryRecord | None:
        await self._ensure()
        path = f"{_scope_path(scope)}/{name}"
        file = await self.store.read(path, max_chars=65_536)
        if file is None:
            return None
        return _record(path, file.content, file.version)

    async def write(self, scope: str, content: str, name: str = MAIN_FILE) -> MemoryRecord:
        await self._ensure()
        path = f"{_scope_path(scope)}/{name}"
        current = await self.store.read(path, max_chars=65_536)
        version = current.version if current is not None else None
        await self.store.write_with_metadata(
            path, content, expected_version=version,
            metadata={"updated_by": "user", "scope": scope},
        )
        updated = await self.store.read(path, max_chars=65_536)
        assert updated is not None
        return _record(path, updated.content, updated.version)

    async def delete(self, scope: str, name: str = MAIN_FILE) -> bool:
        await self._ensure()
        path = f"{_scope_path(scope)}/{name}"
        current = await self.store.read(path, max_chars=65_536)
        if current is None:
            return False
        await self.store.delete(path, expected_version=current.version)
        return True

    async def context(self, *, session_id: str, task_id: str | None = None) -> str:
        """Build the small prompt block injected into every run."""
        await self._ensure()
        sections: list[str] = []
        for label, scope in (
            ("项目记忆", self.project_scope),
            ("共享任务记忆", self.task_scope(task_id) if task_id else None),
        ):
            if not scope:
                continue
            record = await self.read(scope)
            if record and record.content.strip():
                sections.append(f"## {label}\n{record.content.strip()[:MAX_INJECT_CHARS]}")
        return "\n\n".join(sections)

    async def append_task_handoff(
        self, task_id: str, *, turn_id: str, session_id: str, output: str,
    ) -> None:
        """Write a bounded handoff note so a peer can resume with context."""
        if not task_id or not output.strip():
            return
        await self._ensure()
        scope = self.task_scope(task_id)
        current = await self.read(scope)
        old = current.content if current else ""
        note = (
            f"\n\n### Turn {turn_id} · {session_id}\n"
            f"{output.strip()[:1_500]}"
        )
        merged = (old + note).strip()
        if len(merged) > 8_000:
            merged = "…（较早记录已截断）\n" + merged[-8_000:]
        path = f"{_scope_path(scope)}/{MAIN_FILE}"
        version = current.version if current else None
        await self.store.write_with_metadata(
            path, merged, expected_version=version,
            metadata={"updated_by": "runtime", "scope": scope, "task_id": task_id},
        )
