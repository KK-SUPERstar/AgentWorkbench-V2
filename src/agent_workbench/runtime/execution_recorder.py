"""A08/A10：执行审计的异步批量写。

审计事件在 EventBus 的同步 emit 路径上产生，旧实现每次同步写一次 SQLite，
把数据库等待压在 asyncio 热路径上（`scripts/measure_hotpath.py` 实测：
一次工具调用的写入组合 p50 40.7ms）。

这里改成"入队 + 后台批量落库"：

- ``emit`` 只做一次无锁入队，不阻塞事件循环；
- 后台任务按批（默认 50 条或 200ms）在一个事务里写完，顺序与入队一致；
- 队列有上界，溢出时丢弃最旧并累加 ``dropped`` 计数（可观测，不静默）；
- 进程退出前 ``flush()`` 把剩余事件写完。
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from agent_workbench.domain.entities import ExecutionEvent, utc_now
from agent_workbench.runtime.events import EventBus, RuntimeEvent
from agent_workbench.storage.repositories import Repository
from agent_workbench.utils.ids import new_id
from agent_workbench.utils.redact import redact

logger = logging.getLogger(__name__)

_MAX_TEXT = 4000
_WRITE_TOOLS = {"write_file", "apply_patch", "edit_file"}
_TEST_MARKERS = ("pytest", "npm test", "pnpm test", "cargo test", "go test", "dotnet test")
DEFAULT_BATCH = 50
DEFAULT_FLUSH_S = 0.2
DEFAULT_QUEUE = 10_000


def _sanitize(value: Any, depth: int = 0) -> Any:
    if depth > 4:
        return "<max-depth>"
    if isinstance(value, str):
        return redact(value[:_MAX_TEXT])
    if isinstance(value, dict):
        return {str(k): _sanitize(v, depth + 1) for k, v in list(value.items())[:60]}
    if isinstance(value, (list, tuple)):
        return [_sanitize(v, depth + 1) for v in list(value)[:60]]
    if value is None or isinstance(value, (int, float, bool)):
        return value
    return _sanitize(str(value), depth + 1)


class AsyncExecutionEventWriter:
    """把执行事件写入从 emit 热路径移到后台批量事务。"""

    def __init__(
        self,
        repo: Repository,
        *,
        batch: int = DEFAULT_BATCH,
        flush_s: float = DEFAULT_FLUSH_S,
        maxsize: int = DEFAULT_QUEUE,
    ):
        self.repo = repo
        self.batch = max(1, int(batch))
        self.flush_s = max(0.01, float(flush_s))
        self._queue: asyncio.Queue[ExecutionEvent] = asyncio.Queue(maxsize=max(1, int(maxsize)))
        self._task: asyncio.Task | None = None
        self.dropped = 0
        self.written = 0
        self.write_failures = 0

    # -- lifecycle ---------------------------------------------------------

    def start(self) -> None:
        """启动后台批量写；没有运行中的事件循环时跳过（同步上下文靠 flush）。"""
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._run(), name="audit-writer")

    async def stop(self) -> None:
        await self.flush()
        task = self._task
        self._task = None
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass

    def stop_sync(self) -> None:
        """同步上下文：不等待后台任务，直接取消（队列已在 flush 中写空）。"""
        task = self._task
        self._task = None
        if task is not None and not task.done():
            task.cancel()

    # -- write path --------------------------------------------------------

    def enqueue(self, event: ExecutionEvent) -> None:
        try:
            self._queue.put_nowait(event)
        except asyncio.QueueFull:
            # 丢最旧：审计是观测面，不能因为队列满而阻塞执行。
            try:
                self._queue.get_nowait()
                self._queue.put_nowait(event)
            except (asyncio.QueueEmpty, asyncio.QueueFull):
                pass
            self.dropped += 1

    async def flush(self) -> None:
        while not self._queue.empty():
            batch = []
            while not self._queue.empty() and len(batch) < self.batch:
                batch.append(self._queue.get_nowait())
            self._write(batch)

    def write_pending_now(self) -> None:
        """同步把当前队列里的所有事件写完（不等待后台任务）。"""
        while not self._queue.empty():
            batch = []
            while not self._queue.empty() and len(batch) < self.batch:
                batch.append(self._queue.get_nowait())
            self._write(batch)

    def _write(self, batch: list[ExecutionEvent]) -> None:
        if not batch:
            return
        # SQL 留在仓储层（A11 的模块边界）：这里只负责攒批与错误计数。
        try:
            self.written += int(self.repo.execution_events.add_many(batch) or 0)
        except Exception as exc:  # noqa: BLE001 - 审计失败不能打断执行
            self.write_failures += len(batch)
            logger.warning("执行审计批量写入失败: %s", redact(f"{type(exc).__name__}: {exc}"))

    async def _run(self) -> None:
        while True:
            try:
                event = await asyncio.wait_for(self._queue.get(), timeout=self.flush_s)
            except asyncio.TimeoutError:
                await self.flush()
                continue
            except asyncio.CancelledError:
                raise
            batch = [event]
            while not self._queue.empty() and len(batch) < self.batch:
                batch.append(self._queue.get_nowait())
            self._write(batch)


def _dumps(value: Any) -> str:
    import json

    return json.dumps(value, ensure_ascii=False, default=str)


class ExecutionEventRecorder:
    """订阅 EventBus，把关键事件写入可查询的审计表。

    写入经 :class:`AsyncExecutionEventWriter` 批量落库：emit 路径只入队，
    数据库等待不再发生在事件循环里。审计失败/丢弃都有计数，不静默。
    """

    def __init__(
        self,
        repo: Repository,
        event_bus: EventBus,
        *,
        writer: AsyncExecutionEventWriter | None = None,
    ):
        self.repo = repo
        self.event_bus = event_bus
        self._tool_args: dict[tuple[str | None, str], dict[str, Any]] = {}
        self._writer = writer or AsyncExecutionEventWriter(repo)
        self._writer.start()
        self.event_bus.subscribe(self._on_event)

    @property
    def audit_failures(self) -> int:
        return self._writer.write_failures

    @property
    def audit_dropped(self) -> int:
        return self._writer.dropped

    async def flush(self) -> None:
        await self._writer.flush()

    def flush_sync(self) -> None:
        """同步把队列写空（无运行中的事件循环时使用）。"""
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            asyncio.run(self._writer.flush())
            return
        self._writer.write_pending_now()

    async def aclose(self) -> None:
        self.event_bus.unsubscribe(self._on_event)
        await self._writer.stop()

    def close(self) -> None:
        """同步收尾：有事件循环时交给后台任务，否则当场把队列写完。"""
        self.event_bus.unsubscribe(self._on_event)
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None
        if loop is None:
            asyncio.run(self._writer.flush())
            self._writer.stop_sync()
        else:
            loop.create_task(self._writer.stop())

    def _on_event(self, event: RuntimeEvent) -> None:
        try:
            self._record(event)
        except Exception as exc:  # noqa: BLE001
            self._writer.write_failures += 1
            try:
                logger.warning("执行审计写入失败: %s", redact(f"{type(exc).__name__}: {exc}"))
            except Exception:  # noqa: BLE001
                pass

    def _resolve_task_id(
        self, data: dict[str, Any], turn_id: str | None, collaboration_id: str | None,
    ) -> str | None:
        """A06：Task 身份只能来自真实关联，禁止用 turn/collab 冒充。"""
        task_id = data.get("task_id")
        if task_id:
            return str(task_id)
        if turn_id:
            row = self.repo.db.query_one("SELECT task_id FROM turns WHERE id=?", (turn_id,))
            if row is not None and row["task_id"]:
                return str(row["task_id"])
        if collaboration_id:
            row = self.repo.db.query_one(
                "SELECT task_id FROM collaborations WHERE id=?", (collaboration_id,)
            )
            if row is not None and row["task_id"]:
                return str(row["task_id"])
        return None

    def _record(self, event: RuntimeEvent) -> None:
        if event.kind == "session_deleted":
            self._tool_args = {key: args for key, args in self._tool_args.items() if key[0] != event.session_id}
            return  # The deletion journal already records the completed operation.
        data = event.data or {}
        turn_id = data.get("turn_id")
        collaboration_id = data.get("collaboration_id") or data.get("collaboration", {}).get("id")
        group_id = data.get("group_id")
        causation_id = data.get("causation_id")
        revision = data.get("revision")
        task_id = self._resolve_task_id(data, turn_id, collaboration_id)
        tool_name = None
        status = data.get("status")
        payload: dict[str, Any] = {}
        kind = event.kind

        if event.kind == "tool_call":
            call = data.get("tool_call") or {}
            call_id = call.get("call_id")
            tool_name = call.get("tool_name")
            args = call.get("args") if isinstance(call.get("args"), dict) else {}
            if call_id:
                self._tool_args[(event.session_id, str(call_id))] = args
            payload = {"call_id": call_id, "args": args}
        elif event.kind == "tool_result":
            call = data.get("tool_call") or {}
            call_id = str(call.get("call_id") or "")
            tool_name = call.get("tool_name")
            payload = {
                "call_id": call_id,
                "exit_code": call.get("exit_code"),
                "duration_ms": call.get("duration_ms"),
                "result_text": call.get("result_text"),
                "stdout": data.get("stdout") or _result_field(call.get("result_text"), "stdout"),
                "stderr": data.get("stderr") or _result_field(call.get("result_text"), "stderr"),
                "error": call.get("error"),
            }
            args = self._tool_args.pop((event.session_id, call_id), {})
            if tool_name == "run_command":
                self._record_derived(
                    "command", event, turn_id, task_id, collaboration_id, tool_name, status,
                    {
                        "command": args.get("command"),
                        "cwd": args.get("cwd"),
                        "exit_code": call.get("exit_code"),
                        "stdout": data.get("stdout") or _result_field(call.get("result_text"), "stdout"),
                        "stderr": data.get("stderr") or _result_field(call.get("result_text"), "stderr"),
                    },
                )
                command_text = " ".join(str(args.get(k) or "") for k in ("command",)) + " " + str(call.get("result_text") or "")
                if any(marker in command_text.lower() for marker in _TEST_MARKERS):
                    self._record_derived(
                        "test_result", event, turn_id, task_id, collaboration_id, tool_name, status,
                        {"command": args.get("command"), "exit_code": call.get("exit_code")},
                    )
            if tool_name in _WRITE_TOOLS:
                self._record_derived(
                    "file_change", event, turn_id, task_id, collaboration_id, tool_name, status,
                    {
                        "path": args.get("path") or args.get("file_path"),
                        "added": _result_field(call.get("result_text"), "added"),
                        "removed": _result_field(call.get("result_text"), "removed"),
                        "result": call.get("result_text"),
                    },
                )
        elif event.kind == "assistant_delta":
            # Final model output is captured from assistant_done; storing every
            # token delta would bloat the audit table without adding evidence.
            return
        elif event.kind == "assistant_done":
            kind = "model_output"
            payload = {"text": data.get("text")}
        elif event.kind == "turn_finished":
            payload = {"usage": data.get("usage"), "status": data.get("status"), "error": data.get("error")}
        elif event.kind == "turn_started":
            payload = {"trigger": data.get("trigger")}
        elif event.kind == "delivery":
            payload = {k: v for k, v in data.items() if k != "body"}
        elif event.kind == "collaboration":
            payload = {k: v for k, v in data.items() if k not in ("collaboration",)}
            if isinstance(data.get("collaboration"), dict):
                collab = data["collaboration"]
                collaboration_id = collab.get("id") or collaboration_id
                # A06：协作事件不再把 collaboration_id 写进 task_id；
                # Task 由 _resolve_task_id 从真实关联查出。
                payload["collaboration"] = {
                    "id": collab.get("id"), "mode": collab.get("mode"),
                    "direction": collab.get("direction"), "status": collab.get("status"),
                    "member_ids": collab.get("member_ids"), "edges": collab.get("edges"),
                }
        elif event.kind == "error":
            payload = {"message": data.get("message")}
        elif event.kind == "message_added":
            # Final message is already recorded via assistant_done; notes are not duplicated.
            return
        else:
            payload = {k: v for k, v in data.items() if k not in ("text", "tool_call")}

        self._write(
            event, turn_id, task_id, collaboration_id, kind, tool_name, status, payload,
            group_id=group_id, causation_id=causation_id, revision=revision,
        )

    def _record_derived(
        self, kind: str, event: RuntimeEvent, turn_id: str | None, task_id: str | None,
        collaboration_id: str | None, tool_name: str | None, status: str | None,
        payload: dict[str, Any],
    ) -> None:
        data = event.data or {}
        self._write(
            event, turn_id, task_id, collaboration_id, kind, tool_name, status, payload,
            group_id=data.get("group_id"), causation_id=data.get("causation_id"),
            revision=data.get("revision"),
        )

    def _write(
        self, event: RuntimeEvent, turn_id: str | None, task_id: str | None,
        collaboration_id: str | None, kind: str, tool_name: str | None,
        status: str | None, payload: dict[str, Any],
        *,
        group_id: str | None = None, causation_id: str | None = None,
        revision: Any = None,
    ) -> None:
        # A06：类型化事件信封。身份字段各自独立，缺失就留空，不互相冒充。
        envelope = {
            "event_id": event.event_id,
            "kind": event.kind,
            "session_id": event.session_id,
            "task_id": task_id,
            "turn_id": turn_id,
            "collaboration_id": collaboration_id,
            "group_id": group_id,
            "causation_id": causation_id,
            "revision": revision,
        }
        self._writer.enqueue(ExecutionEvent(
            id=new_id("evt"),
            session_id=event.session_id,
            turn_id=turn_id,
            task_id=task_id,
            collaboration_id=collaboration_id,
            kind=kind,
            tool_name=tool_name,
            status=status,
            payload=_sanitize({**payload, "envelope": envelope}),
            created_at=utc_now(),
        ))


def _result_field(result_text: Any, field: str) -> Any:
    if not isinstance(result_text, str):
        return None
    text = result_text.strip()
    if not text.startswith("{") or not text.endswith("}"):
        return None
    try:
        value = json.loads(text)
        return value.get(field) if isinstance(value, dict) else None
    except Exception:
        return None