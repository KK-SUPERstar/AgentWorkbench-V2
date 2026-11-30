"""H1 模块 D 阶段 2 截图：真实主窗口内的错误卡 / 中断气泡 / 重试提示。

与 ``screenshot_error_card.py`` 的孤立控件截图不同，本脚本构造真实
``AppService`` + SQLite + ``MainWindowV2``，把一条真实 ``turn_errors`` 记录
和一条带 ``metadata.interrupted`` 的 assistant 消息落库后打开会话。

输出到 ``artifacts/harness/h1/screenshots/``：
- 07-error-card-in-chat.png   会话内错误卡 + 已中断气泡
- 08-retry-in-progress.png   状态条重试提示（第 N 次重试 · 等待 X 秒）

运行：
    .venv/Scripts/python.exe artifacts/harness/h1/screenshot_error_card_window.py
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["NO_PROXY"] = "127.0.0.1"
os.environ["AGENT_WORKBENCH_DATA_DIR"] = tempfile.mkdtemp(prefix="awb-shot-")

from PySide6.QtWidgets import QApplication

from agent_workbench.application.service import AppService
from agent_workbench.domain.entities import ModelConfig
from agent_workbench.runtime.events import RuntimeEvent
from agent_workbench.ui.bridge import UiBridge
from agent_workbench.ui.main_window_v2 import MainWindowV2

OUT = os.path.join(os.path.dirname(__file__), "screenshots")


async def main() -> int:
    app = QApplication.instance() or QApplication([])
    os.makedirs(OUT, exist_ok=True)

    service = AppService.create()
    try:
        model = service.save_model(ModelConfig("", "Demo", "openai", "", "local"))
        session = service.create_session(name="对账脚本编写", model_config_id=model.id)

        service.repo.turns.create(
            turn_id="turn-demo", session_id=session.id, trigger="user", status="failed",
        )
        service.repo.messages.add(
            message_id="u1", session_id=session.id, turn_id="turn-demo",
            role="user", kind="text", content="帮我写一个定时对账脚本",
        )
        service.repo.messages.add(
            message_id="a1", session_id=session.id, turn_id="turn-demo",
            role="assistant", kind="text", content="正在梳理需求与字段映射，准备生成脚本……",
            metadata={
                "interrupted": True,
                "partial": True,
                "turn_status": "interrupted",
                "finish_reason": "RateLimit",
                "turn_id": "turn-demo",
            },
        )
        payload = {
            "category": "RateLimit",
            "code": "429",
            "http_status": 429,
            "request_id": "req-demo-2c1b",
            "retryable": True,
            "partial_text_saved": True,
            "partial_chars": 18,
            "title_zh": "触发突发保护",
            "explanation_zh": "请求过于频繁，本轮在生成中途中断；已保存部分内容，可发起新请求继续。",
            "turn_id": "turn-demo",
            "session_id": session.id,
            "provider": "openai",
            "model": "gpt-4o",
        }
        service.repo.turn_errors.add(session.id, "turn-demo", payload)

        bridge = UiBridge(service.event_bus)
        window = MainWindowV2(service, bridge)
        window._current_session_id = session.id
        window._load_chat()
        window._load_context(service.get_session(session.id))
        window.resize(1440, 900)
        window.show()
        app.processEvents()
        window.repaint()
        app.processEvents()

        window.grab().save(os.path.join(OUT, "07-error-card-in-chat.png"))
        print("saved 07-error-card-in-chat.png")

        window._dispatch(
            RuntimeEvent(
                kind="adapter_retry",
                session_id=session.id,
                data={
                    "attempt": 2,
                    "delay_s": 5,
                    "category": "RateLimit",
                    "message_zh": "触发突发保护",
                },
            )
        )
        app.processEvents()
        window.repaint()
        app.processEvents()
        window.grab().save(os.path.join(OUT, "08-retry-in-progress.png"))
        print("saved 08-retry-in-progress.png")

        bridge.close()
        window.close()
    finally:
        await service.shutdown()

    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
