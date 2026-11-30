"""Render the six UI v2 prototype screens with Playwright.

Usage:
    G:\\AgentWorkbench\\.venv\\Scripts\\python.exe render_shots.py
"""

import asyncio
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "screenshots"
SCREENS = ["workspace", "new-agent", "topology", "supervision", "focus", "system"]


async def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        page = await browser.new_page(
            viewport={"width": 1600, "height": 1000},
            device_scale_factor=2,
        )
        for name in SCREENS:
            url = (ROOT / "index.html").as_uri() + f"?screen={name}&shot=1"
            await page.goto(url)
            await page.wait_for_timeout(700)
            await page.screenshot(path=str(OUT / f"{name}.png"))
            size = await page.evaluate(
                "document.body.scrollWidth + 'x' + document.body.scrollHeight"
            )
            print(name, size)
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
