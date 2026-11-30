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
from agent_workbench.runtime.events import EventBus, RuntimeEvent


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
        payload = {
            "type": "event",
            "kind": event.kind,
            "session_id": event.session_id,
            "data": event.data,
            "ts": event.timestamp,
            "event_id": event.event_id,
            "seq": event.seq,
            "trace_id": trace_id,
        }
        try:
            self._loop.call_soon_threadsafe(self._fanout, payload)
        except RuntimeError:
            # Loop already closed during shutdown; dropping is correct here.
            pass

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