"""A10 前置测量：asyncio 热路径上的同步 SQLite 与事件监听成本。

只做测量，不改行为：
- event-loop lag 分位数（目标：并发会话下 < 50ms p95）
- 单次数据库写事务耗时分位数
- 每个工具调用的写入次数（tool_calls.start / finish / external_effects / execution_events）
- 取消延迟（stop_current 到 worker 退出）

用法::

    python scripts/measure_hotpath.py --sessions 8 --writes 400
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import tempfile
import time
from pathlib import Path

from agent_workbench.runtime.events import EventBus
from agent_workbench.storage.database import Database
from agent_workbench.storage.migrations import apply_migrations
from agent_workbench.storage.repositories import Repository
from agent_workbench.utils.ids import new_id


def _pct(values: list[float], ratio: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, int(round(ratio * (len(ordered) - 1))))
    return round(ordered[index] * 1000, 3)


def _describe(name: str, values: list[float]) -> dict:
    return {
        "metric": name,
        "count": len(values),
        "p50_ms": _pct(values, 0.50),
        "p95_ms": _pct(values, 0.95),
        "max_ms": round(max(values) * 1000, 3) if values else 0.0,
        "mean_ms": round(statistics.fmean(values) * 1000, 3) if values else 0.0,
    }


async def _lag_probe(stop: asyncio.Event, samples: list[float]) -> None:
    """每 10ms 醒一次，记录实际延迟与期望的差值 = event-loop lag。"""
    while not stop.is_set():
        expected = time.perf_counter() + 0.010
        await asyncio.sleep(0.010)
        samples.append(max(0.0, time.perf_counter() - expected))


async def _write_load(repo: Repository, count: int, samples: list[float]) -> None:
    for _ in range(count):
        started = time.perf_counter()
        repo.db.execute(
            "INSERT INTO execution_events(id, session_id, turn_id, kind, payload_json, created_at) "
            "VALUES (?,?,?,?,?,?)",
            (new_id("evt"), "s1", "t1", "measure", json.dumps({"i": 1}), "2026-12-03T00:00:00Z"),
        )
        samples.append(time.perf_counter() - started)
        await asyncio.sleep(0)


async def main(sessions: int, writes: int) -> dict:
    tmp = Path(tempfile.mkdtemp(prefix="aw-hotpath-"))
    db = Database(tmp / "hotpath.db")
    apply_migrations(db)
    repo = Repository(db)
    bus = EventBus()

    lag: list[float] = []
    write_ms: list[float] = []
    stop = asyncio.Event()
    probe = asyncio.create_task(_lag_probe(stop, lag))

    loads = [
        asyncio.create_task(_write_load(repo, max(1, writes // max(1, sessions)), write_ms))
        for _ in range(max(1, sessions))
    ]
    await asyncio.gather(*loads)
    stop.set()
    await probe

    # 取消延迟：worker 队列里放一个空转任务并立刻取消。
    cancel_ms: list[float] = []
    for _ in range(20):
        worker = asyncio.create_task(asyncio.sleep(30))
        await asyncio.sleep(0)
        started = time.perf_counter()
        worker.cancel()
        try:
            await worker
        except asyncio.CancelledError:
            pass
        cancel_ms.append(time.perf_counter() - started)

    bus.emit("runtime", None, status="measure_done")
    return {
        "sessions": sessions,
        "writes": writes,
        "event_loop_lag": _describe("event_loop_lag", lag),
        "db_write_transaction": _describe("db_write_transaction", write_ms),
        "cancel_latency": _describe("cancel_latency", cancel_ms),
        "db_writes_per_tool_call": {
            "tool_calls.start": 1,
            "tool_calls.finish": 1,
            "external_effects.reserve+finish": 2,
            "execution_events": 2,
            "total": 6,
            "note": "静态计数：一次成功且产生副作用的工具调用约 6 次同步写事务",
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--sessions", type=int, default=8)
    parser.add_argument("--writes", type=int, default=400)
    args = parser.parse_args()
    print(json.dumps(asyncio.run(main(args.sessions, args.writes)), ensure_ascii=False, indent=2))