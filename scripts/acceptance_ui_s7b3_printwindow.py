"""S7b2 desktop check: capture the workbench window after data is loaded.

``--capture`` fires on the first frame, which is before the session list arrives
(ISSUE-004 / ISSUE-009), so this probe waits for ``ui_ready.json`` to report the
sessions, then grabs the real window with PrintWindow.

Run: .venv/Scripts/python.exe scripts/acceptance_ui_s7b3_printwindow.py
PNG: artifacts/migration/s7b3/capture/printwindow.png
"""

from __future__ import annotations

import ctypes
import json
import os
import struct
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
ARTIFACT = REPO_ROOT / "artifacts" / "migration" / "s7b3"
EXE = REPO_ROOT / "frontend" / "build" / "windows" / "x64" / "runner" / "Release" / "agent_workbench_ui.exe"

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


def _windows_of(pid: int) -> list[int]:
    handles: list[int] = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def _cb(hwnd, _p):  # noqa: ANN001
        if not user32.IsWindowVisible(hwnd):
            return True
        owner = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and user32.GetWindowTextLengthW(hwnd) >= 0:
            handles.append(hwnd)
        return True

    user32.EnumWindows(_cb, 0)
    return handles


def capture(hwnd: int, out: Path) -> int:
    """Grab the window into a 32-bit BMP (no Pillow dependency)."""
    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    width, height = rect.right - rect.left, rect.bottom - rect.top
    hwnd_dc = user32.GetWindowDC(hwnd)
    mem_dc = gdi32.CreateCompatibleDC(hwnd_dc)
    bitmap = gdi32.CreateCompatibleBitmap(hwnd_dc, width, height)
    gdi32.SelectObject(mem_dc, bitmap)
    # 2 = PW_RENDERFULLCONTENT, needed for composited (Flutter) surfaces.
    user32.PrintWindow(hwnd, mem_dc, 2)

    header = BITMAPINFOHEADER()
    header.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    header.biWidth = width
    header.biHeight = height  # bottom-up: BMP native order
    header.biPlanes = 1
    header.biBitCount = 32
    header.biCompression = 0
    buffer = ctypes.create_string_buffer(width * height * 4)
    gdi32.GetDIBits(mem_dc, bitmap, 0, height, buffer, ctypes.byref(header), 0)

    file_header = struct.pack("<2sIHHI", b"BM", 14 + 40 + len(buffer), 0, 0, 54)
    info_header = struct.pack(
        "<IiiHHIIiiII", 40, width, height, 1, 32, 0, len(buffer), 2835, 2835, 0, 0
    )
    out.write_bytes(file_header + info_header + buffer.raw)

    gdi32.DeleteObject(bitmap)
    gdi32.DeleteDC(mem_dc)
    user32.ReleaseDC(hwnd, hwnd_dc)
    return out.stat().st_size


def _bmp_to_png(bmp: Path, png: Path) -> int:
    """Convert with System.Drawing (the venv has no Pillow)."""
    script = (
        "Add-Type -AssemblyName System.Drawing; "
        f"$img=[System.Drawing.Image]::FromFile('{bmp}'); "
        f"$img.Save('{png}',[System.Drawing.Imaging.ImageFormat]::Png); "
        "$img.Dispose()"
    )
    powershell = (
        f"{os.environ.get('SystemRoot', r'C:\\Windows')}"
        r"\System32\WindowsPowerShell\v1.0\powershell.exe"
    )
    subprocess.run(
        [powershell, "-NoProfile", "-NonInteractive", "-Command", script],
        check=False,
        capture_output=True,
    )
    return png.stat().st_size if png.exists() else 0


def main() -> int:
    out_dir = ARTIFACT / "capture"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / 'printwindow.bmp'
    root = ARTIFACT / "root"
    env = dict(os.environ)
    env["AW_BASE_DIR"] = str(root)
    env["AW_REPO_ROOT"] = str(REPO_ROOT)
    env.pop("AGENT_WORKBENCH_DATA_DIR", None)
    env.pop("PYTHONPATH", None)
    ready = root / "runtime" / "ui_ready.json"
    backend = root / "runtime" / "backend.json"
    for path in (ready, backend):
        if path.exists():
            path.unlink()

    ui = subprocess.Popen([str(EXE), "--page=0"], cwd=str(EXE.parent), env=env)
    payload: dict[str, object] = {"ok": False}
    try:
        deadline = time.time() + 90
        loaded = False
        while time.time() < deadline and ui.poll() is None:
            if ready.exists():
                try:
                    data = json.loads(ready.read_text(encoding="utf-8"))
                except Exception:  # noqa: BLE001 - file may be mid-write
                    data = {}
                if data.get("sessions_loaded"):
                    loaded = True
                    break
            time.sleep(0.4)
        payload["sessions_loaded"] = loaded
        time.sleep(3)

        handles = _windows_of(ui.pid)
        payload["window_found"] = bool(handles)
        if handles:
            hwnd = handles[0]
            user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002)  # TOPMOST, no move/size
            time.sleep(0.6)
            payload["bytes"] = capture(hwnd, out)
            png = out.with_suffix(".png")
            payload["png"] = str(png)
            payload["png_bytes"] = _bmp_to_png(out, png)
            user32.PostMessageW(hwnd, 0x0010, 0, 0)
        try:
            payload["ui_exit_code"] = ui.wait(timeout=40)
        except subprocess.TimeoutExpired:
            ui.kill()
            payload["ui_exit_code"] = -1
        time.sleep(1.2)
        payload["backend_removed"] = not backend.exists()
        payload["ok"] = bool(payload.get("window_found")) and int(payload.get("bytes") or 0) > 40000
    finally:
        if ui.poll() is None:
            ui.kill()

    (ARTIFACT / "printwindow_result.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(payload, ensure_ascii=False))
    return 0 if payload.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())


