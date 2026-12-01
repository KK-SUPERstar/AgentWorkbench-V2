"""Transport for the official `codex app-server` (stdio JSON-RPC 2.0).

The runtime never speaks Codex's protocol directly; this module owns the
process, framing, request/response correlation and server-initiated
requests (approvals). It also keeps a small per-process pool so several
sessions can share one app-server without leaking threads into each other.

Design constraints:
- One process per (command, CODEX_HOME, config overrides). Threads are
  cheap and carry their own `cwd`, so a process is not bound to a workspace.
- Never writes to the user's ~/.codex/config.toml. All overrides travel as
  `-c key=value` argv entries, which the CLI applies in memory only.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import shlex
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable

from agent_workbench.config import APP_NAME, APP_VERSION, app_data_dir

DEFAULT_REQUEST_TIMEOUT = 30.0
NotificationHandler = Callable[[str, dict[str, Any]], None]
RequestHandler = Callable[[str, dict[str, Any]], Awaitable[dict[str, Any]]]


class CodexAppServerError(RuntimeError):
    def __init__(self, message: str, *, code: int | None = None, data: Any = None):
        super().__init__(message)
        self.code = code
        self.data = data


def codex_settings_path() -> Path:
    return app_data_dir() / "codex.json"


def load_codex_settings() -> dict[str, Any]:
    path = codex_settings_path()
    if not path.exists():
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return value if isinstance(value, dict) else {}


def save_codex_settings(values: dict[str, Any]) -> None:
    path = codex_settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    current = load_codex_settings()
    current.update(values)
    path.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")


def shared_codex_home() -> Path:
    override = os.environ.get("CODEX_HOME")
    if override:
        return Path(override).expanduser()
    return Path.home() / ".codex"


def isolated_codex_home() -> Path:
    return app_data_dir() / "codex_home"


def codex_home_for(mode: str) -> Path:
    return isolated_codex_home() if mode == "isolated" else shared_codex_home()


def _candidate_commands() -> list[str]:
    values: list[str] = []
    override = os.environ.get("AW_CODEX_COMMAND")
    if override:
        values.append(override)
    which = shutil.which("codex")
    if which:
        values.append(which)
    # Source-tree dev install (this repo) and the user's official desktop app.
    repo = Path(__file__).resolve().parents[3]
    values.append(
        str(
            repo
            / ".p0tmp/codex/node_modules/@openai/codex-win32-x64/vendor"
            / "x86_64-pc-windows-msvc/bin/codex.exe"
        )
    )
    desktop = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "OpenAI/Codex/bin"
    if desktop.is_dir():
        for child in sorted(desktop.glob("*/codex.exe"), reverse=True):
            values.append(str(child))
            break
    return values


def resolve_codex_command() -> str:
    settings = load_codex_settings()
    configured = str(settings.get("command") or "").strip()
    if configured:
        candidate = Path(configured).expanduser()
        if candidate.is_file():
            return str(candidate)
        if shutil.which(configured):
            return configured
    for candidate in _candidate_commands():
        if candidate and Path(candidate).is_file():
            return candidate
    raise CodexAppServerError(
        "未找到 codex 可执行文件。请安装官方 Codex CLI，或在“Codex 账号”里指定程序路径。"
    )


@dataclass(frozen=True)
class CodexLaunchConfig:
    command: str = ""
    home_mode: str = "shared"  # shared | isolated
    codex_home: str = ""
    extra_config: tuple[str, ...] = field(
        default_factory=lambda: ("mcp_servers={}", "notify=[]")
    )
    cwd: str | None = None

    @classmethod
    def build(
        cls,
        *,
        home_mode: str | None = None,
        command: str | None = None,
        extra_config: list[str] | None = None,
        cwd: str | None = None,
    ) -> "CodexLaunchConfig":
        settings = load_codex_settings()
        mode = home_mode or str(settings.get("home_mode") or "shared")
        exe = command or resolve_codex_command()
        home = codex_home_for(mode)
        home.mkdir(parents=True, exist_ok=True)
        if extra_config is None:
            raw = settings.get("extra_config")
            extra_config = [str(v) for v in raw] if isinstance(raw, list) else list(cls.__dataclass_fields__["extra_config"].default_factory())
        return cls(
            command=str(Path(exe)),
            home_mode=mode,
            codex_home=str(home),
            extra_config=tuple(extra_config),
            cwd=cwd,
        )

    @property
    def key(self) -> str:
        return "|".join([self.command, self.codex_home, *self.extra_config])


@dataclass
class CodexThreadRef:
    thread_id: str
    model: str = ""
    model_provider: str = ""


class CodexAppServerProcess:
    """A single long-lived app-server process."""

    def __init__(self, config: CodexLaunchConfig):
        self.config = config
        self._proc: asyncio.subprocess.Process | None = None
        self._stdout_task: asyncio.Task | None = None
        self._pending: dict[int, asyncio.Future] = {}
        self._next_id = 0
        self._listeners: list[NotificationHandler] = []
        self._request_handler: RequestHandler | None = None
        self._initialized = False
        self._init_lock = asyncio.Lock()
        self._stderr_handle = None
        self._closing = False
        self.last_stderr = ""

    # ---- lifecycle ------------------------------------------------------
    @property
    def alive(self) -> bool:
        return self._proc is not None and self._proc.returncode is None

    async def start(self) -> None:
        if self.alive:
            return
        log_dir = app_data_dir() / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        self._stderr_handle = open(log_dir / f"codex-{self.config.home_mode}.stderr.log", "ab")
        env = dict(os.environ)
        env["CODEX_HOME"] = self.config.codex_home
        env.setdefault("RUST_LOG", "error")
        args = [self.config.command, "app-server"]
        for item in self.config.extra_config:
            args.extend(["-c", item])
        self._proc = await asyncio.create_subprocess_exec(
            *args,
            cwd=self.config.cwd or str(Path.home()),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=self._stderr_handle,
            env=env,
            limit=16 * 1024 * 1024,
        )
        self._stdout_task = asyncio.create_task(self._read_loop(), name="codex-app-server-read")

    async def close(self) -> None:
        self._closing = True
        proc = self._proc
        if proc is not None and proc.returncode is None:
            with contextlib.suppress(Exception):
                proc.terminate()
            try:
                await asyncio.wait_for(proc.wait(), timeout=5)
            except Exception:
                with contextlib.suppress(Exception):
                    proc.kill()
        for future in list(self._pending.values()):
            if not future.done():
                future.set_exception(CodexAppServerError("app-server 已关闭"))
        self._pending.clear()
        if self._stdout_task is not None:
            self._stdout_task.cancel()
            with contextlib.suppress(Exception):
                await self._stdout_task
        self._proc = None
        if self._stderr_handle is not None:
            with contextlib.suppress(Exception):
                self._stderr_handle.close()
            self._stderr_handle = None

    # ---- io -------------------------------------------------------------
    async def _read_loop(self) -> None:
        proc = self._proc
        assert proc is not None and proc.stdout is not None
        while True:
            try:
                line = await proc.stdout.readline()
            except Exception:
                break
            if not line:
                break
            text = line.decode("utf-8", errors="replace").strip()
            if not text:
                continue
            try:
                message = json.loads(text)
            except Exception:
                continue
            if not isinstance(message, dict):
                continue
            if message.get("method") and "id" in message:
                asyncio.create_task(self._serve_request(message))
            elif "id" in message:
                future = self._pending.pop(int(message["id"]), None)
                if future is not None and not future.done():
                    if "error" in message:
                        error = message.get("error") or {}
                        future.set_exception(
                            CodexAppServerError(
                                str(error.get("message") or "Codex 调用失败"),
                                code=error.get("code"),
                                data=error.get("data"),
                            )
                        )
                    else:
                        future.set_result(message.get("result") or {})
            else:
                method = str(message.get("method") or "")
                params = message.get("params") or {}
                for listener in list(self._listeners):
                    try:
                        listener(method, params)
                    except Exception:
                        pass
        # process ended
        for future in list(self._pending.values()):
            if not future.done():
                future.set_exception(CodexAppServerError("app-server 进程已退出"))

    async def _serve_request(self, message: dict[str, Any]) -> None:
        request_id = message.get("id")
        method = str(message.get("method") or "")
        params = message.get("params") or {}
        handler = self._request_handler
        try:
            if handler is None:
                raise CodexAppServerError(f"未处理的 Codex 请求：{method}")
            result = await handler(method, params)
            await self._write({"jsonrpc": "2.0", "id": request_id, "result": result})
        except Exception as exc:  # noqa: BLE001
            await self._write(
                {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "error": {"code": -32000, "message": str(exc)},
                }
            )

    async def _write(self, payload: dict[str, Any]) -> None:
        proc = self._proc
        if proc is None or proc.stdin is None or proc.returncode is not None:
            raise CodexAppServerError("app-server 未运行")
        proc.stdin.write((json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8"))
        await proc.stdin.drain()

    # ---- api ------------------------------------------------------------
    def add_listener(self, listener: NotificationHandler) -> None:
        self._listeners.append(listener)

    def remove_listener(self, listener: NotificationHandler) -> None:
        with contextlib.suppress(ValueError):
            self._listeners.remove(listener)

    def set_request_handler(self, handler: RequestHandler | None) -> None:
        self._request_handler = handler

    async def notify(self, method: str, params: dict[str, Any] | None = None) -> None:
        await self._write({"jsonrpc": "2.0", "method": method, "params": params or {}})

    async def request(
        self, method: str, params: dict[str, Any] | None = None, timeout: float = DEFAULT_REQUEST_TIMEOUT
    ) -> dict[str, Any]:
        if not self.alive:
            await self.start()
        self._next_id += 1
        request_id = self._next_id
        future: asyncio.Future = asyncio.get_running_loop().create_future()
        self._pending[request_id] = future
        try:
            await self._write(
                {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params or {}}
            )
            return await asyncio.wait_for(future, timeout=timeout)
        except asyncio.TimeoutError as exc:
            self._pending.pop(request_id, None)
            raise CodexAppServerError(f"Codex 请求超时：{method}") from exc
        finally:
            self._pending.pop(request_id, None)

    async def initialize(self) -> dict[str, Any]:
        async with self._init_lock:
            if self._initialized:
                return {}
            await self.start()
            result = await self.request(
                "initialize",
                {
                    "clientInfo": {
                        "name": APP_NAME,
                        "title": APP_NAME,
                        "version": APP_VERSION,
                    },
                    "capabilities": {"experimentalApi": True},
                },
                timeout=45,
            )
            with contextlib.suppress(Exception):
                await self.notify("initialized", {})
            self._initialized = True
            return result


class CodexProcessPool:
    def __init__(self) -> None:
        self._processes: dict[str, CodexAppServerProcess] = {}
        self._lock = asyncio.Lock()
        self._stale = False

    def invalidate(self) -> None:
        """Mark pooled processes stale after an auth change.

        Called from the GUI thread, so it must stay synchronous: the actual
        shutdown happens on the runtime loop at the next ``get`` (or on
        ``close_all``), which also guarantees we never touch asyncio
        primitives owned by another loop.
        """
        self._stale = True

    async def get(self, config: CodexLaunchConfig) -> CodexAppServerProcess:
        async with self._lock:
            if self._stale:
                self._stale = False
                stale = list(self._processes.values())
                self._processes.clear()
                for process in stale:
                    with contextlib.suppress(Exception):
                        await process.close()
            process = self._processes.get(config.key)
            if process is None or not process.alive:
                process = CodexAppServerProcess(config)
                await process.start()
                self._processes[config.key] = process
            return process

    async def close_all(self) -> None:
        async with self._lock:
            self._stale = False
            processes = list(self._processes.values())
            self._processes.clear()
        for process in processes:
            with contextlib.suppress(Exception):
                await process.close()

    def status(self) -> list[dict[str, Any]]:
        return [
            {
                "home_mode": p.config.home_mode,
                "codex_home": p.config.codex_home,
                "alive": p.alive,
            }
            for p in self._processes.values()
        ]


POOL = CodexProcessPool()


def _reset_pool_for_tests() -> CodexProcessPool:
    global POOL
    POOL = CodexProcessPool()
    return POOL
