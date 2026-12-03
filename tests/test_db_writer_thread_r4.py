"""R4 / A10：受控写线程（把单元写事务移出 asyncio 热路径）。

对应 docs/audit/ARCHITECTURE-IMPROVEMENT-2026-12-03.md A10：
``Database(writer="thread")`` 让 ``execute*`` 在专用写线程执行，调用方仍同步拿结果；
``transaction()`` 与写线程共用可重入锁，顺序与原子性不变。
"""

from __future__ import annotations

import sqlite3
import threading

import pytest

from agent_workbench.storage.database import Database


def test_writer_thread_offloads_unit_writes(tmp_path):
    db = Database(tmp_path / "db.sqlite", writer="thread")
    try:
        db.execute("CREATE TABLE t(id INTEGER PRIMARY KEY, v TEXT)")
        db.execute("INSERT INTO t(v) VALUES (?)", ("a",))
        assert db.scalar("SELECT COUNT(*) FROM t") == 1
        # 写操作确实发生在别的线程上。
        threads = {item.name for item in threading.enumerate()}
        assert any(name.startswith("db-writer-") for name in threads), threads
    finally:
        db.close_writer()


def test_writer_thread_preserves_order(tmp_path):
    db = Database(tmp_path / "order.sqlite", writer="thread")
    try:
        db.execute("CREATE TABLE t(id INTEGER PRIMARY KEY AUTOINCREMENT, v INTEGER)")
        for index in range(50):
            db.execute("INSERT INTO t(v) VALUES (?)", (index,))
        rows = db.query("SELECT v FROM t ORDER BY id ASC")
        assert [row["v"] for row in rows] == list(range(50))
    finally:
        db.close_writer()


def test_transaction_is_atomic_with_writer_thread(tmp_path):
    db = Database(tmp_path / "tx.sqlite", writer="thread")
    try:
        db.execute("CREATE TABLE t(id INTEGER PRIMARY KEY, v INTEGER)")
        with pytest.raises(RuntimeError):
            with db.transaction() as conn:
                conn.execute("INSERT INTO t(v) VALUES (1)")
                raise RuntimeError("boom")
        assert db.scalar("SELECT COUNT(*) FROM t") == 0
    finally:
        db.close_writer()


def test_writer_thread_propagates_errors(tmp_path):
    db = Database(tmp_path / "err.sqlite", writer="thread")
    try:
        with pytest.raises(sqlite3.OperationalError):
            db.execute("INSERT INTO missing_table(v) VALUES (1)")
    finally:
        db.close_writer()


def test_writer_off_mode_keeps_legacy_behaviour(tmp_path):
    db = Database(tmp_path / "off.sqlite", writer="off")
    try:
        db.execute("CREATE TABLE t(v TEXT)")
        db.execute("INSERT INTO t(v) VALUES ('x')")
        assert db.scalar("SELECT COUNT(*) FROM t") == 1
    finally:
        db.close_writer()


def test_concurrent_writers_do_not_lose_rows(tmp_path):
    db = Database(tmp_path / "conc.sqlite", writer="thread")
    try:
        db.execute("CREATE TABLE t(v INTEGER)")

        def _write(base: int) -> None:
            for index in range(20):
                db.execute("INSERT INTO t(v) VALUES (?)", (base + index,))

        threads = [threading.Thread(target=_write, args=(base * 100,)) for base in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert db.scalar("SELECT COUNT(*) FROM t") == 80
    finally:
        db.close_writer()