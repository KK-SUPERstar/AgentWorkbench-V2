import ctypes
from ctypes import wintypes

user32 = ctypes.windll.user32


class POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


def info(hwnd):
    if not hwnd:
        return "None"
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    buf = ctypes.create_unicode_buffer(256)
    user32.GetWindowTextW(hwnd, buf, 256)
    cls = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, cls, 256)
    return f"hwnd={hwnd} pid={pid.value} title=[{buf.value}] class=[{cls.value}]"


fg = user32.GetForegroundWindow()
print("foreground:", info(fg))
for x, y in [(700, 300), (169, 210), (50, 115), (400, 60), (1200, 400)]:
    h = user32.WindowFromPoint(POINT(x, y))
    print(f"point({x},{y}) ->", info(h))
