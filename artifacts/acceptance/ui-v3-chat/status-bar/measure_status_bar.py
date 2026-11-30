"""状态条性能实测脚本（真实 EventBus + UiBridge + FloatingExecutionStatusBar）。

测量项（DESIGN.md §8，禁止填理论值）：
1. 事件到达 → 槽函数返回耗时 P95（N 次采样）；
2. 槽内重绘/刷新逻辑（QElapsedTimer 包裹 `_render`）P95；
3. 空闲 CPU 占比对比（状态条隐藏 vs 显示，process_time 口径）。

运行：

    .venv/Scripts/python.exe artifacts/acceptance/ui-v3-chat/status-bar/measure_status_bar.py
原始 stdout 重定向到 measure-results.txt。
"""

from __future__ import annotations

import platform
import sys
import time
from statistics import median, quantiles

from PySide6.QtCore import QElapsedTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication

from agent_workbench.domain.entities import Session
from agent_workbench.runtime.events import EventBus
from agent_workbench.ui.bridge import UiBridge
from agent_workbench.ui.execution_status_bar import FloatingExecutionStatusBar

SAMPLES = 60
IDLE_SECONDS = 5.0


def _p95(values: list[float]) -> float:
    if not values:
        return 0.0
    q = quantiles(values, n=20)
    return q[18] if len(q) >= 19 else max(values)


def _session(sid: str) -> Session:
    return Session(
        id=sid,
        name="Demo Agent",
        model_config_id="",
        model_snapshot={"display_name": "demo-model"},
        adapter_type="pydantic_ai",
        agent_snapshot={"name": "Demo Agent"},
        status="running",
    )


def main() -> int:
    app = QApplication.instance() or QApplication([])
    bus = EventBus()
    bridge = UiBridge(bus)
    bar = FloatingExecutionStatusBar(bridge)
    bridge.event_received.connect(bar.feed)
    bar.set_session(_session("s1"))

    screen = QGuiApplication.primaryScreen()
    geom = screen.geometry() if screen else None
    dpr = screen.devicePixelRatio() if screen else 1.0
    dpi = screen.logicalDotsPerInch() if screen else 96.0

    # ---- 1. 事件 → 槽返回端到端耗时（含 bus 派发 + 信号 + feed） ----
    end_to_end_ms: list[float] = []
    render_ms: list[float] = []
    cycle = [
        ("turn_started", {"turn_id": "t1"}),
        ("assistant_delta", {"turn_id": "t1", "text": "hello world"}),
        ("tool_call", {"turn_id": "t1", "tool_call": {
            "call_id": "c1", "tool_name": "shell", "args": {"cmd": "ls -la"}
        }}),
        ("tool_result", {"turn_id": "t1", "tool_call": {
            "call_id": "c1", "tool_name": "shell", "args": {}
        }}),
        ("assistant_delta", {"turn_id": "t1", "text": "follow-up"}),
    ]

    for i in range(SAMPLES):
        kind, data = cycle[i % len(cycle)]
        t0 = time.perf_counter()
        bus.emit(kind, "s1", **data)
        t1 = time.perf_counter()
        end_to_end_ms.append((t1 - t0) * 1000.0)

        # 槽内重绘逻辑单独计时（QElapsedTimer 包裹 _render）。
        timer = QElapsedTimer()
        timer.start()
        bar._render()
        render_ms.append(timer.nsecsElapsed() / 1_000_000.0)

    # ---- 3. 空闲 CPU 对比 ----
    def idle_cpu(seconds: float) -> float:
        cpu0 = time.process_time()
        wall0 = time.perf_counter()
        while time.perf_counter() - wall0 < seconds:
            app.processEvents()
            time.sleep(0.05)
        cpu1 = time.process_time()
        wall1 = time.perf_counter()
        return (cpu1 - cpu0) / (wall1 - wall0) * 100.0

    bar.setVisible(False)
    cpu_hidden = idle_cpu(IDLE_SECONDS)
    bar.set_session(_session("s1"))
    bus.emit("turn_started", "s1", turn_id="t-idle")
    cpu_shown = idle_cpu(IDLE_SECONDS)

    print("=== FloatingExecutionStatusBar 性能实测 ===")
    print(f"Python: {platform.python_version()}  Qt: {app.applicationVersion() or 'PySide6'}")
    print(f"平台: {platform.platform()}")
    if geom:
        print(f"屏幕分辨率: {geom.width()}x{geom.height()}  DPR: {dpr}  逻辑 DPI: {dpi:.1f}")
    print(f"采样数: {SAMPLES}  空闲采样时长: {IDLE_SECONDS}s")
    print()
    print(f"事件→槽返回 P95: {_p95(end_to_end_ms):.3f} ms  (median {median(end_to_end_ms):.3f} ms, max {max(end_to_end_ms):.3f} ms)")
    print(f"槽内重绘 P95:    {_p95(render_ms):.3f} ms  (median {median(render_ms):.3f} ms, max {max(render_ms):.3f} ms)")
    print(f"空闲 CPU（条隐藏）: {cpu_hidden:.2f}%")
    print(f"空闲 CPU（条显示）: {cpu_shown:.2f}%")
    print(f"空闲 CPU 增量:     {max(0.0, cpu_shown - cpu_hidden):.2f}%")
    print()
    print("判定口径: 端到端 P95 ≤ 100ms；槽内重绘 P95 ≤ 16ms；空闲增量 ≤ 0.5%（DESIGN §8）。")

    bar.close()
    bridge.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
