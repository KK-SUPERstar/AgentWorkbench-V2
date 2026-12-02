"""One-click launcher for the local AgentWorkbench web workbench.

    python -m agent_workbench.web [--port 8765] [--background] [--no-browser]

The launcher only starts the existing backend with ``--web-dist``; it does not
duplicate runtime logic. It enforces loopback binding, detects port conflicts,
generates the per-process API token through the environment (never argv), waits
for a real authenticated health check, and then opens the browser.

Execution is owned by the backend process. Closing the browser or this launcher
(in background mode) never stops running Agents.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path
from typing import Any

from agent_workbench.api.security import new_token

DEFAULT_PORT = 8765
LOOPBACK_HOSTS = {"127.0.0.1", "localhost"}
POLL_SECONDS = 0.25


def validate_web_host(host: str) -> str:
    value = (host or "").strip().lower()
    if value not in LOOPBACK_HOSTS:
        raise ValueError("web mode only listens on 127.0.0.1 (loopback)")
    return value


def port_available(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex((host, port)) != 0


def _opener() -> urllib.request.OpenerDirector:
    # Loopback must bypass the machine-wide HTTP proxy.
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _get_json(url: str, token: str | None = None, timeout: float = 2.0) -> Any:
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, headers=headers)
    with _opener().open(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def probe_existing(host: str, port: int) -> dict[str, Any] | None:
    try:
        payload = _get_json(f"http://{host}:{port}/", timeout=1.5)
    except (OSError, ValueError, urllib.error.URLError):
        return None
    if isinstance(payload, dict) and payload.get("name") == "AgentWorkbench API":
        return payload
    return None


def wait_ready(
    host: str,
    port: int,
    token: str,
    timeout: float,
    process: subprocess.Popen | None = None,
) -> tuple[dict[str, Any] | None, str]:
    deadline = time.monotonic() + timeout
    last_error = ""
    while time.monotonic() < deadline:
        if process is not None and process.poll() is not None:
            return None, f"backend exited early with code {process.returncode}"
        try:
            payload = _get_json(f"http://{host}:{port}/system/health", token=token, timeout=1.5)
        except (OSError, ValueError, urllib.error.URLError) as exc:
            last_error = f"{type(exc).__name__}: {exc}"
            time.sleep(POLL_SECONDS)
            continue
        if isinstance(payload, dict) and payload.get("status") == "ready":
            return payload, ""
        time.sleep(POLL_SECONDS)
    return None, last_error or "health check timed out"


def request_shutdown(host: str, port: int, token: str) -> None:
    request = urllib.request.Request(
        f"http://{host}:{port}/system/shutdown",
        method="POST",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
    )
    try:
        with _opener().open(request, timeout=3):
            pass
    except (OSError, urllib.error.URLError):
        pass


def _browser_url(host: str, port: int) -> str:
    """Use the user-facing localhost URL while the server stays IPv4-loopback only."""
    browser_host = "localhost" if host == "127.0.0.1" else host
    return f"http://{browser_host}:{port}/"


def _backend_args(
    *, host: str, port: int, handshake: Path, dist: Path,
    log_level: str, data_root: Path | None = None,
) -> list[str]:
    args = [
        "--host", host,
        "--port", str(port),
        "--handshake", str(handshake),
        "--web-dist", str(dist),
        "--log-level", log_level,
    ]
    if data_root is not None:
        args.extend(["--data-dir", str(data_root)])
    return args


def _show_startup_error(message: str) -> None:
    print(message, file=sys.stderr)
    if os.name != "nt" or not getattr(sys, "frozen", False):
        return
    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, message, "AgentWorkbench 启动失败", 0x10)
    except Exception:
        pass


def _open_browser_when_ready(host: str, port: int, token: str, timeout: float) -> None:
    ready, detail = wait_ready(host, port, token, timeout)
    if ready is None:
        _show_startup_error(f"本地服务未能就绪：{detail}")
        return
    webbrowser.open(_browser_url(host, port))


def _run_embedded_backend(
    backend_args: list[str], *, host: str, port: int, token: str, timeout: float,
) -> int:
    """Run the backend inside a PyInstaller one-file process and open the browser."""
    opener = threading.Thread(
        target=_open_browser_when_ready,
        args=(host, port, token, timeout),
        name="aw-browser-opener",
        daemon=True,
    )
    opener.start()
    from agent_workbench.api.server import main as server_main

    try:
        code = server_main(backend_args)
    except Exception as exc:  # noqa: BLE001
        _show_startup_error(f"AgentWorkbench 本地服务启动异常：{type(exc).__name__}: {exc}")
        return 1
    if code:
        _show_startup_error(
            f"AgentWorkbench 本地服务启动失败（代码 {code}）。\n"
            "详情请查看 %LOCALAPPDATA%\\AgentWorkbench\\logs。"
        )
    return code


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes

        handle = ctypes.windll.kernel32.OpenProcess(0x00100000, False, pid)
        if not handle:
            return False
        try:
            return ctypes.windll.kernel32.WaitForSingleObject(handle, 0) == 0x00000102
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def stop_background(handshake_path: Path) -> int:
    if not handshake_path.is_file():
        print(f"未找到运行中的 Web 后端：{handshake_path}")
        return 0
    try:
        payload = json.loads(handshake_path.read_text(encoding="utf-8"))
        pid = int(payload.get("pid") or 0)
        host = str(payload.get("host") or "127.0.0.1")
        port = int(payload.get("port") or 0)
    except (OSError, ValueError, TypeError) as exc:
        print(f"握手文件不可读：{exc}")
        return 1
    if not _pid_alive(pid):
        print(f"后端进程 {pid} 已退出；清理握手文件")
        handshake_path.unlink(missing_ok=True)
        return 0
    if not 0 < port < 65536 or probe_existing(host, port) is None:
        print(f"拒绝停止 PID {pid}：握手端口 {port} 上不是 AgentWorkbench API")
        return 1
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], check=False)
    else:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError as exc:
            print(f"停止失败：{exc}")
            return 1
    for _ in range(40):
        if not _pid_alive(pid):
            break
        time.sleep(POLL_SECONDS)
    handshake_path.unlink(missing_ok=True)
    print(f"已停止 AgentWorkbench Web 后端（PID {pid}）")
    return 0


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="agent-workbench-web", description="AgentWorkbench local web launcher")
    parser.add_argument("--host", default="127.0.0.1", help="loopback host only")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--data-dir", default="", help="override runtime data dir")
    parser.add_argument("--web-dist", default="", help="built SPA directory (default web/dist)")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--background", action="store_true", help="return after startup; backend keeps running")
    parser.add_argument("--stop", action="store_true", help="stop a backend started with --background")
    parser.add_argument("--timeout", type=float, default=30.0)
    parser.add_argument("--log-level", default="warning")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    from agent_workbench import config

    data_root = Path(args.data_dir).expanduser().resolve() if args.data_dir else config.app_data_dir()
    handshake = data_root / "runtime" / "web-backend.json"
    if args.stop:
        return stop_background(handshake)

    try:
        host = validate_web_host(args.host)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if not 0 < args.port < 65536:
        print("端口必须在 1..65535", file=sys.stderr)
        return 2
    port = args.port

    dist = Path(args.web_dist).expanduser().resolve() if args.web_dist else config.resource_path("web/dist")
    if not (dist / "index.html").is_file():
        print(f"未找到 Web 构建：{dist / 'index.html'}\n请先运行：cd web && npm run build", file=sys.stderr)
        return 2

    if not port_available(host, port):
        existing = probe_existing(host, port)
        if existing:
            url = _browser_url(host, port)
            print(f"AgentWorkbench Web 已在运行：{url}")
            if not args.no_browser:
                webbrowser.open(url)
            return 0
        print(f"端口 {port} 已被其他程序占用；请用 --port 指定其他端口", file=sys.stderr)
        return 3

    token = new_token()
    env = os.environ.copy()
    env["AGENT_WORKBENCH_API_TOKEN"] = token
    if args.data_dir:
        env["AGENT_WORKBENCH_DATA_DIR"] = str(data_root)
    backend_args = _backend_args(
        host=host,
        port=port,
        handshake=handshake,
        dist=dist,
        log_level=args.log_level,
        data_root=data_root if args.data_dir else None,
    )
    if getattr(sys, "frozen", False):
        os.environ["AGENT_WORKBENCH_API_TOKEN"] = token
        if args.data_dir:
            os.environ["AGENT_WORKBENCH_DATA_DIR"] = str(data_root)
        if args.no_browser:
            from agent_workbench.api.server import main as server_main

            return server_main(backend_args)
        return _run_embedded_backend(
            backend_args, host=host, port=port, token=token, timeout=args.timeout,
        )

    command = [sys.executable, "-m", "agent_workbench.api.server", *backend_args]
    if not args.background:
        command.extend(["--parent-pid", str(os.getpid())])

    log_path = data_root / "logs" / "web-launcher.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_handle = None
    kwargs: dict[str, Any] = {"env": env, "cwd": str(Path.cwd())}
    if args.background:
        log_handle = open(log_path, "ab", buffering=0)
        kwargs.update(
            stdin=subprocess.DEVNULL,
            stdout=log_handle,
            stderr=subprocess.STDOUT,
            close_fds=True,
        )
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "DETACHED_PROCESS", 0x00000008) | getattr(
                subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200
            )
        else:
            kwargs["start_new_session"] = True
    try:
        process = subprocess.Popen(command, **kwargs)
    finally:
        if log_handle is not None:
            log_handle.close()

    ready, detail = wait_ready(host, port, token, args.timeout, process)
    if ready is None:
        print(f"后端启动失败：{detail}", file=sys.stderr)
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
        if args.background:
            print(f"日志：{log_path}", file=sys.stderr)
        return 4

    url = _browser_url(host, port)
    if not args.no_browser:
        webbrowser.open(url)
    print(f"AgentWorkbench Web 已就绪：{url}")
    print(f"PID {process.pid} · data {data_root}")
    if args.background:
        print(f"后台运行；日志：{log_path}")
        print(f"停止：python -m agent_workbench.web --stop --data-dir \"{data_root}\"")
        return 0
    print("按 Ctrl+C 停止")
    try:
        return process.wait()
    except KeyboardInterrupt:
        request_shutdown(host, port, token)
        try:
            return process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.terminate()
            try:
                return process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                return 0


if __name__ == "__main__":
    raise SystemExit(main())
