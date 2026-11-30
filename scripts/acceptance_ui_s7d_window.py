"""S7d: independent session windows (B8-09) — gated capability check.

The second Flutter engine faults on this toolchain (ISSUE-021), so the runner
only exposes the feature behind AW_SESSION_WINDOWS=1 and reports
`supportsSessionWindows=false` otherwise. This script proves that:

1. the default build keeps running when the probe asks for a window,
2. the probe receives the "unsupported" error instead of a native crash,
3. exactly one window remains and the backend is still supervised,
4. `AW_SESSION_WINDOWS=1` still reproduces the crash (evidence for ISSUE-021)
   without touching the shipped default path.

Run: .venv/Scripts/python.exe scripts/acceptance_ui_s7d_window.py
JSON: artifacts/migration/s7d/window_result.json
"""

from __future__ import annotations

import asyncio
import ctypes
import json
import os
import shutil
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import acceptance_ui_s7b3_markdown as seed_module  # noqa: E402

ARTIFACT = REPO_ROOT / "artifacts" / "migration" / "s7d"
EXE = REPO_ROOT / "frontend" / "build" / "windows" / "x64" / "runner" / "Release" / "agent_workbench_ui.exe"
RUNNER_CLASS = "FLUTTER_RUNNER_WIN32_WINDOW"
WM_CLOSE = 0x0010

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.PostMessageW.restype = wintypes.BOOL
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsWindowVisible.restype = wintypes.BOOL
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.EnumWindows.argtypes = [ctypes.c_void_p, wintypes.LPARAM]
ENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


def class_name(hwnd: int) -> str:
    buffer = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buffer, 256)
    return buffer.value


def title_of(hwnd: int) -> str:
    buffer = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, buffer, 512)
    return buffer.value


def runner_windows(pid: int) -> list[int]:
    found: list[int] = []

    def _cb(hwnd, _p):  # noqa: ANN001
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and class_name(hwnd) == RUNNER_CLASS:
            found.append(hwnd)
        return True

    user32.EnumWindows(ENUMPROC(_cb), 0)
    return found


def prepare_root() -> Path:
    root = ARTIFACT / "root"
    if root.exists():
        shutil.rmtree(root, ignore_errors=True)
    for name in ("data", "logs", "runtime", "workspace"):
        (root / name).mkdir(parents=True, exist_ok=True)
    asyncio.run(seed_module.seed(root))
    return root


def launch(root: Path, enable_windows: bool) -> tuple[subprocess.Popen, dict[str, str]]:
    env = dict(os.environ)
    env["AW_BASE_DIR"] = str(root)
    env["AW_REPO_ROOT"] = str(REPO_ROOT)
    env["AW_TRAY"] = "0"
    # Same override the seed used: the backend derives its data dir from it.
    env["AGENT_WORKBENCH_DATA_DIR"] = str(root)
    env.pop("AW_SESSION_WINDOWS", None)
    if enable_windows:
        env["AW_SESSION_WINDOWS"] = "1"
    for name in ("ui_probe.json", "backend.json"):
        path = root / "runtime" / name
        if path.exists():
            path.unlink()
    process = subprocess.Popen([str(EXE), "--probe=window"], cwd=str(EXE.parent), env=env)
    return process, env


def gated_phase(root: Path) -> dict[str, object]:
    result: dict[str, object] = {}
    ui, _env = launch(root, enable_windows=False)
    try:
        deadline = time.time() + 90
        probe = root / "runtime" / "ui_probe.json"
        while time.time() < deadline and not probe.exists():
            if ui.poll() is not None:
                break
            time.sleep(0.5)
        result["probe_written"] = probe.exists()
        data = json.loads(probe.read_text(encoding="utf-8")) if probe.exists() else {}
        result["probe"] = data
        result["probe_error"] = data.get("window_error")
        result["probe_windows"] = data.get("session_windows")

        visible = [h for h in runner_windows(ui.pid) if user32.IsWindowVisible(h)]
        result["window_count"] = len(visible)
        result["window_titles"] = [title_of(h) for h in visible]
        result["alive_after_probe"] = ui.poll() is None
        result["exit_code_while_running"] = ui.poll()

        if visible:
            user32.PostMessageW(visible[0], WM_CLOSE, 0, 0)
        try:
            result["ui_exit_code"] = ui.wait(timeout=40)
        except subprocess.TimeoutExpired:
            ui.kill()
            result["ui_exit_code"] = -1
        deadline = time.time() + 20
        backend = root / "runtime" / "backend.json"
        while time.time() < deadline and backend.exists():
            time.sleep(0.5)
        result["backend_removed"] = not backend.exists()
    finally:
        if ui.poll() is None:
            ui.kill()
    result["ok"] = (
        bool(result.get("probe_written"))
        and "unsupported" in str(result.get("probe_error"))
        and result.get("probe_windows") == 0
        and result.get("window_count") == 1
        and bool(result.get("alive_after_probe"))
        and result.get("ui_exit_code") == 0
        and bool(result.get("backend_removed"))
    )
    return result


def crash_phase(root: Path) -> dict[str, object]:
    """Reproduces ISSUE-021 behind the flag; documents, does not gate the build."""
    result: dict[str, object] = {}
    ui, _env = launch(root, enable_windows=True)
    try:
        deadline = time.time() + 60
        seen_two = False
        while time.time() < deadline and ui.poll() is None:
            if len([h for h in runner_windows(ui.pid) if user32.IsWindowVisible(h)]) >= 2:
                seen_two = True
                break
            time.sleep(0.5)
        result["second_window_seen"] = seen_two
        deadline = time.time() + 60
        while time.time() < deadline and ui.poll() is None:
            time.sleep(0.5)
        result["crashed"] = ui.poll() is not None
        result["exit_code"] = ui.poll()
        result["exit_code_hex"] = (
            hex(ui.poll() & 0xFFFFFFFF) if ui.poll() is not None else None
        )
    finally:
        if ui.poll() is None:
            ui.kill()
    # The crash timing varies; a live process after 60s is recorded as
    # inconclusive rather than a pass.
    result["reproduced"] = bool(result.get("second_window_seen")) and result.get("crashed") is True
    return result


def main() -> int:
    ARTIFACT.mkdir(parents=True, exist_ok=True)
    root = prepare_root()

    payload: dict[str, object] = {"ok": False}
    payload["gated"] = gated_phase(root)
    (ARTIFACT / "window_result.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    payload["crash_repro"] = crash_phase(root)
    payload["ok"] = bool(payload["gated"].get("ok"))
    (ARTIFACT / "window_result.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(payload, ensure_ascii=False))
    return 0 if payload["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
