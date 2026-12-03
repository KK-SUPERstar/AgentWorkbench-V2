"""R4 / A08+A10：执行审计的异步批量写。

对应 docs/audit/ARCHITECTURE-IMPROVEMENT-2026-12-03.md A08/A10：

- 旧实现每次 emit 同步写一次 SQLite，把数据库等待压在事件循环上；
- 新实现入队 + 后台批量事务落库，emit 不阻塞；
- 队列有上界，溢出丢最旧并累加 ``dropped``（可观测，不静默）；
- 顺序与入队一致；进程退出前 flush 落盘。
"""

from __future__ import annotations

import asyncio

import pytest

from agent_workbench.domain.entities import ModelConfig, Session
from agent_workbench.runtime.events import EventBus
from agent_workbench.runtime.execution_recorder import (
    AsyncExecutionEventWriter,
    ExecutionEventRecorder,
)
from agent_workbench.storage.database import Database
from agent_workbench.storage.migrations import apply_migrations
from agent_workbench.storage.repositories import Repository


def _repo(tmp_path) -> Repository:
    db = Database(tmp_path / "audit.db")
    apply_migrations(db)
    return Repository(db)


def test_emit_does_not_write_synchronously(tmp_path):
    """emit 只入队：读库之前必须显式 flush。"""
    repo = _repo(tmp_path)
    bus = EventBus()
    recorder = ExecutionEventRecorder(repo, bus)
    try:
        bus.emit("assistant_done", "s1", turn_id="t1", text="X")
        assert repo.execution_events.list(session_id="s1") == []
        assert recorder._writer._queue.qsize() == 1
        recorder.flush_sync()
        assert len(repo.execution_events.list(session_id="s1")) == 1
    finally:
        recorder.close()


def test_batch_write_preserves_order(tmp_path):
    repo = _repo(tmp_path)
    writer = AsyncExecutionEventWriter(repo, batch=10)
    try:
        for index in range(25):
            writer.enqueue(_event(index))
        writer.write_pending_now()
        rows = repo.execution_events.list(session_id="s1", limit=100)
        assert len(rows) == 25
        # list() 按 created_at DESC 返回；按 id 序号升序还原入队顺序。
        payloads = [row.payload.get("i") for row in sorted(rows, key=lambda r: int(r.id.split("-")[1]))]
        assert payloads == list(range(25))
        assert writer.written == 25
    finally:
        writer.stop_sync()


def test_queue_overflow_drops_oldest_with_counter(tmp_path):
    repo = _repo(tmp_path)
    writer = AsyncExecutionEventWriter(repo, batch=5, maxsize=3)
    try:
        for index in range(10):
            writer.enqueue(_event(index))
        assert writer.dropped == 7
        writer.write_pending_now()
        rows = repo.execution_events.list(session_id="s1", limit=100)
        assert len(rows) == 3
        payloads = [row.payload.get("i") for row in sorted(rows, key=lambda r: int(r.id.split("-")[1]))]
        assert payloads == [7, 8, 9]
    finally:
        writer.stop_sync()


def test_write_failure_is_counted_not_raised(tmp_path, monkeypatch):
    repo = _repo(tmp_path)
    writer = AsyncExecutionEventWriter(repo, batch=5)
    try:
        monkeypatch.setattr(repo.db, "run_transaction", _boom)
        writer.enqueue(_event(1))
        writer.write_pending_now()
        assert writer.write_failures == 1
        assert writer.written == 0
    finally:
        writer.stop_sync()


@pytest.mark.asyncio
async def test_background_task_drains_queue(tmp_path):
    repo = _repo(tmp_path)
    writer = AsyncExecutionEventWriter(repo, batch=5, flush_s=0.05)
    writer.start()
    try:
        for index in range(12):
            writer.enqueue(_event(index))
        await asyncio.sleep(0.3)
        assert writer.written == 12
        assert repo.execution_events.list(session_id="s1", limit=100)
    finally:
        await writer.stop()


def _event(index: int):
    from agent_workbench.domain.entities import ExecutionEvent

    return ExecutionEvent(
        id=f"evt-{index}", session_id="s1", turn_id=None, task_id=None,
        collaboration_id=None, kind="measure", tool_name=None, status="ok",
        payload={"i": index},
    )


def _boom(*_args, **_kwargs):
    raise RuntimeError("db down")