"""S6 acceptance: frontend-side logs, crash report and cross-process trace.

Launches the real Flutter desktop build with ``--crash-test``, lets it start the
backend, raise one framework error, sample ``ui_perf`` and shut down via
WM_CLOSE (the same path a user's close button takes). Then it verifies that the
same JSONL files contain both ``side=ui`` and ``side=backend`` rows, that the
crash record carries a stack plus the last action, and that one trace id joins
the UI request with the backend response.

Usage: .venv/Scripts/python.exe scripts/acceptance_ui_s6.py
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import subprocess
import time
from ctypes import wintypes
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
CATEGORIES = ("comm", "process", "agent", "tool", "perf", "audit", "crash")
user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)


def _visible_windows(pid: int) -> list[int]:
    handles: list[int] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def _callback(hwnd, _param):  # noqa: ANN001
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(hwnd):
            handles.append(int(hwnd))
        return True

    user32.EnumWindows(_callback, 0)
    return handles


def _pid_alive(pid: int) -> bool:
    handle = kernel32.OpenProcess(0x00100000, False, pid)  # PROCESS_SYNCHRONIZE
    if not handle:
        return False
    try:
        return kernel32.WaitForSingleObject(handle, 0) == 0x00000102
    finally:
        kernel32.CloseHandle(handle)


def _read_logs(log_dir: Path) -> dict[str, list[dict[str, Any]]]:
    rows: dict[str, list[dict[str, Any]]] = {}
    for category in CATEGORIES:
        items: list[dict[str, Any]] = []
        for name in (f"{category}.log", f"{category}.ui.log"):
            path = log_dir / name
            if not path.exists():
                continue
            for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    items.append(json.loads(line))
                except ValueError:
                    continue
        items.sort(key=lambda row: str(row.get("ts") or ""))
        rows[category] = items
    return rows


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--exe",
        default=str(REPO_ROOT / "frontend" / "build" / "windows" / "x64" / "runner" / "Release" / "agent_workbench_ui.exe"),
    )
    parser.add_argument("--state-root", default="")
    parser.add_argument("--out", default=str(REPO_ROOT / "artifacts" / "migration" / "s6"))
    args = parser.parse_args()

    root = Path(args.state_root) if args.state_root else Path(
        Path.home() / "AppData" / "Local" / "Temp" / f"aw_s6_ui_{int(time.time())}"
    )
    for name in ("data", "logs", "runtime", "workspace"):
        (root / name).mkdir(parents=True, exist_ok=True)
    (root / "workspace" / "alpha.txt").write_text("alpha", encoding="utf-8")
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    env = dict(os.environ)
    env["AW_BASE_DIR"] = str(root)
    env["AW_REPO_ROOT"] = str(REPO_ROOT)

    ready_file = root / "runtime" / "ui_ready.json"
    backend_file = root / "runtime" / "backend.json"
    for path in (ready_file, backend_file):
        if path.exists():
            path.unlink()

    ui = subprocess.Popen([args.exe, "--crash-test"], cwd=str(Path(args.exe).parent), env=env)
    result: dict[str, Any] = {"ok": False, "root": str(root), "checks": {}}
    checks = result["checks"]
    try:
        deadline = time.time() + 120
        ready: dict[str, Any] = {}
        while time.time() < deadline:
            if ready_file.exists() and backend_file.exists():
                try:
                    payload = json.loads(ready_file.read_text(encoding="utf-8"))
                    if payload.get("pid") == ui.pid:
                        ready = payload
                        break
                except ValueError:
                    pass
            time.sleep(0.3)
        checks["ui_ready"] = bool(ready)
        checks["ui_ready_sessions"] = ready.get("sessions")
        checks["backend_pid"] = json.loads(backend_file.read_text(encoding="utf-8")).get("pid") if backend_file.exists() else None

        # crash fires at 3s, perf samples at 15s
        time.sleep(20)

        windows = _visible_windows(ui.pid)
        checks["window_found"] = bool(windows)
        if windows:
            user32.PostMessageW(windows[0], 0x0010, 0, 0)  # WM_CLOSE
        try:
            exit_code = ui.wait(timeout=35)
        except subprocess.TimeoutExpired:
            ui.kill()
            exit_code = -1
        checks["ui_exit_code"] = exit_code
        time.sleep(1.5)
        checks["backend_json_removed"] = not backend_file.exists()
        backend_pid = checks["backend_pid"]
        checks["backend_process_gone"] = (not backend_pid) or (not _pid_alive(int(backend_pid)))

        logs = _read_logs(root / "logs")
        result["counts"] = {
            "ui": {cat: sum(1 for row in rows if row.get("side") == "ui") for cat, rows in logs.items()},
            "backend": {cat: sum(1 for row in rows if row.get("side") == "backend") for cat, rows in logs.items()},
        }
        ui_events = {
            cat: {row.get("event") for row in rows if row.get("side") == "ui"}
            for cat, rows in logs.items()
        }
        checks["ui_comm_events"] = sorted(ui_events["comm"])
        checks["ui_process_events"] = sorted(ui_events["process"])
        checks["ui_perf_events"] = sorted(ui_events["perf"])
        checks["ui_crash_events"] = sorted(ui_events["crash"])

        crash_rows = [row for row in logs["crash"] if row.get("side") == "ui"]
        checks["crash_stack_present"] = bool(crash_rows) and all(row.get("stack") for row in crash_rows)
        checks["crash_last_position"] = crash_rows[0].get("last_position") if crash_rows else None
        checks["crash_error"] = crash_rows[0].get("error") if crash_rows else None

        perf_rows = [row for row in logs["perf"] if row.get("side") == "ui"]
        checks["ui_perf_fields"] = bool(perf_rows) and all(
            key in perf_rows[-1] for key in ("rss_mb", "max_rss_mb", "event_loop_lag_ms")
        )

        ui_requests = {
            row.get("trace_id"): row
            for row in logs["comm"]
            if row.get("side") == "ui" and row.get("event") == "http_request" and row.get("trace_id")
        }
        backend_comm = [
            row for row in logs["comm"]
            if row.get("side") == "backend" and row.get("trace_id") in ui_requests
        ]
        checks["shared_trace_count"] = len(backend_comm)
        checks["shared_trace_sample"] = backend_comm[0].get("trace_id") if backend_comm else None
        shared_sessions = {
            row.get("session_id") for row in backend_comm if row.get("session_id")
        } & {
            row.get("session_id") for row in logs["agent"] if row.get("side") == "backend"
        }
        checks["shared_session_rows"] = len(shared_sessions)

        required_comm = {"http_request", "http_response", "ws_open"}
        required_process = {"ui_start", "backend_spawn", "backend_ready", "backend_stop", "ui_exit"}
        checks["comm_complete"] = required_comm <= ui_events["comm"]
        checks["process_complete"] = required_process <= ui_events["process"]
        checks["crash_log_present"] = bool(crash_rows)
        checks["backend_side_present"] = any(
            row.get("side") == "backend" for rows in logs.values() for row in rows
        )

        result["ok"] = bool(
            checks["ui_ready"]
            and checks["ui_exit_code"] == 0
            and checks["backend_json_removed"]
            and checks["backend_process_gone"]
            and checks["comm_complete"]
            and checks["process_complete"]
            and checks["crash_log_present"]
            and checks["crash_stack_present"]
            and checks["ui_perf_fields"]
            and checks["shared_trace_count"] > 0
            and checks["backend_side_present"]
        )
    except Exception as exc:  # noqa: BLE001
        result["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        if ui.poll() is None:
            ui.kill()

    (out_dir / "s6_ui_result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())