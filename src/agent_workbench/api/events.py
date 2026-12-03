"""Bridge the in-process EventBus to WebSocket clients.

``EventBus`` is the single event exit of the runtime (it also journals to
SQLite). The Qt UI used to subscribe with a Qt signal; the Flutter UI needs the
same stream over a socket. Nothing in ``runtime/`` changes.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

from fastapi import WebSocket, WebSocketDisconnect

from agent_workbench.api.logging_setup import LogHub
from agent_workbench.events.catalog import CATALOG
from agent_workbench.runtime.events import EventBus, RuntimeEvent

# Runtime events mirrored into the `agent` / `tool` JSONL categories so the
#七类日志 carry execution state, not only transport rows. Deltas are excluded
# on purpose: they are per-token noise and already visible over WS.
AGENT_EVENT_KINDS = ("turn_started", "assistant_done", "turn_finished", "turn_error", "session_status")
TOOL_EVENT_KINDS = ("tool_call", "tool_result")

# 契约注册表：EventBus 可产出的全部事件类型（= events.catalog 登记的全部
# kind，AST 测试保证 emit 调用点全覆盖）。WS /events?kinds= 与运行时 subscribe
# 消息的枚举校验基准；adapter 内部 _emit 的名字（status/text_delta 等）不上 Wire。
EVENT_KINDS: frozenset[str] = frozenset(CATALOG)


class _Client:
    __slots__ = ("queue", "session_id", "kinds")

    def __init__(self, session_id: str | None, kinds: set[str] | None) -> None:
        self.queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=4000)
        self.session_id = session_id
        self.kinds = kinds

    def accepts(self, payload: dict[str, Any]) -> bool:
        if self.session_id and payload.get("session_id") not in (None, self.session_id):
            return False
        if self.kinds and payload.get("kind") not in self.kinds:
            return False
        return True


class EventHub:
    def __init__(
        self,
        event_bus: EventBus,
        loop: asyncio.AbstractEventLoop,
        log: LogHub,
        trace_resolver=None,
    ) -> None:
        self._bus = event_bus
        self._loop = loop
        self._log = log
        self._clients: set[_Client] = set()
        self._dropped = 0
        self._attached = False
        self._trace_resolver = trace_resolver

    def set_trace_resolver(self, resolver) -> None:
        """Map a session id to the last HTTP trace that touched it."""
        self._trace_resolver = resolver

    # -- bus side ---------------------------------------------------------
    def attach(self) -> None:
        if not self._attached:
            self._bus.subscribe(self._on_event)
            self._attached = True

    def detach(self) -> None:
        if self._attached:
            self._bus.unsubscribe(self._on_event)
            self._attached = False

    def _on_event(self, event: RuntimeEvent) -> None:
        trace_id = (event.data or {}).get("trace_id")
        if not trace_id and self._trace_resolver is not None:
            try:
                trace_id = self._trace_resolver(event.session_id)
            except Exception:  # noqa: BLE001
                trace_id = None
        self._log_runtime_event(event, trace_id)
        data = dict(event.data or {})
        # 契约字段名（EVENT-CONTRACT.md）；前端从 data 里读 occurred_at，
        # 只发 ts 会让状态徽标时间恒为空。ts 保留给老客户端。
        data.setdefault("occurred_at", event.timestamp)
        payload = {
            "type": "event",
            "kind": event.kind,
            "session_id": event.session_id,
            "data": data,
            "ts": event.timestamp,
            "occurred_at": event.timestamp,
            "event_id": event.event_id,
            "seq": event.seq,
            "trace_id": trace_id,
        }
        try:
            self._loop.call_soon_threadsafe(self._fanout, payload)
        except RuntimeError:
            # Loop already closed during shutdown; dropping is correct here.
            pass

    def _log_runtime_event(self, event: RuntimeEvent, trace_id: str | None) -> None:
        """Mirror turn/tool events into the ``agent`` and ``tool`` categories."""
        data = event.data or {}
        ids: dict[str, Any] = {
            "trace_id": trace_id,
            "session_id": event.session_id,
            "task_id": data.get("task_id") or None,
            "turn_id": data.get("turn_id") or None,
        }
        try:
            if event.kind in AGENT_EVENT_KINDS:
                self._log_agent_event(event, data, ids)
            elif event.kind in TOOL_EVENT_KINDS:
                self._log_tool_event(event, data, ids)
        except Exception:  # noqa: BLE001 - logging must never break execution
            pass

    def _log_agent_event(self, event: RuntimeEvent, data: dict[str, Any], ids: dict[str, Any]) -> None:
        if event.kind == "turn_started":
            self._log.write(
                "agent", "turn_started", level="info",
                model_config_id=data.get("model_config_id"), adapter_type=data.get("adapter_type"), **ids,
            )
        elif event.kind == "assistant_done":
            self._log.write("agent", "model_call_done", chars=len(str(data.get("text") or "")), **ids)
        elif event.kind == "turn_finished":
            self._log.write(
                "agent", "turn_finished", status=data.get("status"),
                usage=data.get("usage"), collaboration_id=data.get("collaboration_id"), **ids,
            )
        elif event.kind == "turn_error":
            payload = data.get("payload") or {}
            self._log.write(
                "agent", "turn_error", level="error",
                code=payload.get("code"), message=payload.get("message"), category=payload.get("category"), **ids,
            )
        elif event.kind == "session_status":
            self._log.write("agent", "session_status", status=data.get("status"), **ids)

    def _log_tool_event(self, event: RuntimeEvent, data: dict[str, Any], ids: dict[str, Any]) -> None:
        call = data.get("tool_call") or {}
        common: dict[str, Any] = {
            "tool": call.get("tool_name"),
            "call_id": call.get("call_id"),
            "status": call.get("status"),
            "exit_code": call.get("exit_code"),
            **ids,
        }
        if event.kind == "tool_call":
            self._log.write("tool", "call", args=call.get("args"), **common)
        else:
            ok = str(call.get("status") or "") == "success"
            self._log.write(
                "tool", "result", level="info" if ok else "warn",
                duration_ms=call.get("duration_ms"), error=call.get("error"),
                result_preview=str(call.get("result_text") or "")[:400], **common,
            )

    def _fanout(self, payload: dict[str, Any]) -> None:
        for client in list(self._clients):
            if not client.accepts(payload):
                continue
            try:
                client.queue.put_nowait(payload)
            except asyncio.QueueFull:
                self._dropped += 1
                # Keep the newest event: the UI must see current state, not a
                # stale backlog. Backlog is reported through the perf log.
                try:
                    client.queue.get_nowait()
                    client.queue.put_nowait(payload)
                except (asyncio.QueueEmpty, asyncio.QueueFull):
                    pass
                # A09：丢帧必须显式告知前端，否则连接仍然"正常"而状态已经陈旧，
                # 重连补快照不会触发。控制终态优先于流式增量。
                self._send_resync(client)

    def _send_resync(self, client: "_Client") -> None:
        """A09：通知单个客户端需要补快照（resync_required）。"""
        message = {"type": "resync_required", "reason": "queue_overflow"}
        try:
            client.queue.put_nowait(message)
        except asyncio.QueueFull:
            try:
                client.queue.get_nowait()
                client.queue.put_nowait(message)
            except (asyncio.QueueEmpty, asyncio.QueueFull):
                pass

    @property
    def client_count(self) -> int:
        return len(self._clients)

    @property
    def backlog(self) -> int:
        return sum(c.queue.qsize() for c in self._clients)

    @property
    def dropped(self) -> int:
        return self._dropped

    # -- socket side ------------------------------------------------------
    async def serve(self, websocket: WebSocket, session_id: str | None, kinds: set[str] | None) -> None:
        await websocket.accept()
        client = _Client(session_id, kinds)
        self._clients.add(client)
        self._log.write("comm", "ws_open", clients=len(self._clients), session_id=session_id)
        ping_every = 15.0
        last_pong = asyncio.get_running_loop().time()

        async def receiver() -> None:
            nonlocal last_pong
            while True:
                raw = await websocket.receive_text()
                try:
                    message = json.loads(raw)
                except ValueError:
                    continue
                if message.get("type") == "pong":
                    last_pong = asyncio.get_running_loop().time()
                elif message.get("type") == "subscribe":
                    client.session_id = message.get("session_id") or None
                    kinds_raw = message.get("kinds")
                    client.kinds = set(kinds_raw) if kinds_raw else None

        async def sender() -> None:
            nonlocal last_pong
            while True:
                now = asyncio.get_running_loop().time()
                if now - last_pong > ping_every * 2:
                    self._log.write("comm", "ws_timeout", level="warn", reason="pong_missing")
                    await websocket.close(code=4000)
                    return
                try:
                    payload = await asyncio.wait_for(client.queue.get(), timeout=ping_every)
                except asyncio.TimeoutError:
                    await websocket.send_text(json.dumps({"type": "ping", "ts": now}))
                    continue
                await websocket.send_text(json.dumps(payload, ensure_ascii=False, default=str))

        await websocket.send_text(json.dumps({"type": "hello", "backend_pid": EventHub._pid(), "clients": len(self._clients)}))
        tasks = [asyncio.create_task(receiver()), asyncio.create_task(sender())]
        try:
            done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in pending:
                task.cancel()
        except WebSocketDisconnect:
            pass
        finally:
            for task in tasks:
                task.cancel()
            self._clients.discard(client)
            self._log.write("comm", "ws_close", clients=len(self._clients), reason="disconnect", dropped=self._dropped)

    @staticmethod
    def _pid() -> int:
        import os

        return os.getpid()