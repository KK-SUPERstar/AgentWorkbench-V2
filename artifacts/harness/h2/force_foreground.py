import ctypes
import sys
from ctypes import wintypes

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

HWND = int(sys.argv[1]) if len(sys.argv) > 1 else 591438

# 前台窗口所在线程与我们注入线程不同，先附加输入队列再激活。
fg = user32.GetForegroundWindow()
fg_thread = user32.GetWindowThreadProcessId(fg, None)
cur_thread = kernel32.GetCurrentThreadId()
attached = user32.AttachThreadInput(cur_thread, fg_thread, True)
user32.ShowWindow(HWND, 9)  # SW_RESTORE
ok = user32.SetForegroundWindow(HWND)
user32.BringWindowToTop(HWND)
ok2 = user32.SetFocus(HWND)
if attached:
    user32.AttachThreadInput(cur_thread, fg_thread, False)

buf = ctypes.create_unicode_buffer(256)
user32.GetWindowTextW(user32.GetForegroundWindow(), buf, 256)
print(f"SetForegroundWindow={ok} SetFocus={ok2} foreground_now=[{buf.value}] hwnd={user32.GetForegroundWindow()}")
