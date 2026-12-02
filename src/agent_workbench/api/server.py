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
    parser.add_argument(
        "--owner", default="manual",
        help="service ownership tag: desktop | web | manual (lifecycle contract)",
    )
    parser.add_argument("--data-dir", default="")
    parser.add_argument("--log-dir", default="")
    parser.add_argument("--handshake", default="", help="path of backend.json written after listening")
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


def _cleanup_stale_handshakes(data_dir: Path) -> list[str]:
    """Startup orphan cleanup: remove handshake files whose pid is dead.

    A live pid that is not ours belongs to another running service and is
    left untouched. Returns the removed file paths (for the startup log).
    """
    removed: list[str] = []
    runtime_dir = data_dir / "runtime"
    for name in ("backend.json", "web-backend.json"):
        path = runtime_dir / name
        try:
            if not path.is_file():
                continue
            payload = json.loads(path.read_text(encoding="utf-8"))
            pid = int(payload.get("pid") or 0)
        except (OSError, ValueError, TypeError):
            continue
        if pid == os.getpid() or _pid_alive(pid):
            continue
        try:
            path.unlink(missing_ok=True)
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
    config.ensure_dirs()
    stale = _cleanup_stale_handshakes(config.app_data_dir())
    if stale:
        print(f"cleaned stale handshake files: {', '.join(stale)}", file=sys.stderr)

    log_dir = Path(args.log_dir) if args.log_dir else config.logs_dir()
    log = LogHub(log_dir, side="backend")
    token = args.token or new_token()
    started = time.time()
    log.write("process", "start", pid=os.getpid(), parent_pid=args.parent_pid, host=args.host, log_dir=str(log_dir))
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
            owner=args.owner,
            data_dir=config.app_data_dir(),
            log_dir=log_dir,
        )
        # Runtime-emitted events fall back to the last trace that touched the
        # session, so a tool/turn event can still be found by trace id.
        hub.set_trace_resolver(lambda session_id: state.trace_for(session_id))
        log.write("process", "startup_phase", phase="service_start")
        await service.start()
        log.write("process", "startup_phase", phase="listening")

    app = create_app(state)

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
        "owner": args.owner,
        "parent_pid": args.parent_pid,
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
                # Graceful drain: in-flight turns get (timeout - 5s) to finish;
                # the reserve covers pool/index teardown. drain never kills a
                # running Agent turn unless the grace expires or timeout <= 5.
                drain = max(args.shutdown_timeout - 5.0, 1.0)
                await asyncio.wait_for(service.shutdown(drain_timeout=drain), timeout=args.shutdown_timeout)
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


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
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
        print(f"agent-workbench-server failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())