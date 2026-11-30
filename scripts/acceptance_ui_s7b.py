"""S7b UI acceptance: render the pages touched in S7b from the real build.

Captures page 1 (topology detail + memory summary entry), page 4 (memory centre
with audit filters) and page 5 (supervision spark chart), checks the PNG bytes,
closes the window with WM_CLOSE and verifies the backend was reaped.

Run: .venv/Scripts/python.exe scripts/acceptance_ui_s7b.py
JSON: artifacts/migration/s7b/ui_result.json
"""

from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
ARTIFACT = REPO_ROOT / "artifacts" / "migration" / "s7b"
EXE = REPO_ROOT / "frontend" / "build" / "windows" / "x64" / "runner" / "Release" / "agent_workbench_ui.exe"

user32 = ctypes.windll.user32


def _visible_windows(pid: int) -> list[int]:
    handles: list[int] = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def _callback(hwnd, _param):  # noqa: ANN001
        if not user32.IsWindowVisible(hwnd):
            return True
        owner = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid:
            handles.append(hwnd)
        return True

    user32.EnumWindows(_callback, 0)
    return handles


def run_page(page: int) -> dict[str, object]:
    out = ARTIFACT / "capture" / f"page{page}"
    root = ARTIFACT / f"root_p{page}"
    for name in ("data", "logs", "runtime", "workspace"):
        (root / name).mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env["AW_BASE_DIR"] = str(root)
    env["AW_REPO_ROOT"] = str(REPO_ROOT)
    ready = root / "runtime" / "ui_ready.json"
    backend = root / "runtime" / "backend.json"
    for path in (ready, backend):
        if path.exists():
            path.unlink()
    out.mkdir(parents=True, exist_ok=True)
    png = out / f"page{page}.png"
    for stale in out.glob("*.png"):
        stale.unlink()

    ui = subprocess.Popen(
        [str(EXE), f"--page={page}", f"--capture={out}"],
        cwd=str(EXE.parent),
        env=env,
    )
    result: dict[str, object] = {"page": page}
    try:
        deadline = time.time() + 140
        while time.time() < deadline:
            if png.exists() and png.stat().st_size > 0:
                break
            if ui.poll() is not None:
                break
            time.sleep(0.4)
        result["png"] = str(png)
        result["bytes"] = png.stat().st_size if png.exists() else 0
        result["ok"] = int(result["bytes"]) > 20000  # type: ignore[arg-type]

        windows = _visible_windows(ui.pid)
        result["window_found"] = bool(windows)
        if windows:
            user32.PostMessageW(windows[0], 0x0010, 0, 0)
        try:
            result["ui_exit_code"] = ui.wait(timeout=40)
        except subprocess.TimeoutExpired:
            ui.kill()
            result["ui_exit_code"] = -1
        time.sleep(1.2)
        result["backend_removed"] = not backend.exists()
    finally:
        if ui.poll() is None:
            ui.kill()
    return result


def main() -> int:
    ARTIFACT.mkdir(parents=True, exist_ok=True)
    if not EXE.exists():
        payload = {"ok": False, "detail": f"exe missing: {EXE}"}
        (ARTIFACT / "ui_result.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(json.dumps(payload, ensure_ascii=False))
        return 1
    pages = [0, 1, 4, 5]
    results = [run_page(page) for page in pages]
    ok = bool(results) and all(bool(item.get("ok")) for item in results)
    payload = {"ok": ok, "results": results}
    (ARTIFACT / "ui_result.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(payload, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())