from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass
from typing import Any, Callable

from agent_workbench.adapters.base import AdapterNotAvailable, AgentAdapter


@dataclass(frozen=True)
class WebChatProfile:
    """Per-platform selectors. A profile must be verified before it is shipped.

    除 name/url 与三个必需选择器外，其余选择器都可以留空：留空表示该平台没有这个
    元素，适配器会退回到通用信号（例如用"回复文本停止变化"判断生成结束）。
    这样平台专属的 DOM 细节全部收敛在 profile 里，交互逻辑保持通用。
    """

    name: str
    url: str
    input_selector: str
    send_selector: str
    stop_selector: str
    assistant_selector: str
    assistant_text_selector: str = ""  # 回复正文所在子节点，留空则取整个容器文本
    copy_selector: str = ""
    error_selector: str = ""
    user_selector: str = ""
    # 平台专属扩展点，留空即不启用
    new_chat_selector: str = ""
    login_selector: str = ""       # 登录后才出现的元素，用于判断登录态
    login_button_selector: str = ""  # 登录页上的按钮，用于判断未登录
    model_button_selector: str = ""
    model_item_selector: str = ""
    file_input_selector: str = ""
    dismiss_texts: tuple[str, ...] = ()  # 首次进入时的引导/更新弹窗按钮文案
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
        self._owns_browser = True
        self._state: dict[str, Any] = {}
        self._seen_generating = False
        self._baseline_text = ""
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
        await self._page.goto(self.profile.url, wait_until="domcontentloaded")
        await self._install_observer()
        await self._wait_ready()
        self._status = "idle"

    async def attach(self, page) -> None:
        """挂到一个已经打开的 page 上（由 WebBrowserPool 按账号复用 context）。"""
        if self.profile is None:
            raise AdapterNotAvailable("Web Agent 缺少平台 profile，未通过 P0")
        self._page = page
        self._owns_browser = False
        try:
            await page.expose_function("__aw_notify", self._on_dom_event)
        except Exception:
            pass
        page.on("load", lambda _: asyncio.create_task(self._install_observer()))
        await self._install_observer()
        await self._wait_ready()
        self._status = "idle"

    async def detach(self) -> None:
        """离开 page，但不关闭共享 context。"""
        if self._page is not None:
            try:
                await self._page.evaluate(
                    "() => { if (window.__aw_observer) { window.__aw_observer.disconnect(); window.__aw_observer = null; } }"
                )
            except Exception:
                pass
        self._page = None

    async def _wait_ready(self, timeout_s: float = 25.0) -> None:
        """等对话界面出现；等不到就按"未登录"处理，给出可操作的提示。"""
        if self._page is None or self.profile is None:
            return
        try:
            await self._page.wait_for_selector(self.profile.input_selector, timeout=int(timeout_s * 1000))
        except Exception as exc:
            self._status = "login_required"
            self._emit("login_required", url=self._page.url)
            raise AdapterNotAvailable(
                f"未检测到已登录的对话界面（当前地址 {self._page.url}）；"
                f"请先在 profile 目录 {self.profile.user_data_dir} 对应的浏览器里完成登录"
            ) from exc
        await self._dismiss_overlays()

    async def _dismiss_overlays(self) -> None:
        """关掉"更新日志/首次引导"这类挡住输入的弹窗。"""
        if self._page is None or self.profile is None:
            return
        for text in self.profile.dismiss_texts:
            try:
                button = self._page.get_by_role("button", name=text).first
                if await button.count() and await button.is_visible():
                    await button.click(timeout=3000)
                    await asyncio.sleep(0.4)
            except Exception:
                continue

    async def _install_observer(self) -> None:
        if self._page is None or self.profile is None:
            return
        selectors = {
            "input": self.profile.input_selector,
            "send": self.profile.send_selector,
            "stop": self.profile.stop_selector,
            "assistant": self.profile.assistant_selector,
            "assistantText": self.profile.assistant_text_selector,
            "copy": self.profile.copy_selector,
            "error": self.profile.error_selector,
            "user": self.profile.user_selector,
        }
        script = """
        (() => {
          const sel = %s;
          function q(s) { try { return s ? document.querySelector(s) : null; } catch (e) { return null; } }
          function qa(s) { try { return s ? document.querySelectorAll(s) : []; } catch (e) { return []; } }
          function visible(el) { return !!el && el.getClientRects().length > 0; }
          function lastAssistant() {
            const els = qa(sel.assistant);
            return els.length ? els[els.length - 1] : null;
          }
          function lastText() {
            const last = lastAssistant();
            if (!last) return '';
            if (sel.assistantText) {
              const node = last.querySelector(sel.assistantText);
              return node ? (node.innerText || '') : '';
            }
            return last.innerText || '';
          }
          const state = window.__aw_state || {};
          function update(reason) {
            const last = lastAssistant();
            const stop = q(sel.stop);
            const copy = last && sel.copy ? last.querySelector(sel.copy) : null;
            const error = q(sel.error);
            state.userMessageSeen = !!q(sel.user);
            state.stopVisible = visible(stop);
            state.copyEnabled = visible(copy);
            state.errorSeen = visible(error);
            state.text = lastText();
            state.textLength = state.text.length;
            state.assistantCount = qa(sel.assistant).length;
            // 没有 copy 按钮的平台，用"停止按钮消失 + 有正文"判断完成
            const doneSignal = sel.copy ? state.copyEnabled : state.textLength > 0;
            state.status = state.errorSeen ? 'error' : (state.stopVisible ? 'generating' : (doneSignal ? 'done' : 'idle'));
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
            self._baseline_text = await self.get_output()
            # 用真实键盘事件输入：tiptap / ProseMirror 这类富文本输入框不认 fill()
            await self._page.click(self.profile.input_selector)
            await self._page.keyboard.press("Control+A")
            await self._page.keyboard.press("Delete")
            await self._page.keyboard.insert_text(message)
            await asyncio.sleep(0.1)
            sent = False
            if self.profile.send_selector:
                try:
                    if await self._page.is_visible(self.profile.send_selector):
                        await self._page.click(self.profile.send_selector)
                        sent = True
                except Exception:
                    sent = False
            if not sent:
                # 通用兜底：多数聊天页支持 Enter 直接发送
                await self._page.press(self.profile.input_selector, "Enter")
            self._emit("status", status="running")

    async def wait_for_completion(self) -> None:
        if self._page is None:
            raise AdapterNotAvailable("Web 适配器尚未启动")
        deadline = time.monotonic() + self.timeout_s
        last_text = self._baseline_text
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
            text = await self.get_output()
            now = time.monotonic()
            if text != last_text:
                last_text = text
                stable_since = now
            else:
                stable_for = 0.6 if status == "done" else 1.8
                if (
                    text.strip()
                    and text != self._baseline_text
                    and stable_since
                    and now - stable_since >= stable_for
                ):
                    # 只认"正文已经出现并稳定"：模型名、思考中占位都不算回复
                    self._status = "completed"
                    self._output = text
                    self._emit("completed", output=text)
                    return
            await asyncio.sleep(0.05)
        self._status = "failed"
        self._emit("failed", error="等待网页回复超时")
        raise TimeoutError("等待网页回复超时")

    async def get_output(self) -> str:
        if self._page is None or self.profile is None:
            return self._output
        try:
            values = await self._page.evaluate(
                """([sel, textSel]) => [...document.querySelectorAll(sel)].map(e => {
                     const node = textSel ? e.querySelector(textSel) : null;
                     if (textSel && !node) return '';
                     const host = node || e;
                     // 剥掉代码块工具条（复制/折叠/语言标签）和行号槽，只留正文
                     const clone = host.cloneNode(true);
                     clone.querySelectorAll('button, [role="button"], [class*="line-number"], [class*="linenumber"]').forEach(n => n.remove());
                     return clone.innerText || host.innerText || '';
                   })""",
                [self.profile.assistant_selector, self.profile.assistant_text_selector],
            )
            self._output = values[-1] if values else ""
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
        if not self._owns_browser:
            await self.detach()
            return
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
