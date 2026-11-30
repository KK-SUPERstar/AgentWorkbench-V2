"""Web 平台 DOM 探测：给任意一个已登录/待登录的 Web 聊天平台做一次结构化体检。

用途：为 WebChatProfile 收集真实选择器，避免把平台 DOM 细节写死在通用代码里。
输出：输入框、按钮、消息容器、可用 aria/id/class 候选，全部来自真实页面。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from pathlib import Path

from playwright.async_api import async_playwright

PROBE_JS = """
() => {
  const pick = (el, attrs) => {
    const out = {tag: el.tagName.toLowerCase()};
    for (const a of attrs) { const v = el.getAttribute(a); if (v) out[a] = v.slice(0, 80); }
    out.text = (el.innerText || '').trim().slice(0, 40);
    out.cls = (el.className && typeof el.className === 'string') ? el.className.slice(0, 120) : '';
    return out;
  };
  const visible = el => !!el && el.getClientRects().length > 0;
  const textareas = [...document.querySelectorAll('textarea, [contenteditable="true"]')].map(e => pick(e, ['id','placeholder','data-testid','aria-label']));
  const buttons = [...document.querySelectorAll('button')].filter(visible).slice(0, 60)
      .map(e => pick(e, ['id','aria-label','title','data-testid']));
  const bubbles = [...document.querySelectorAll('[class*=message], [class*=chat]')].slice(0, 40)
      .map(e => pick(e, ['id','data-testid'])).filter(e => e.cls);
  return {url: location.href, title: document.title, textareas, buttons, bubbles};
}
"""


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("profile")
    ap.add_argument("--visible", action="store_true")
    args = ap.parse_args()

    base = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "AgentWorkbench" / "web_profiles"
    profile_dir = base / args.profile
    profile_dir.mkdir(parents=True, exist_ok=True)

    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(
            str(profile_dir), headless=not args.visible, args=["--no-first-run"]
        )
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        await page.goto(args.url, wait_until="domcontentloaded")
        await page.wait_for_timeout(1500)
        report = await page.evaluate(PROBE_JS)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        await ctx.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
