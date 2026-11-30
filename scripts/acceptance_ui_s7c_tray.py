"""S7c tray acceptance: close-to-tray, restore handle, first-run hint marker.

Launches the release build without test hooks (tray enabled), checks the main
window is visible, sends WM_CLOSE and asserts the window hides instead of
quitting, then asserts the one-time hint marker was written and that a second
WM_CLOSE still does not exit. The process is terminated at the end and the
backend must be reaped by its parent watchdog.

Run: .venv/Scripts/python.exe scripts/acceptance_ui_s7c_tray.py
JSON: artifacts/migration/s7c/tray_result.json
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
import os
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
ARTIFACT = REPO_ROOT / "artifacts" / "migration" / "s7c"
EXE = REPO_ROOT / "frontend" / "build" / "windows" / "x64" / "runner" / "Release" / "agent_workbench_ui.exe"
MARKER = Path(os.environ.get("LOCALAPPDATA", "")) / "AgentWorkbench" / "tray_hint_shown"

user32 = ctypes.WinDLL("user32", use_last_error=True)
WM_CLOSE = 0x0010
WM_COMMAND = 0x0111
RUNNER_CLASS = "FLUTTER_RUNNER_WIN32_WINDOW"

# 64-bit safe prototypes: without them ctypes truncates HWND to c_int and every
# message silently lands on the wrong window.
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.PostMessageW.restype = wintypes.BOOL
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsWindowVisible.restype = wintypes.BOOL
user32.IsWindow.argtypes = [wintypes.HWND]
user32.IsWindow.restype = wintypes.BOOL
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.ShowWindow.restype = wintypes.BOOL
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetClassNameW.restype = ctypes.c_int
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.EnumWindows.argtypes = [ctypes.c_void_p, wintypes.LPARAM]
user32.EnumWindows.restype = wintypes.BOOL
ENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


def class_name(hwnd: int) -> str:
    buffer = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buffer, 256)
    return buffer.value


def windows_of(pid: int, runner_only: bool = False) -> list[int]:
    handles: list[int] = []

    def _cb(hwnd, _p):  # noqa: ANN001
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and (not runner_only or class_name(hwnd) == RUNNER_CLASS):
            handles.append(hwnd)
        return True

    user32.EnumWindows(ENUMPROC(_cb), 0)
    return handles


def run_exit_phase(env: dict[str, str], backend: Path, hint_seen: bool) -> dict[str, object]:
    """Second launch: hide to tray, then quit through the tray exit command."""
    result: dict[str, object] = {"ok": False}
    marker_before = MARKER.stat().st_mtime if MARKER.exists() else 0.0
    ui = subprocess.Popen([str(EXE)], cwd=str(EXE.parent), env=env)
    try:
        hwnd = wait_window(ui, 60)
        result["window_found"] = bool(hwnd)
        if not hwnd:
            result["detail"] = "main window never appeared"
            return result
        time.sleep(3.5)
        result["hint_not_repeated"] = (
            MARKER.exists() and hint_seen and MARKER.stat().st_mtime == marker_before
        )
        user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
        time.sleep(2.0)
        result["hidden"] = ui.poll() is None and not user32.IsWindowVisible(hwnd)

        # kMenuExit == 40002, delivered as WM_COMMAND exactly like the popup
        # menu item would after TrackPopupMenu returns its id.
        user32.PostMessageW(hwnd, WM_COMMAND, 40002, 0)
        try:
            result["exit_code"] = ui.wait(timeout=30)
        except subprocess.TimeoutExpired:
            result["exit_code"] = "timeout"
            ui.kill()
            ui.wait(timeout=20)
    finally:
        if ui.poll() is None:
            ui.kill()
            ui.wait(timeout=20)
        deadline = time.time() + 20
        while time.time() < deadline and backend.exists():
            time.sleep(0.5)
        result["backend_removed"] = not backend.exists()

    result["ok"] = (
        bool(result.get("window_found"))
        and bool(result.get("hint_not_repeated"))
        and bool(result.get("hidden"))
        and result.get("exit_code") == 0
        and bool(result.get("backend_removed"))
    )
    return result


def wait_window(ui: subprocess.Popen, timeout: float) -> int:
    deadline = time.time() + timeout
    while time.time() < deadline and ui.poll() is None:
        for handle in windows_of(ui.pid, runner_only=True):
            if user32.IsWindowVisible(handle):
                return handle
        time.sleep(0.4)
    return 0


def main() -> int:
    ARTIFACT.mkdir(parents=True, exist_ok=True)
    root = ARTIFACT / "root"
    for name in ("data", "logs", "runtime", "workspace"):
        (root / name).mkdir(parents=True, exist_ok=True)
    backend = root / "runtime" / "backend.json"
    if backend.exists():
        backend.unlink()
    if MARKER.exists():
        MARKER.unlink()

    env = dict(os.environ)
    env["AW_BASE_DIR"] = str(root)
    env["AW_REPO_ROOT"] = str(REPO_ROOT)
    env.pop("AW_TRAY", None)
    env.pop("AGENT_WORKBENCH_DATA_DIR", None)

    ui = subprocess.Popen([str(EXE)], cwd=str(EXE.parent), env=env)
    payload: dict[str, object] = {"ok": False, "marker": str(MARKER)}
    try:
        deadline = time.time() + 60
        hwnd = 0
        while time.time() < deadline and ui.poll() is None:
            handles = windows_of(ui.pid, runner_only=True)
            visible = [h for h in handles if user32.IsWindowVisible(h)]
            if visible:
                hwnd = visible[0]
                break
            time.sleep(0.4)
        payload["window_found"] = bool(hwnd)
        payload["window_class"] = class_name(hwnd) if hwnd else ""
        if not hwnd:
            payload["detail"] = "main window never appeared"
            return 1

        time.sleep(4)  # let the shell register the icon and show the balloon
        payload["marker_after_start"] = MARKER.exists()

        user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
        time.sleep(2.5)
        payload["alive_after_close"] = ui.poll() is None
        payload["visible_after_close"] = bool(user32.IsWindowVisible(hwnd))
        payload["window_alive_after_close"] = bool(user32.IsWindow(hwnd))

        user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
        time.sleep(2.0)
        payload["alive_after_second_close"] = ui.poll() is None

        user32.ShowWindow(hwnd, 5)  # SW_SHOW, what the tray double-click does
        time.sleep(1.0)
        payload["restored_visible"] = bool(user32.IsWindowVisible(hwnd))
    finally:
        if ui.poll() is None:
            ui.kill()
        try:
            payload["ui_exit_code"] = ui.wait(timeout=30)
        except subprocess.TimeoutExpired:
            payload["ui_exit_code"] = -1
        # The backend is a child process with a parent watchdog: give it time to
        # notice the dead parent and unlink its runtime descriptor.
        deadline = time.time() + 20
        while time.time() < deadline and backend.exists():
            time.sleep(0.5)
        payload["backend_removed"] = not backend.exists()

    phase2 = run_exit_phase(env, backend, payload.get("marker_after_start"))
    payload["phase2"] = phase2

    ok = (
        bool(payload.get("window_found"))
        and bool(payload.get("marker_after_start"))
        and bool(payload.get("alive_after_close"))
        and payload.get("visible_after_close") is False
        and bool(payload.get("alive_after_second_close"))
        and bool(payload.get("restored_visible"))
        and bool(payload.get("backend_removed"))
        and bool(phase2.get("ok"))
    )
    payload["ok"] = ok
    (ARTIFACT / "tray_result.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(payload, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
