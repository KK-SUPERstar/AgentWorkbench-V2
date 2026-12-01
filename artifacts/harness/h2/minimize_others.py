import ctypes
from ctypes import wintypes

user32 = ctypes.windll.user32
EnumWindows = user32.EnumWindows
GetWindowTextW = user32.GetWindowTextW
GetWindowThreadProcessId = user32.GetWindowThreadProcessId
IsWindowVisible = user32.IsWindowVisible

SKIP = {591438, 262284}


@ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
def cb(hwnd, _):
    if hwnd in SKIP:
        return True
    pid = wintypes.DWORD()
    GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    buf = ctypes.create_unicode_buffer(256)
    GetWindowTextW(hwnd, buf, 256)
    title = buf.value
    klass = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, klass, 256)
    if IsWindowVisible(hwnd) and klass.value not in ("Progman", "WorkerW", "Shell_TrayWnd", "Windows.UI.Core.CoreWindow"):
        # 仅最小化其他应用主窗口，保留系统 UI
        if klass.value == "FLUTTER_RUNNER_WIN32_WINDOW":
            return True
        user32.ShowWindow(hwnd, 6)  # SW_MINIMIZE
        print("minimized:", title or klass.value)
    return True


EnumWindows(cb, 0)
print("done")
