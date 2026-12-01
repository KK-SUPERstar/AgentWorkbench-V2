"""每个 Web 账号一个 Chromium persistent context，会话各自一个 page。

为什么不是每个会话各起一个浏览器：同一个 user_data_dir 不能被两个 Chromium
同时打开（会直接报 profile in use）。这里按账号复用 context：不同账号完全
隔离（不同目录、不同 Cookie），同一账号的多个会话只多开 page，内存也更低。

只在 Runtime 的事件循环里使用；GUI 线程不要直接调用。
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any

from agent_workbench.adapters.web_profiles import WebAccount


class WebBrowserError(RuntimeError):
    pass


@dataclass
class _Entry:
    playwright: Any
    context: Any
    pages: set = field(default_factory=set)


class WebBrowserPool:
    def __init__(self) -> None:
        self._entries: dict[str, _Entry] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._closed = False

    def busy(self, account_id: str) -> bool:
        """True if this profile currently holds an open browser (GUI 登录前检查)。"""
        entry = self._entries.get(account_id)
        return bool(entry and entry.context)

    def active_accounts(self) -> list[str]:
        return [key for key, entry in self._entries.items() if entry.context]

    async def _entry(self, account: WebAccount) -> _Entry:
        if self._closed:
            raise WebBrowserError("浏览器池已关闭")
        lock = self._locks.setdefault(account.id, asyncio.Lock())
        async with lock:
            entry = self._entries.get(account.id)
            if entry is not None:
                return entry
            try:
                from playwright.async_api import async_playwright
            except ImportError as exc:
                raise WebBrowserError("未安装 Playwright，无法启动 Web Agent") from exc
            playwright = await async_playwright().start()
            try:
                context = await playwright.chromium.launch_persistent_context(
                    account.user_data_dir,
                    headless=account.headless,
                    args=["--no-first-run", "--no-default-browser-check"],
                )
            except Exception as exc:  # noqa: BLE001
                await playwright.stop()
                raise WebBrowserError(
                    f"无法打开账号 {account.label} 的浏览器目录（{account.user_data_dir}）：{exc}。"
                    "如果登录窗口正开着，请先关闭它。"
                ) from exc
            context.set_default_timeout(30_000)
            entry = _Entry(playwright=playwright, context=context)
            self._entries[account.id] = entry
            return entry

    async def new_page(self, account: WebAccount):
        entry = await self._entry(account)
        page = await entry.context.new_page()
        entry.pages.add(page)
        return page

    async def close_page(self, account_id: str, page) -> None:
        entry = self._entries.get(account_id)
        if entry is None:
            return
        entry.pages.discard(page)
        try:
            if not page.is_closed():
                await page.close()
        except Exception:
            pass

    async def close_account(self, account_id: str) -> None:
        entry = self._entries.pop(account_id, None)
        if entry is None:
            return
        for page in list(entry.pages):
            try:
                if not page.is_closed():
                    await page.close()
            except Exception:
                pass
        try:
            await entry.context.close()
        except Exception:
            pass
        try:
            await entry.playwright.stop()
        except Exception:
            pass

    async def close_all(self) -> None:
        self._closed = True
        for account_id in list(self._entries):
            await self.close_account(account_id)
        self._entries.clear()
        self._closed = False
