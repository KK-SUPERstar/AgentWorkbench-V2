"""H1 模块 D 截图：真实 ``classify`` payload + 真实 Qt 错误卡 / 中断气泡。

输出到 ``artifacts/harness/h1/screenshots/``：
- 01-error-card-401.png            深色，认证失败（折叠态）
- 02-error-card-429-countdown.png 限流退避，retry_after 倒计时
- 03-error-card-incomplete-continue.png 流式不完整，「继续（新请求）」
- 04-error-card-expanded-diagnostics.png 展开原始错误 + 完整诊断
- 05-interrupted-message.png       浅色，中断消息气泡
- 06-error-card-redacted.png       凭据已脱敏（界面与诊断均无原始密钥）

运行：
    .venv/Scripts/python.exe artifacts/harness/h1/screenshot_error_card.py
"""

from __future__ import annotations

import os
import sys

import httpx
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from agent_workbench.providers.errors import classify
from agent_workbench.ui.components import ErrorCard, MessageWidget
from agent_workbench.ui.design import ThemeManager

OUT = os.path.join(os.path.dirname(__file__), "screenshots")

DARK_CANVAS = "#0B0D10"
LIGHT_CANVAS = "#F6F7F9"


def _status_error(status: int, body: dict | None = None, headers: dict | None = None) -> httpx.HTTPStatusError:
    request = httpx.Request("GET", "https://api.example.com/v1/chat")
    response = httpx.Response(status, request=request, json=body)
    for name, value in (headers or {}).items():
        response.headers[name] = value
    try:
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        return exc
    raise AssertionError("raise_for_status did not raise")


def _payload(exc: BaseException, **extra) -> dict:
    # Classify inside an except block so ``traceback.format_exc()`` captures a
    # real stack instead of ``NoneType: None``.
    try:
        raise exc
    except type(exc) as caught:
        err = classify(caught, provider="openai", model="gpt-4o", session_id="s1", turn_id="t1")
    payload = err.to_dict()
    payload.setdefault("turn_status", "failed")
    payload.setdefault("partial_text_saved", False)
    payload.setdefault("partial_chars", 0)
    payload.update(extra)
    return payload


def _frame(dark: bool, title: str) -> tuple[QWidget, QVBoxLayout]:
    root = QWidget()
    root.resize(1280, 800)
    canvas = DARK_CANVAS if dark else LIGHT_CANVAS
    root.setStyleSheet(f"QWidget#Root{{background:{canvas};}}")
    root.setObjectName("Root")
    lay = QVBoxLayout(root)
    lay.setContentsMargins(32, 26, 32, 26)
    lay.setSpacing(14)
    head = QLabel(title)
    head.setStyleSheet(
        f"color:{'#EDF0F4' if dark else '#15181D'};font-size:13px;font-weight:700;"
    )
    lay.addWidget(head)
    return root, lay


def _add_card(lay: QVBoxLayout, card: ErrorCard) -> None:
    row = QHBoxLayout()
    row.addStretch(1)
    card.setMaximumWidth(880)
    row.addWidget(card, 20)
    row.addStretch(1)
    lay.addLayout(row)
    lay.addStretch(1)


def _grab(root: QWidget, name: str) -> None:
    root.show()
    QApplication.processEvents()
    root.repaint()
    QApplication.processEvents()
    pix = root.grab()
    path = os.path.join(OUT, name)
    pix.save(path)
    print(f"saved {path}")


def main() -> int:
    app = QApplication.instance() or QApplication([])
    os.makedirs(OUT, exist_ok=True)
    theme = ThemeManager.instance()

    # 01 — 401 认证失败（深色，折叠态）。
    root, lay = _frame(True, "API Agent · 会话 s1 · 错误卡（401）")
    card = ErrorCard(_payload(_status_error(401, headers={"x-request-id": "req-401-8f3a"})))
    _add_card(lay, card)
    _grab(root, "01-error-card-401.png")
    root.close()

    # 02 — 429 限流退避，retry_after 倒计时。
    root, lay = _frame(True, "API Agent · 会话 s1 · 错误卡（429 限流）")
    card = ErrorCard(
        _payload(
            _status_error(
                429,
                body={"error": {"type": "rate_limit_exceeded"}},
                headers={"Retry-After": "5", "x-request-id": "req-429-2c1b"},
            ),
            retry_after_s=5,
        )
    )
    _add_card(lay, card)
    _grab(root, "02-error-card-429-countdown.png")
    root.close()

    # 03 — 流式不完整，提供「继续（新请求）」。
    root, lay = _frame(True, "API Agent · 会话 s1 · 错误卡（流式响应不完整）")
    card = ErrorCard(
        _payload(httpx.RemoteProtocolError("peer closed ... incomplete chunked read"))
    )
    _add_card(lay, card)
    _grab(root, "03-error-card-incomplete-continue.png")
    root.close()

    # 04 — 展开原始错误 + 完整诊断（真实堆栈）。
    root, lay = _frame(True, "API Agent · 会话 s1 · 错误卡（展开诊断）")
    card = ErrorCard(_payload(_status_error(500, headers={"x-request-id": "req-500-77de"})))
    card._toggle_raw(True)
    card._toggle_diag(True)
    _add_card(lay, card)
    _grab(root, "04-error-card-expanded-diagnostics.png")
    root.close()

    # 05 — 浅色，中断消息气泡（已保存部分文本 + 继续入口）。
    theme.set_mode("light")
    root, lay = _frame(False, "API Agent · 会话 s1 · 中断消息")
    bubble = MessageWidget(
        "assistant",
        "上一轮在生成中途中断，以下是已收到并保存的部分内容，不代表完整结果……",
        metadata={"interrupted": True, "turn_status": "interrupted"},
    )
    row = QHBoxLayout()
    row.addStretch(1)
    bubble.setMaximumWidth(720)
    row.addWidget(bubble, 20)
    row.addStretch(1)
    lay.addLayout(row)
    lay.addStretch(1)
    _grab(root, "05-interrupted-message.png")
    root.close()
    theme.set_mode("dark")

    # 06 — 凭据脱敏：界面与诊断复制内容均不出现原始密钥。
    root, lay = _frame(True, "API Agent · 会话 s1 · 错误卡（脱敏后）")
    payload = _payload(_status_error(401, headers={"x-request-id": "req-redact-001"}))
    payload["message_raw"] = (
        "Authorization: Bearer abc1234567890XYZ; Cookie: session=zzz9876; "
        "sk-leaked1234567890; connect https://admin:hunter2@db.example.com/x"
    )
    card = ErrorCard(payload)
    card._toggle_raw(True)
    card._toggle_diag(True)
    _add_card(lay, card)
    _grab(root, "06-error-card-redacted.png")
    root.close()

    return 0


if __name__ == "__main__":
    sys.exit(main())
