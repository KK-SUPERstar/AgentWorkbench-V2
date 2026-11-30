"""Web 账号的命令行辅助：可见登录窗口 / 无头登录检查。

GUI 用 QProcess 调它，避免在 Qt 线程里跑 Playwright，也避免和 Runtime 的
浏览器池共用 asyncio 对象。程序不读取或导出 Cookie，只使用浏览器自己的
profile 目录。

    python -m agent_workbench.web_profile_cli login <account_id>
    python -m agent_workbench.web_profile_cli check <account_id>
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys

from agent_workbench.adapters.web_profiles import WebAccount, WebAccountStore


def _account(account_id: str) -> WebAccount:
    account = WebAccountStore().get(account_id)
    if account is None:
        raise SystemExit(json.dumps({"ok": False, "error": f"账号不存在：{account_id}"}, ensure_ascii=False))
    return account


async def login(account_id: str) -> int:
    account = _account(account_id)
    from playwright.async_api import async_playwright

    async with async_playwright() as pw:
        try:
            context = await pw.chromium.launch_persistent_context(
                account.user_data_dir,
                headless=False,
                args=["--no-first-run", "--no-default-browser-check"],
            )
        except Exception as exc:  # noqa: BLE001
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), flush=True)
            return 3
        page = context.pages[0] if context.pages else await context.new_page()
        await page.goto(account.url, wait_until="domcontentloaded")
        print(
            json.dumps(
                {
                    "ok": True,
                    "event": "ready",
                    "account": account.id,
                    "url": page.url,
                    "message": "请在打开的浏览器里完成登录，然后关闭该窗口。",
                },
                ensure_ascii=False,
            ),
            flush=True,
        )
        try:
            while context.pages:
                await asyncio.sleep(1.0)
        except Exception:
            pass
        finally:
            try:
                await context.close()
            except Exception:
                pass
    return 0


async def check(account_id: str) -> int:
    account = _account(account_id)
    profile = account.to_web_profile()
    from playwright.async_api import async_playwright

    async with async_playwright() as pw:
        try:
            context = await pw.chromium.launch_persistent_context(
                account.user_data_dir,
                headless=True,
                args=["--no-first-run", "--no-default-browser-check"],
            )
        except Exception as exc:  # noqa: BLE001
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), flush=True)
            return 3
        page = context.pages[0] if context.pages else await context.new_page()
        logged_in = False
        try:
            await page.goto(account.url, wait_until="domcontentloaded")
            selector = profile.login_selector or profile.input_selector
            await page.wait_for_selector(selector, timeout=15_000)
            logged_in = True
        except Exception:
            logged_in = False
        payload = {
            "ok": True,
            "account": account.id,
            "logged_in": logged_in,
            "url": page.url,
            "title": await page.title(),
        }
        print(json.dumps(payload, ensure_ascii=False), flush=True)
        await context.close()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["login", "check"])
    parser.add_argument("account_id")
    args = parser.parse_args()
    if args.action == "login":
        return asyncio.run(login(args.account_id))
    return asyncio.run(check(args.account_id))


if __name__ == "__main__":
    raise SystemExit(main())
