"""P0 Web Agent feasibility probe.

This does NOT log into ChatGPT/Claude and does not claim those sites are
automatable. It proves the mechanism the future WebPlaywrightAdapter depends
on: Chromium control, MutationObserver event delivery, multi-signal completion
detection, page reload re-binding, and error signalling.
"""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / ".p0tmp" / "web_fixture.html"
OUT = ROOT / "artifacts" / "p0" / "web_playwright_feasibility.json"

HTML = """<!doctype html>
<html><head><meta charset="utf-8"><title>Web Agent Fixture</title>
<style>
body{font-family:system-ui;margin:2rem;max-width:720px}
#messages{border:1px solid #ccc;min-height:160px;padding:1rem;white-space:pre-wrap}
.row{display:flex;gap:.5rem;margin-top:1rem}
button{padding:.5rem 1rem}
#stop{display:none;background:#fee}
#copy{display:none}
#error{display:none;color:#b00;margin-top:1rem}
</style></head><body>
<h3>Simulated chat (local fixture)</h3>
<div id="messages"></div>
<div class="row"><input id="prompt" value="hello" style="flex:1"><button id="send">Send</button><button id="stop">Stop generating</button><button id="copy">Copy</button></div>
<div id="error">Network error</div>
<script>
const messages = document.getElementById('messages');
const stop = document.getElementById('stop');
const copy = document.getElementById('copy');
const error = document.getElementById('error');
let timer = null;
window.__state = {userMessageSeen:false,stopVisible:false,textLength:0,copyEnabled:false,errorSeen:false,status:'idle'};
window.__events = [];
function publish(reason) {
  const state = {...window.__state, reason, at: performance.now()};
  window.__events.push(state);
  if (window.__notify) window.__notify(state);
}
const observer = new MutationObserver(() => publish('dom'));
observer.observe(document.body, {childList:true, subtree:true, characterData:true, attributes:true});
function refresh() {
  window.__state.userMessageSeen = !!document.querySelector('.user');
  window.__state.stopVisible = getComputedStyle(stop).display !== 'none';
  window.__state.textLength = (document.querySelector('.assistant')?.textContent || '').length;
  window.__state.copyEnabled = getComputedStyle(copy).display !== 'none';
  window.__state.errorSeen = getComputedStyle(error).display !== 'none';
  window.__state.status = window.__state.errorSeen ? 'error' : (window.__state.stopVisible ? 'generating' : (window.__state.copyEnabled ? 'done' : 'idle'));
  publish('refresh');
}
document.getElementById('send').onclick = () => {
  const text = document.getElementById('prompt').value;
  const user = document.createElement('div'); user.className='user'; user.textContent='You: '+text; messages.appendChild(user);
  const assistant = document.createElement('div'); assistant.className='assistant'; messages.appendChild(assistant);
  stop.style.display='inline-block'; copy.style.display='none'; error.style.display='none';
  let n=0; clearInterval(timer);
  timer=setInterval(()=>{
    n+=1; assistant.textContent += 'token'+n+' ';
    if(n>=8){ clearInterval(timer); stop.style.display='none'; copy.style.display='inline-block'; }
    refresh();
  },120);
  refresh();
};
document.getElementById('stop').onclick = () => { clearInterval(timer); stop.style.display='none'; refresh(); };
document.getElementById('copy').onclick = () => { refresh(); };
window.__triggerError = () => { error.style.display='block'; refresh(); };
refresh();
</script></body></html>
"""


async def wait_for_state(page, predicate, timeout=8.0):
    deadline = time.perf_counter() + timeout
    while time.perf_counter() < deadline:
        state = await page.evaluate("window.__state")
        if predicate(state):
            return state
        await asyncio.sleep(0.05)
    raise TimeoutError(f"state predicate not met; last={await page.evaluate('window.__state')}")


async def main() -> dict:
    FIXTURE.parent.mkdir(parents=True, exist_ok=True)
    FIXTURE.write_text(HTML, encoding="utf-8")
    OUT.parent.mkdir(parents=True, exist_ok=True)

    events: list[dict] = []

    async def on_event(state: dict) -> None:
        events.append(state)

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        page = await browser.new_page()
        await page.expose_function("__notify", on_event)
        await page.goto(FIXTURE.as_uri())
        await page.evaluate("window.__notify = window.__notify || (()=>{})")

        t0 = time.perf_counter()
        await page.click("#send")
        generating = await wait_for_state(page, lambda s: s["stopVisible"] and s["textLength"] > 0)
        done = await wait_for_state(page, lambda s: (not s["stopVisible"]) and s["copyEnabled"] and s["textLength"] > 0)
        latency_ms = int((time.perf_counter() - t0) * 1000)
        text = await page.inner_text(".assistant")
        observer_event_count = len(events)

        # Reload: the page loses its observer; the adapter must re-inject it.
        await page.reload()
        await page.evaluate("window.__notify = window.__notify || (()=>{})")
        await page.evaluate(
            """() => {
            window.__state={userMessageSeen:false,stopVisible:false,textLength:0,copyEnabled:false,errorSeen:false,status:'idle'};
            const o=new MutationObserver(()=>{ window.__state.reason='dom'; });
            o.observe(document.body,{childList:true,subtree:true,characterData:true,attributes:true});
            window.__rebound = true;
            }"""
        )
        rebound = await page.evaluate("window.__rebound === true")
        await page.click("#send")
        done2 = await wait_for_state(page, lambda s: (not s["stopVisible"]) and s["copyEnabled"])
        text2 = await page.inner_text(".assistant")

        await page.evaluate("window.__triggerError()")
        error = await wait_for_state(page, lambda s: s["errorSeen"])

        await browser.close()

    result = {
        "status": "pass" if done["copyEnabled"] and done2["copyEnabled"] and error["errorSeen"] else "fail",
        "browser": "chromium headless (Playwright)",
        "fixture": "local simulated chat; NOT ChatGPT/Claude",
        "generating_state": generating,
        "done_state": done,
        "done_text": text,
        "detection_latency_ms": latency_ms,
        "mutation_observer_events": observer_event_count,
        "reload_rebound": rebound,
        "reload_done_text": text2,
        "error_state": error,
        "limitations": [
            "No real web AI account was used.",
            "Platform DOM selectors and completion signals remain unverified.",
            "Terms of service and account eligibility must be checked per platform before V1.1.",
        ],
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return result


if __name__ == "__main__":
    asyncio.run(main())
