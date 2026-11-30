"""Render Chat UI V3 high-fidelity prototype screenshots with Playwright.

Usage (no pip install required; venv already has playwright + chromium):

    G:\\AgentWorkbench\\.venv\\Scripts\\python.exe render.py

Output: ../screenshots/*.png  (relative to this file)
"""

import asyncio
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent
INDEX = ROOT / "index.html"
OUT = ROOT.parent / "screenshots"


async def make_page(browser, width, height, dsf=1):
    page = await browser.new_page(
        viewport={"width": width, "height": height},
        device_scale_factor=dsf,
    )
    page._console_errors = []  # noqa: SLF001 - diagnostic collector
    page._page_errors = []  # noqa: SLF001
    page.on("console", lambda msg: page._console_errors.append(msg.text) if msg.type == "error" else None)
    page.on("pageerror", lambda err: page._page_errors.append(str(err)))
    return page


async def load(page, theme="light", density="standard"):
    url = INDEX.as_uri() + f"?theme={theme}&density={density}"
    await page.goto(url)
    await page.wait_for_timeout(400)


async def column_metrics(page):
    return await page.evaluate(
        """() => {
            const col = document.querySelector('.stream-col');
            const r = col.getBoundingClientRect();
            return {
                colWidth: Math.round(r.width),
                colLeft: Math.round(r.left),
                colRight: Math.round(r.right),
                scrollW: document.documentElement.scrollWidth,
                innerW: window.innerWidth,
            };
        }"""
    )


async def measure_composer(page, label, text=None):
    if text is not None:
        await page.evaluate(f"() => window.__aw.setComposerText({text!r})")
    else:
        await page.evaluate("() => window.__aw.setComposerText('')")
    await page.wait_for_timeout(120)
    m = await page.evaluate("() => window.__aw.measureComposer()")
    print(f"composer-measure {label}", m)
    return m


async def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as p:
        browser = await p.chromium.launch()

        # 1. light-1440
        page = await make_page(browser, 1440, 900)
        await load(page, "light", "standard")
        m1 = await column_metrics(page)
        await page.screenshot(path=str(OUT / "light-1440.png"))
        print("light-1440", m1)

        # 2. dark-1440
        await load(page, "dark", "standard")
        await page.screenshot(path=str(OUT / "dark-1440.png"))
        print("dark-1440", await column_metrics(page))

        # 3. light-1280
        await page.set_viewport_size({"width": 1280, "height": 800})
        await load(page, "light", "standard")
        m3 = await column_metrics(page)
        await page.screenshot(path=str(OUT / "light-1280.png"))
        print("light-1280", m3)
        await page.close()

        # 4. light-125dpi (deviceScaleFactor 1.25)
        page = await make_page(browser, 1440, 900, dsf=1.25)
        await load(page, "light", "standard")
        await page.screenshot(path=str(OUT / "light-125dpi.png"))
        print("light-125dpi", await column_metrics(page))
        await page.close()

        # Composer 高度实测：空态 / 多行态 × 三档密度（getBoundingClientRect 实测）
        page = await make_page(browser, 1440, 900, dsf=1)
        await load(page, "light", "standard")
        await measure_composer(page, "standard-empty")
        sample = "\n".join([f"第 {i} 行验收内容，用于测量多行输入时 Composer 的自适应高度。" for i in range(1, 7)])
        await measure_composer(page, "standard-multiline", sample)
        await page.evaluate("() => window.__aw.setDensity('compact')")
        await measure_composer(page, "compact-empty")
        await page.evaluate("() => window.__aw.setDensity('comfortable')")
        await measure_composer(page, "comfortable-empty")
        await page.evaluate("() => window.__aw.setDensity('standard')")

        # 5 起恢复 1x 设备像素比，视口 1440×900
        # page 已为 1x
        composer_el = await page.query_selector(".composer-wrap")

        # 5. composer-ime-empty（空输入，placeholder 可见）
        await load(page, "light", "standard")
        composer_el = await page.query_selector(".composer-wrap")
        state_empty = await page.evaluate(
            """() => ({placeholder: document.getElementById('composerInput').placeholder,
                       value: document.getElementById('composerInput').value,
                       composing: window.__aw.getComposing()})"""
        )
        await composer_el.screenshot(path=str(OUT / "composer-ime-empty.png"))
        print("composer-ime-empty", state_empty)

        # 6. composer-ime-composing（预编辑：placeholder 隐藏，Enter 不发送）
        await page.evaluate("() => window.__aw.startComposing()")
        await page.wait_for_timeout(150)
        state_comp = await page.evaluate(
            """() => ({placeholder: document.getElementById('composerInput').placeholder,
                       composing: window.__aw.getComposing(),
                       preedit: document.getElementById('preedit').textContent,
                       sendDisabled: document.getElementById('sendBtn').classList.contains('disabled')})"""
        )
        await composer_el.screenshot(path=str(OUT / "composer-ime-composing.png"))
        print("composer-ime-composing", state_comp)

        # 7. composer-ime-cancelled（Esc 取消组词后空输入恢复 placeholder）
        await page.evaluate("() => window.__aw.cancelComposing()")
        await page.wait_for_timeout(150)
        state_cancel = await page.evaluate(
            """() => ({placeholder: document.getElementById('composerInput').placeholder,
                       value: document.getElementById('composerInput').value,
                       composing: window.__aw.getComposing()})"""
        )
        await composer_el.screenshot(path=str(OUT / "composer-ime-cancelled.png"))
        print("composer-ime-cancelled", state_cancel)

        # 8. tool-diff-expanded（Diff 工具卡展开）
        await load(page, "light", "standard")
        await page.evaluate("() => window.__aw.openTool('t2')")
        card = await page.query_selector('[data-tool="t2"]')
        await card.scroll_into_view_if_needed()
        await page.wait_for_timeout(150)
        await card.screenshot(path=str(OUT / "tool-diff-expanded.png"))
        print("tool-diff-expanded", await column_metrics(page))

        # 9. error-expanded（错误卡技术详情展开，限高滚动）
        await load(page, "light", "standard")
        await page.evaluate("() => window.__aw.openError()")
        err = await page.query_selector(".error-card")
        await err.scroll_into_view_if_needed()
        await page.wait_for_timeout(150)
        await err.screenshot(path=str(OUT / "error-expanded.png"))
        print("error-expanded", await column_metrics(page))

        # 10. stream-scrolled-up（流式中用户上滚，回到底部浮标出现）
        await load(page, "light", "standard")
        await page.evaluate("() => window.__aw.startComposing()")
        await page.evaluate("() => window.__aw.cancelComposing()")
        await page.evaluate("() => { document.getElementById('composerInput').value='按 V3 规范继续验收'; }")
        await page.evaluate("() => document.getElementById('composerInput').dispatchEvent(new Event('input'))")
        await page.evaluate("() => document.getElementById('sendBtn').click()")
        await page.wait_for_timeout(500)
        await page.evaluate("() => window.__aw.scrollUp(420)")
        await page.wait_for_timeout(200)
        back_visible = await page.evaluate(
            "() => document.getElementById('backBottom').classList.contains('visible')"
        )
        await page.screenshot(path=str(OUT / "stream-scrolled-up.png"))
        print("stream-scrolled-up", {"backBottomVisible": back_visible})

        # 诊断汇总
        all_console = []
        all_page = []
        for pg in browser.contexts[0].pages:
            all_console.extend(pg._console_errors)
            all_page.extend(pg._page_errors)
        print("console_errors:", all_console)
        print("page_errors:", all_page)

        await browser.close()

    # 校验：无横向滚动、内容列 <= 960
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        for w, h, tag in [(1440, 900, "1440"), (1280, 800, "1280")]:
            pg = await browser.new_page(viewport={"width": w, "height": h})
            await pg.goto(INDEX.as_uri())
            await pg.wait_for_timeout(300)
            m = await column_metrics(pg)
            ok = m["scrollW"] <= m["innerW"] and m["colWidth"] <= 960
            print(f"layout-check {tag}: {m} -> {'PASS' if ok else 'FAIL'}")
            await pg.close()
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
