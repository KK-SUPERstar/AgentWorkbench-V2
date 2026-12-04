"""Backend process entry point.

Started by the Flutter shell (or manually):

    python -m agent_workbench.api.server --port 0 --token <t> [--parent-pid <pid>]

The process owns one ``AppService`` for its lifetime, serves REST + WebSocket on
127.0.0.1 and shuts everything down (runtime, Codex app-server, Playwright,
threads) when it receives ``POST /system/shutdown`` or its parent disappears.
"""

from __future__ import annotations

import argparse
import asyncio
import ctypes
import json
import os
import signal
import socket
import sys
import time
import traceback
from pathlib import Path
from typing import Any

from agent_workbench.api.app import create_app
from agent_workbench.api.events import EventHub
from agent_workbench.api.logging_setup import LogHub, trace_scope, trace_var
from agent_workbench.api.perf import PerfSampler
from agent_workbench.api.security import new_token
from agent_workbench.api.state import RuntimeState

HEARTBEAT_SECONDS = 10.0
PERF_SECONDS = 15.0
PARENT_CHECK_SECONDS = 2.0


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="agent-workbench-server", description="AgentWorkbench FastAPI backend")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=0, help="0 lets the OS pick a free port")
    parser.add_argument("--token", default="", help="bearer token; generated when omitted")
    parser.add_argument("--parent-pid", type=int, default=None)
    parser.add_argument("--data-dir", default="")
    parser.add_argument("--log-dir", default="")
    parser.add_argument("--handshake", default="", help="path of backend.json written after listening")
    parser.add_argument("--web-dist", default="", help="serve the built web SPA from this directory (local web mode)")
    parser.add_argument("--shutdown-timeout", type=float, default=10.0)
    parser.add_argument("--log-level", default="warning")
    return parser.parse_args(argv)


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        PROCESS_SYNCHRONIZE = 0x00100000
        handle = ctypes.windll.kernel32.OpenProcess(PROCESS_SYNCHRONIZE, False, pid)
        if not handle:
            return False
        try:
            return ctypes.windll.kernel32.WaitForSingleObject(handle, 0) == 0x00000102  # WAIT_TIMEOUT
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _write_handshake(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def _cleanup_stale_handshakes(data_dir: Path | str) -> list[str]:
    """启动孤儿清理：删除 pid 已死的心跳文件；存活的外来 pid 一律保留。

    崩溃的运行会留下 backend.json；启动时若 pid 已死则移除，避免端口/身份误认。
    """
    import glob

    removed: list[str] = []
    runtime_dir = Path(data_dir) / "runtime"
    for path in sorted(glob.glob(str(runtime_dir / "*.json"))):
        try:
            payload = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        pid = int(payload.get("pid") or 0)
        if pid and not _pid_alive(pid):
            try:
                Path(path).unlink()
                removed.append(str(path))
            except OSError:
                pass
    return removed


async def _run(args: argparse.Namespace) -> int:
    import uvicorn

    from agent_workbench import config
    from agent_workbench.application.service import AppService

    if args.data_dir:
        os.environ["AGENT_WORKBENCH_DATA_DIR"] = args.data_dir
    web_dist: Path | None = None
    if args.web_dist:
        from agent_workbench.api.webboot import DEFAULT_ALLOWED_HOSTS

        if args.host.strip("[]") not in {host.strip("[]") for host in DEFAULT_ALLOWED_HOSTS}:
            print("web mode only listens on loopback hosts (127.0.0.1 / localhost / ::1)", file=sys.stderr)
            return 2
        web_dist = Path(args.web_dist).expanduser().resolve()
        if not (web_dist / "index.html").is_file():
            print(f"web build not found: {web_dist / 'index.html'} (run npm run build in web/)", file=sys.stderr)
            return 2
    config.ensure_dirs()

    # 启动孤儿清理：删除 pid 已死的心跳文件（存活的外来 pid 保留）
    data_root = Path(args.data_dir).expanduser() if args.data_dir else config.data_dir()
    stale = _cleanup_stale_handshakes(data_root)
    if stale:
        print(f"startup: removed stale handshakes: {stale}", file=sys.stderr)

    log_dir = Path(args.log_dir) if args.log_dir else config.logs_dir()
    log = LogHub(log_dir, side="backend")
    token = args.token or os.environ.get("AGENT_WORKBENCH_API_TOKEN", "") or new_token()
    started = time.time()
    log.write("process", "start", pid=os.getpid(), parent_pid=args.parent_pid, host=args.host, log_dir=str(log_dir),
              web_mode=bool(web_dist), web_dist=str(web_dist) if web_dist else None)
    log.write("process", "startup_phase", phase="service_create")

    with trace_scope():
        service = AppService.create()
        loop = asyncio.get_running_loop()
        service.event_bus.bind_loop(loop)
        # Events created inside an HTTP request inherit that request's trace.
        service.event_bus.set_trace_provider(lambda: trace_var.get())
        hub = EventHub(service.event_bus, loop, log)
        hub.attach()
        state = RuntimeState(
            service=service,
            hub=hub,
            log=log,
            token=token,
            host=args.host,
            started_at=started,
            parent_pid=args.parent_pid,
            data_dir=config.app_data_dir(),
            log_dir=log_dir,
        )
        # Runtime-emitted events fall back to the last trace that touched the
        # session, so a tool/turn event can still be found by trace id.
        hub.set_trace_resolver(lambda session_id: state.trace_for(session_id))
        log.write("process", "startup_phase", phase="service_start")
        await service.start()
        log.write("process", "startup_phase", phase="listening")

    app = create_app(state, web_dist=str(web_dist) if web_dist else None)

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind((args.host, args.port))
    sock.listen(128)
    port = sock.getsockname()[1]
    state.port = port
    state.ready = True

    handshake_path = Path(args.handshake) if args.handshake else (Path(state.data_dir) / "runtime" / "backend.json")
    _write_handshake(handshake_path, {
        "pid": os.getpid(),
        "host": args.host,
        "port": port,
        "started_at": started,
        "version": state.version,
        "log_dir": str(log_dir),
        "data_dir": str(state.data_dir),
    })
    log.write("process", "listening", pid=os.getpid(), port=port, handshake=str(handshake_path))

    config_uvicorn = uvicorn.Config(app, log_level=args.log_level, access_log=False, lifespan="off")
    server = uvicorn.Server(config_uvicorn)
    server.install_signal_handlers = lambda: None  # asyncio handles SIGINT/SIGTERM below

    sampler = PerfSampler()

    async def heartbeat_loop() -> None:
        while not state.shutdown_event.is_set():
            log.write("process", "heartbeat", pid=os.getpid(), uptime_ms=state.uptime_ms(), ws_clients=hub.client_count)
            try:
                await asyncio.wait_for(state.shutdown_event.wait(), timeout=HEARTBEAT_SECONDS)
            except asyncio.TimeoutError:
                pass

    async def perf_loop() -> None:
        while not state.shutdown_event.is_set():
            sample = sampler.sample(backlog=hub.backlog)
            log.write("perf", "sample", **sample, ws_clients=hub.client_count, dropped=hub.dropped)
            try:
                await asyncio.wait_for(state.shutdown_event.wait(), timeout=PERF_SECONDS)
            except asyncio.TimeoutError:
                pass

    async def parent_loop() -> None:
        if not args.parent_pid:
            return
        while not state.shutdown_event.is_set():
            try:
                await asyncio.wait_for(state.shutdown_event.wait(), timeout=PARENT_CHECK_SECONDS)
            except asyncio.TimeoutError:
                if not _pid_alive(int(args.parent_pid)):
                    with trace_scope():
                        log.write("process", "parent_lost", level="warn", parent_pid=args.parent_pid)
                    state.shutdown_event.set()
                    return

    def _signal_handler() -> None:
        with trace_scope():
            log.write("process", "signal", pid=os.getpid())
        state.shutdown_event.set()

    for sig in (getattr(signal, "SIGINT", None), getattr(signal, "SIGTERM", None)):
        if sig is not None:
            try:
                loop.add_signal_handler(sig, _signal_handler)
            except (NotImplementedError, RuntimeError, ValueError):
                signal.signal(sig, lambda *_: _signal_handler())

    async def shutdown_supervisor() -> None:
        await state.shutdown_event.wait()
        state.shutting_down = True
        with trace_scope():
            log.write("process", "shutdown_begin", pid=os.getpid())
        server.should_exit = True

    tasks = [
        asyncio.create_task(heartbeat_loop()),
        asyncio.create_task(perf_loop()),
        asyncio.create_task(parent_loop()),
        asyncio.create_task(shutdown_supervisor()),
    ]

    exit_code = 0
    try:
        await server.serve(sockets=[sock])
    except Exception as exc:  # noqa: BLE001
        exit_code = 1
        with trace_scope():
            log.write("process", "serve_error", level="error", error=f"{type(exc).__name__}: {exc}")
            log.write("crash", "backend_crash", level="error", error=f"{type(exc).__name__}: {exc}",
                      last_position="uvicorn.serve", stack=traceback.format_exc())
    finally:
        for task in tasks:
            task.cancel()
        with trace_scope():
            log.write("process", "shutdown_phase", phase="service_shutdown")
            try:
                await asyncio.wait_for(service.shutdown(), timeout=args.shutdown_timeout)
            except asyncio.TimeoutError:
                log.write("process", "shutdown_timeout", level="warn", timeout=args.shutdown_timeout)
            except Exception as exc:  # noqa: BLE001
                log.write("process", "shutdown_error", level="error", error=f"{type(exc).__name__}: {exc}")
            try:
                from agent_workbench.api.routers.accounts import close_codex_controller

                close_codex_controller()
            except Exception:
                pass
            hub.detach()
            try:
                sock.close()
            except OSError:
                pass
            try:
                handshake_path.unlink(missing_ok=True)
            except OSError:
                pass
            log.write("process", "exit", pid=os.getpid(), code=exit_code, uptime_ms=state.uptime_ms())
            log.close()
    return exit_code


def _ensure_console_streams() -> None:
    """Windowed PyInstaller builds ship sys.stdout/sys.stderr as None.

    uvicorn configures its loggers by probing ``sys.stderr.isatty()``; a None
    stream turns that into an uncaught ValueError that kills the backend
    after the port is already bound. Substitute a devnull-backed stream so
    logging and stray prints work even when the stream is missing.
    """
    if sys.stdout is not None and sys.stderr is not None:
        return
    import io

    def _devnull_stream() -> io.TextIOWrapper:
        return io.TextIOWrapper(open(os.devnull, "w", encoding="utf-8", buffering=1), line_buffering=True)

    if sys.stdout is None:
        sys.stdout = _devnull_stream()
    if sys.stderr is None:
        sys.stderr = _devnull_stream()


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    _ensure_console_streams()
    try:
        return asyncio.run(_run(args))
    except KeyboardInterrupt:
        return 0
    except Exception as exc:  # noqa: BLE001
        # Logging may not be up yet; write a crash record to the default dir.
        try:
            from agent_workbench import config

            crash_log = LogHub(config.logs_dir(), side="backend")
            crash_log.write("process", "fatal", level="error", error=f"{type(exc).__name__}: {exc}")
            crash_log.write("crash", "boot_crash", level="error", error=f"{type(exc).__name__}: {exc}",
                           last_position="server.main", stack=traceback.format_exc())
            crash_log.close()
        except Exception:
            pass
        try:
            print(f"agent-workbench-server failed: {exc}", file=sys.stderr)
        except (AttributeError, ValueError):
            pass
        return 1


if __name__ == "__main__":
    raise SystemExit(main())