from __future__ import annotations

import queue
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Sequence

from agent_workbench.utils.redact import redact


class _WriteTask:
    __slots__ = ("fn", "done", "value", "error")

    def __init__(self, fn):
        self.fn = fn
        self.done = threading.Event()
        self.value: Any = None
        self.error: BaseException | None = None


class Database:
    """SQLite access with WAL, foreign keys and short-lived connections.

    A connection per operation keeps the UI thread and worker threads from sharing a
    sqlite3 handle. WAL lets readers proceed while a writer holds the write lock.

    A10：单元写事务默认交给一个受控写线程执行（``writer="thread"``），
    调用方仍然同步拿到结果，但 sqlite 的等待不再发生在 asyncio 事件循环里。
    多语句 ``transaction()`` 仍在调用方线程内执行，但与写线程共用同一把可重入锁，
    因此顺序与原子性不变。``writer="off"`` 可退回旧的"在调用线程直接写"行为。
    """

    def __init__(self, path: str | Path, *, writer: str = "thread"):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_lock = threading.RLock()
        # 写线程与 transaction() 共用：保证"一个事务不被拆开"。
        self._write_lock = threading.RLock()
        self._queue: queue.Queue[_WriteTask] = queue.Queue()
        self._writer_thread: threading.Thread | None = None
        self._writer_mode = writer
        if writer == "thread":
            self._writer_thread = threading.Thread(
                target=self._writer_loop, name=f"db-writer-{self.path.name}", daemon=True,
            )
            self._writer_thread.start()
        self._initialize()

    # -- writer thread -----------------------------------------------------

    def _writer_loop(self) -> None:
        while True:
            task = self._queue.get()
            if task is None:
                return
            try:
                with self._write_lock:
                    task.value = task.fn()
            except BaseException as exc:  # noqa: BLE001 - 传递给调用方
                task.error = exc
            finally:
                task.done.set()

    def _submit(self, fn):
        if self._writer_thread is None:
            with self._write_lock:
                return fn()
        task = _WriteTask(fn)
        self._queue.put(task)
        # 等待期间不占着写锁：worker 线程需要它来串行化。
        task.done.wait()
        if task.error is not None:
            raise task.error
        return task.value

    def close_writer(self) -> None:
        """停掉写线程（进程退出前调用；未调用也不影响，线程是 daemon）。"""
        thread = self._writer_thread
        if thread is None:
            return
        self._queue.put(None)
        thread.join(timeout=5)
        self._writer_thread = None

    def _initialize(self) -> None:
        with self._init_lock:
            conn = self.connect()
            try:
                conn.execute("PRAGMA journal_mode=WAL")
                conn.execute("PRAGMA synchronous=NORMAL")
                conn.execute("PRAGMA busy_timeout=10000")
            finally:
                conn.close()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=30.0, isolation_level=None, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=10000")
        return conn

    @contextmanager
    def transaction(self, *, immediate: bool = True) -> Iterator[sqlite3.Connection]:
        # 与写线程共用可重入锁：事务执行期间不会有别的单元写插进来。
        with self._write_lock:
            conn = self.connect()
            try:
                conn.execute("BEGIN IMMEDIATE" if immediate else "BEGIN")
                yield conn
                conn.commit()
            except Exception:
                try:
                    conn.rollback()
                except Exception:
                    pass
                raise
            finally:
                conn.close()

    def execute(self, sql: str, params: Sequence[Any] = ()) -> int:
        def _run() -> int:
            conn = self.connect()
            try:
                cur = conn.execute(sql, params)
                conn.commit()
                return int(cur.lastrowid or 0)
            finally:
                conn.close()

        return self._submit(_run)

    def execute_count(self, sql: str, params: Sequence[Any] = ()) -> int:
        """Run a statement and return its affected-row count (INSERT/UPDATE/DELETE)."""

        def _run() -> int:
            conn = self.connect()
            try:
                cur = conn.execute(sql, params)
                conn.commit()
                return int(cur.rowcount if cur.rowcount is not None else 0)
            finally:
                conn.close()

        return self._submit(_run)

    def executemany(self, sql: str, rows: Sequence[Sequence[Any]]) -> None:
        def _run() -> None:
            conn = self.connect()
            try:
                conn.executemany(sql, rows)
                conn.commit()
            finally:
                conn.close()

        self._submit(_run)

    def query(self, sql: str, params: Sequence[Any] = ()) -> list[sqlite3.Row]:
        conn = self.connect()
        try:
            return list(conn.execute(sql, params).fetchall())
        finally:
            conn.close()

    def query_one(self, sql: str, params: Sequence[Any] = ()) -> sqlite3.Row | None:
        conn = self.connect()
        try:
            return conn.execute(sql, params).fetchone()
        finally:
            conn.close()

    def scalar(self, sql: str, params: Sequence[Any] = ()) -> Any:
        row = self.query_one(sql, params)
        return row[0] if row is not None else None

    def safe_error(self, exc: BaseException) -> str:
        return redact(f"{type(exc).__name__}: {exc}")