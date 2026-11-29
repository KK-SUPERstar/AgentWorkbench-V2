"""Exercises the real WebPlaywrightAdapter contract against the local fixture.

Still not a ChatGPT/Claude integration: it proves the adapter's five methods,
DOM observer wiring, completion detection and reload re-binding.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from p0_web_feasibility import FIXTURE, HTML  # noqa: E402

from agent_workbench.adapters.web_playwright import WebChatProfile, WebPlaywrightAdapter  # noqa: E402

OUT = ROOT / "artifacts" / "p0" / "web_adapter_contract.json"


async def main() -> int:
    FIXTURE.parent.mkdir(parents=True, exist_ok=True)
    FIXTURE.write_text(HTML, encoding="utf-8")
    profile = WebChatProfile(
        name="local-fixture",
        url=FIXTURE.as_uri(),
        input_selector="#prompt",
        send_selector="#send",
        stop_selector="#stop",
        assistant_selector=".assistant",
        copy_selector="#copy",
        error_selector="#error",
        user_selector=".user",
        headless=True,
    )
    adapter = WebPlaywrightAdapter(profile, timeout_s=20)
    result = {"status": "fail", "steps": []}
    try:
        await adapter.start()
        result["steps"].append({"start": await adapter.get_status()})
        await adapter.send_message("first")
        await adapter.wait_for_completion()
        first = await adapter.get_output()
        result["first"] = {"output": first, "status": await adapter.get_status()}
        result["steps"].append({"first": result["first"]})

        await adapter._page.reload()
        await adapter.rebind()
        await adapter.send_message("second")
        await adapter.wait_for_completion()
        second = await adapter.get_output()
        result["second"] = {"output": second, "status": await adapter.get_status()}
        result["steps"].append({"second": result["second"]})

        result["status"] = "pass" if first.strip() and second.strip() else "fail"
    except Exception as exc:  # noqa: BLE001
        result["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        await adapter.close()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
