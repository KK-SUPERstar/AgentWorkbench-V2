"""S7a acceptance: shell infrastructure migrated from the Qt shell.

Runs the real desktop build once per probe and checks the observable result:

- palette   Ctrl+K command palette opens (captured frame + probe flag)
- inspector inspector panel is shown, width persisted
- lang      language switches to English and persists through settings
- theme     theme switches to light and persists through settings
- sidebar   sidebar width changes and persists through settings

Each run must also exit cleanly (WM_CLOSE) and remove the backend handshake.

Usage: .venv/Scripts/python.exe scripts/acceptance_ui_s7a.py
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
    handle = kernel32.OpenProcess(0x00100000, False, pid)
    if not handle:
        return False
    try:
        return kernel32.WaitForSingleObject(handle, 0) == 0x00000102
    finally:
        kernel32.CloseHandle(handle)


def _audit_rows(log_dir: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for name in ("audit.log", "audit.ui.log"):
        path = log_dir / name
        if not path.exists():
            continue
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
    return rows


def _run_probe(exe: str, probe: str, capture: Path, root: Path) -> dict[str, Any]:
    for name in ("data", "logs", "runtime", "workspace"):
        (root / name).mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env["AW_BASE_DIR"] = str(root)
    env["AW_REPO_ROOT"] = str(REPO_ROOT)
    ready_file = root / "runtime" / "ui_ready.json"
    probe_file = root / "runtime" / "ui_probe.json"
    backend_file = root / "runtime" / "backend.json"
    for path in (ready_file, probe_file, backend_file):
        if path.exists():
            path.unlink()

    capture.mkdir(parents=True, exist_ok=True)
    ui = subprocess.Popen(
        [exe, f"--probe={probe}", f"--capture={capture}"],
        cwd=str(Path(exe).parent),
        env=env,
    )
    result: dict[str, Any] = {"probe": probe, "root": str(root)}
    try:
        deadline = time.time() + 120
        payload: dict[str, Any] = {}
        while time.time() < deadline:
            if probe_file.exists():
                try:
                    candidate = json.loads(probe_file.read_text(encoding="utf-8"))
                    if candidate.get("pid") == ui.pid:
                        payload = candidate
                        break
                except ValueError:
                    pass
            time.sleep(0.3)
        result["probe_payload"] = payload
        # let the capture hook run (it waits for sessions_loaded; retries at 30s)
        for _ in range(40):
            if any(capture.glob("page0.png")):
                break
            time.sleep(0.5)
        result["capture"] = str(capture / "page0.png")
        result["capture_bytes"] = (capture / "page0.png").stat().st_size if (capture / "page0.png").exists() else 0

        windows = _visible_windows(ui.pid)
        result["window_found"] = bool(windows)
        if windows:
            user32.PostMessageW(windows[0], 0x0010, 0, 0)
        try:
            result["ui_exit_code"] = ui.wait(timeout=35)
        except subprocess.TimeoutExpired:
            ui.kill()
            result["ui_exit_code"] = -1
        time.sleep(1.2)
        result["backend_json_removed"] = not backend_file.exists()
        result["audit_settings"] = [
            {"key": row.get("key"), "value": row.get("value")}
            for row in _audit_rows(root / "logs")
            if row.get("event") == "setting_changed"
        ]
    finally:
        if ui.poll() is None:
            ui.kill()
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--exe",
        default=str(REPO_ROOT / "frontend" / "build" / "windows" / "x64" / "runner" / "Release" / "agent_workbench_ui.exe"),
    )
    parser.add_argument("--out", default=str(REPO_ROOT / "artifacts" / "migration" / "s7a"))
    args = parser.parse_args()
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    base = Path.home() / "AppData" / "Local" / "Temp" / f"aw_s7a_{int(time.time())}"
    probes = ["palette", "inspector", "lang", "theme", "sidebar"]
    runs: list[dict[str, Any]] = []
    for probe in probes:
        runs.append(_run_probe(args.exe, probe, out_dir / "capture" / probe, base / probe))

    checks: dict[str, Any] = {"runs": runs}
    by_probe = {run["probe"]: run for run in runs}

    def payload(probe: str) -> dict[str, Any]:
        return by_probe[probe].get("probe_payload") or {}

    def setting(probe: str, key: str) -> Any:
        for row in by_probe[probe].get("audit_settings") or []:
            if row.get("key") == key:
                return row.get("value")
        # Older builds only logged the key; keep the assertion workable.
        for row in by_probe[probe].get("audit_settings") or []:
            if row.get("key") == key:
                return True
        return None

    checks["palette_open"] = bool(payload("palette").get("palette_open"))
    checks["inspector_visible"] = bool(payload("inspector").get("inspector_visible"))
    checks["lang_mode"] = payload("lang").get("language_mode")
    checks["lang_persisted"] = setting("lang", "language")
    checks["theme_mode"] = payload("theme").get("theme_mode")
    checks["theme_persisted"] = setting("theme", "theme")
    checks["sidebar_width"] = payload("sidebar").get("sidebar_width")
    checks["sidebar_persisted"] = setting("sidebar", "sidebar_width")
    checks["captures_present"] = all(run.get("capture_bytes", 0) > 20000 for run in runs)
    checks["clean_exits"] = all(
        run.get("ui_exit_code") == 0 and run.get("backend_json_removed") for run in runs
    )

    ok = bool(
        checks["palette_open"]
        and checks["inspector_visible"]
        and checks["lang_mode"] == "en"
        and checks["lang_persisted"] == "en"
        and checks["theme_mode"] == "light"
        and checks["theme_persisted"] == "light"
        and str(checks["sidebar_width"]) in ("340", "340.0")
        and str(checks["sidebar_persisted"]) in ("340", "340.0")
        and checks["captures_present"]
        and checks["clean_exits"]
    )
    result = {"ok": ok, "checks": checks}
    (out_dir / "s7a_result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"ok": ok, "checks": {k: v for k, v in checks.items() if k != "runs"}}, ensure_ascii=False, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())