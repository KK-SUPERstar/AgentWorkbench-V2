"""打开一个可见的、持久化的浏览器窗口，供人工完成 Web 平台登录。

这是 Web Agent 接入的第一步：登录由用户本人在官方页面完成，程序不读取、不提取、
不存储任何账号凭据，只保留浏览器自身的 Profile 目录（Cookie / 存储由浏览器管理）。

用法：
    python scripts/web_login_profile.py <平台地址> <profile 名称>

Profile 目录：%LOCALAPPDATA%\\AgentWorkbench\\web_profiles\\<profile 名称>
同名 Profile 再次打开即复用登录态（多账号就用不同名称隔离）。
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

from playwright.async_api import async_playwright


def profile_root() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    root = Path(base) / "AgentWorkbench" / "web_profiles"
    root.mkdir(parents=True, exist_ok=True)
    return root


async def main(url: str, name: str) -> int:
    user_data_dir = profile_root() / name
    user_data_dir.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as p:
        context = await p.chromium.launch_persistent_context(
            str(user_data_dir),
            headless=False,
            args=["--no-first-run", "--no-default-browser-check"],
        )
        page = context.pages[0] if context.pages else await context.new_page()
        await page.goto(url, wait_until="domcontentloaded")
        print(
            json.dumps(
                {"profile": str(user_data_dir), "url": page.url, "title": await page.title()},
                ensure_ascii=False,
            ),
            flush=True,
        )
        # 用户手动登录，关掉窗口即结束；期间不做任何页面交互
        try:
            while context.pages:
                await asyncio.sleep(1.0)
        except Exception:  # noqa: BLE001 - 窗口关闭时上下文失效属正常结束
            pass
        finally:
            try:
                await context.close()
            except Exception:  # noqa: BLE001
                pass
    return 0


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("usage: python scripts/web_login_profile.py <url> <profile_name>")
        raise SystemExit(2)
    raise SystemExit(asyncio.run(main(sys.argv[1], sys.argv[2])))
