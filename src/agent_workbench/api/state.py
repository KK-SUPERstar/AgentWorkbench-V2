"""Shared runtime state for the API process."""

from __future__ import annotations

import asyncio
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from agent_workbench.api.events import EventHub
from agent_workbench.api.logging_setup import LogHub
from agent_workbench.application.service import AppService


@dataclass
class RuntimeState:
    service: AppService
    hub: EventHub
    log: LogHub
    token: str
    host: str
    started_at: float = field(default_factory=time.time)
    port: int = 0
    parent_pid: int | None = None
    owner: str = "manual"
    data_dir: Path | None = None
    log_dir: Path | None = None
    ready: bool = False
    shutting_down: bool = False
    shutdown_event: asyncio.Event = field(default_factory=asyncio.Event)
    version: str = "0.1.0"
    # Web mode only: static dist path and the local Host/Origin allowlist.
    web_mode: bool = False
    web_dist: str | None = None
    allowed_hosts: tuple[str, ...] = ("127.0.0.1", "localhost", "[::1]")
    last_trace_id: str | None = None
    # Last trace id seen per session, so runtime-emitted events (which are born
    # outside an HTTP request) can still be joined to a frontend span.
    session_traces: dict[str, str] = field(default_factory=dict)

    def remember_trace(self, session_id: str, trace_id: str) -> None:
        if not session_id or not trace_id:
            return
        self.session_traces[session_id] = trace_id
        if len(self.session_traces) > 500:
            for key in list(self.session_traces)[:100]:
                self.session_traces.pop(key, None)

    def trace_for(self, session_id: str | None) -> str | None:
        if not session_id:
            return self.last_trace_id
        return self.session_traces.get(session_id) or self.last_trace_id

    def uptime_ms(self) -> int:
        return int((time.time() - self.started_at) * 1000)

    def info(self) -> dict[str, Any]:
        return {
            "pid": os.getpid(),
            "host": self.host,
            "port": self.port,
            "version": self.version,
            "started_at": self.started_at,
            "uptime_ms": self.uptime_ms(),
            "data_dir": str(self.data_dir) if self.data_dir else None,
            "log_dir": str(self.log_dir) if self.log_dir else None,
            "parent_pid": self.parent_pid,
            # 启动契约（A12）：owner 是"谁启动了这个后端"的唯一标识，
            # 前端诊断与一键启动回归都依赖它，不能在序列化时被丢掉。
            "owner": self.owner,
            "web_mode": self.web_mode,
            "ready": self.ready,
            "ws_clients": self.hub.client_count,
            "db_version": self._db_version(),
            # A12：构建元数据（commit / 迁移版本 / 前端构建 / 依赖哈希），
            # 用于区分"源码已修"与"线上仍是旧产物"。
            "build": self._build_metadata(),
        }

    def _build_metadata(self) -> dict[str, Any] | None:
        """A12：构建元数据只来自显式位置（web dist 或环境变量），缺失就返回 None。"""
        cached = getattr(self, "_build_cache", None)
        if cached is not None:
            return cached or None
        import json

        candidates = []
        if self.web_dist:
            candidates.append(Path(self.web_dist) / "build-metadata.json")
        env_path = os.environ.get("AGENT_WORKBENCH_BUILD_METADATA", "").strip()
        if env_path:
            candidates.append(Path(env_path))
        for path in candidates:
            try:
                if path.is_file():
                    data = json.loads(path.read_text(encoding="utf-8"))
                    self._build_cache = data
                    return data
            except Exception:  # noqa: BLE001 - 元数据缺失不应影响 /system/info
                continue
        self._build_cache = {}
        return None

    def _db_version(self) -> int | None:
        try:
            from agent_workbench.storage.migrations import current_version

            return current_version(self.service.repo.db)
        except Exception:
            return None