"""Process performance sampling for the ``perf`` log category.

Uses Windows APIs through ctypes so no extra dependency (psutil) is required.
Degrades to zeros on other platforms instead of failing.
"""

from __future__ import annotations

import ctypes
import os
import sys
import threading
import time
from typing import Any


class _ProcessMemoryCounters(ctypes.Structure):
    _fields_ = [
        ("cb", ctypes.c_ulong),
        ("PageFaultCount", ctypes.c_ulong),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


class _FileTime(ctypes.Structure):
    _fields_ = [("low", ctypes.c_ulong), ("high", ctypes.c_ulong)]

    def value(self) -> int:
        return (self.high << 32) | self.low


class PerfSampler:
    def __init__(self) -> None:
        self._prev_cpu: float | None = None
        self._prev_time: float | None = None
        self._enabled = sys.platform == "win32"
        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True) if self._enabled else None
        self._psapi = ctypes.WinDLL("psapi", use_last_error=True) if self._enabled else None

    def _cpu_seconds(self) -> float | None:
        if not self._enabled or self._kernel32 is None:
            return None
        handle = self._kernel32.GetCurrentProcess()
        creation, exit_, kernel, user = _FileTime(), _FileTime(), _FileTime(), _FileTime()
        ok = self._kernel32.GetProcessTimes(
            handle,
            ctypes.byref(creation), ctypes.byref(exit_),
            ctypes.byref(kernel), ctypes.byref(user),
        )
        if not ok:
            return None
        return (kernel.value() + user.value()) / 1e7

    def _memory_mb(self) -> float | None:
        if not self._enabled or self._psapi is None or self._kernel32 is None:
            return None
        counters = _ProcessMemoryCounters()
        counters.cb = ctypes.sizeof(counters)
        handle = self._kernel32.GetCurrentProcess()
        ok = self._psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb)
        if not ok:
            return None
        return round(counters.WorkingSetSize / (1024 * 1024), 1)

    def _handles(self) -> int | None:
        if not self._enabled or self._kernel32 is None:
            return None
        count = ctypes.c_ulong(0)
        handle = self._kernel32.GetCurrentProcess()
        ok = self._kernel32.GetProcessHandleCount(handle, ctypes.byref(count))
        return int(count.value) if ok else None

    def sample(self, *, backlog: int = 0) -> dict[str, Any]:
        now = time.time()
        cpu_seconds = self._cpu_seconds()
        cpu_percent = None
        if cpu_seconds is not None and self._prev_cpu is not None and self._prev_time is not None:
            elapsed = max(now - self._prev_time, 1e-6)
            cpu_percent = round((cpu_seconds - self._prev_cpu) / elapsed * 100, 1)
        self._prev_cpu = cpu_seconds
        self._prev_time = now
        return {
            "cpu_percent": cpu_percent,
            "rss_mb": self._memory_mb(),
            "threads": threading.active_count(),
            "handles": self._handles(),
            "queue_backlog": backlog,
            "pid": os.getpid(),
        }