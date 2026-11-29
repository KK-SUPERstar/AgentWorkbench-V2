from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass
from typing import Any, Callable

from agent_workbench.adapters.base import AdapterNotAvailable, AgentAdapter


@dataclass(frozen=True)
class WebChatProfile:
    """Per-platform selectors. A profile must be verified before it is shipped."""

    name: str
    url: str
    input_selector: str
    send_selector: str
    stop_selector: str
    assistant_selector: str
    copy_selector: str
    error_selector: str
    user_selector: str
    headless: bool = True
    user_data_dir: str | None = None
    storage_state: str | None = None


class WebPlaywrightAdapter(AgentAdapter):
    """Browser-automation adapter for a profiled web chat.

    The adapter implements the same five operations as the API adapter. It is
    intentionally not registered for V1.0 sessions: a profile is only usable
    after its own platform P0 (login, DOM, completion, terms) passes.
    """

    def __init__(self, profile: WebChatProfile | None = None, *, timeout_s: float = 180.0):
        super().__init__()
        self.profile = profile
        self.timeout_s = timeout_s
        self._pw = None
        self._browser = None
        self._context = None
        self._page = None
        self._state: dict[str, Any] = {}
        self._seen_generating = False
        self._completion = asyncio.Event()
        self._lock = asyncio.Lock()
        self._event_callback: Callable[[dict], None] | None = None

    def set_event_handler(self, handler) -> None:
        super().set_event_handler(handler)
        self._event_callback = (
            (lambda state: self._emit("dom", **state)) if handler is not None else None
        )

    async def start(self) -> None:
        if self.profile is None:
            raise AdapterNotAvailable("Web Agent 缺少平台 profile，未通过 P0")
        try:
            from playwright.async_api import async_playwright
        except ImportError as exc:
            raise AdapterNotAvailable("未安装 Playwright；请使用 requirements-web-p0.lock") from exc
        self._pw = await async_playwright().start()
        if self.profile.user_data_dir:
            self._context = await self._pw.chromium.launch_persistent_context(
                self.profile.user_data_dir,
                headless=self.profile.headless,
            )
        else:
            self._browser = await self._pw.chromium.launch(headless=self.profile.headless)
            self._context = await self._browser.new_context(storage_state=self.profile.storage_state)
        self._page = await self._context.new_page()
        await self._page.expose_function("__aw_notify", self._on_dom_event)
        self._page.on("load", lambda _: asyncio.create_task(self._install_observer()))
        await self._page.goto(self.profile.url)
        await self._install_observer()
        self._status = "idle"

    async def _install_observer(self) -> None:
        if self._page is None or self.profile is None:
            return
        selectors = {
            "input": self.profile.input_selector,
            "send": self.profile.send_selector,
            "stop": self.profile.stop_selector,
            "assistant": self.profile.assistant_selector,
            "copy": self.profile.copy_selector,
            "error": self.profile.error_selector,
            "user": self.profile.user_selector,
        }
        script = """
        (() => {
          const sel = %s;
          function visible(el) { return !!el && el.getClientRects().length > 0; }
          function lastText() {
            const els = document.querySelectorAll(sel.assistant);
            return els.length ? (els[els.length - 1].innerText || '') : '';
          }
          const state = window.__aw_state || {};
          function update(reason) {
            const stop = document.querySelector(sel.stop);
            const copy = document.querySelector(sel.copy);
            const error = document.querySelector(sel.error);
            state.userMessageSeen = !!document.querySelector(sel.user);
            state.stopVisible = visible(stop);
            state.copyEnabled = visible(copy);
            state.errorSeen = visible(error);
            state.text = lastText();
            state.textLength = state.text.length;
            state.status = state.errorSeen ? 'error' : (state.stopVisible ? 'generating' : (state.copyEnabled ? 'done' : 'idle'));
            state.reason = reason;
            state.at = Date.now();
            window.__aw_state = state;
            if (window.__aw_notify) window.__aw_notify(state);
          }
          if (window.__aw_observer) window.__aw_observer.disconnect();
          window.__aw_observer = new MutationObserver(() => update('dom'));
          window.__aw_observer.observe(document.body, {childList:true, subtree:true, characterData:true, attributes:true});
          window.__aw_rebound = true;
          update('init');
        })();
        """ % json.dumps(selectors)
        await self._page.evaluate(script)

    async def rebind(self) -> None:
        await self._install_observer()

    def _on_dom_event(self, state: dict[str, Any]) -> None:
        self._state = state
        if state.get("status") == "generating":
            self._seen_generating = True
        if state.get("status") in ("done", "error"):
            self._completion.set()
        if self._event_callback is not None:
            try:
                self._event_callback(state)
            except Exception:
                pass

    async def send_message(self, message: str) -> None:
        if self.profile is None:
            raise AdapterNotAvailable("Web Agent 未配置平台 profile")
        if self._page is None:
            await self.start()
        async with self._lock:
            if self._status == "running":
                raise RuntimeError("该 Web 适配器已有进行中的请求")
            self._status = "running"
            self._seen_generating = False
            self._output = ""
            self._completion = asyncio.Event()
            self._state = {}
            await self._page.fill(self.profile.input_selector, message)
            await self._page.click(self.profile.send_selector)
            self._emit("status", status="running")

    async def wait_for_completion(self) -> None:
        if self._page is None:
            raise AdapterNotAvailable("Web 适配器尚未启动")
        deadline = time.monotonic() + self.timeout_s
        last_text = ""
        stable_since = 0.0
        while time.monotonic() < deadline:
            if self._status == "cancelled":
                raise asyncio.CancelledError
            state = self._state
            status = state.get("status")
            if status == "generating":
                self._seen_generating = True
            if status == "error":
                self._status = "failed"
                self._emit("failed", error="网页显示网络异常")
                raise RuntimeError("网页显示网络异常")
            if status == "done" and self._seen_generating:
                text = await self.get_output()
                now = time.monotonic()
                if text and text == last_text:
                    if now - stable_since >= 0.4:
                        self._status = "completed"
                        self._output = text
                        self._emit("completed", output=text)
                        return
                else:
                    last_text = text
                    stable_since = now
            await asyncio.sleep(0.05)
        self._status = "failed"
        self._emit("failed", error="等待网页回复超时")
        raise TimeoutError("等待网页回复超时")

    async def get_output(self) -> str:
        if self._page is None or self.profile is None:
            return self._output
        try:
            values = await self._page.eval_on_selector_all(
                self.profile.assistant_selector,
                "els => els.map(e => e.innerText || '')",
            )
            self._output = values[-1] if values else self._output
        except Exception:
            pass
        return self._output

    async def get_status(self) -> str:
        return self._status

    async def cancel(self) -> None:
        if self._page is not None and self.profile is not None:
            try:
                if await self._page.is_visible(self.profile.stop_selector):
                    await self._page.click(self.profile.stop_selector)
            except Exception:
                pass
        self._status = "cancelled"
        self._completion.set()
        self._emit("cancelled", message="用户取消")

    async def close(self) -> None:
        if self._context is not None:
            await self._context.close()
        if self._browser is not None:
            await self._browser.close()
        if self._pw is not None:
            await self._pw.stop()
        self._page = None
        self._context = None
        self._browser = None
        self._pw = None
