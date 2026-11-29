"""P0 verification runner.

Default: version/import/unit-test checks only (no paid model calls).
--live: also runs the real DeepSeek runtime smoke and collaboration smoke.
--web: also runs the local Playwright DOM feasibility probe.
"""

from __future__ import annotations

import argparse
import json
import platform
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts" / "p0"


def _version(name: str) -> str:
    try:
        return version(name)
    except Exception:
        return "not-installed"


def _run(command: list[str], timeout: int = 300) -> dict:
    proc = subprocess.run(
        command, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout
    )
    return {
        "command": " ".join(command),
        "exit_code": proc.returncode,
        "stdout": proc.stdout[-8000:],
        "stderr": proc.stderr[-4000:],
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--web", action="store_true")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    previous: dict = {}
    previous_path = OUT / "p0-verification.json"
    if previous_path.exists():
        try:
            previous = json.loads(previous_path.read_text(encoding="utf-8"))
        except Exception:
            previous = {}

    result: dict = {
        "python": sys.version,
        "platform": platform.platform(),
        "versions": {
            name: _version(name)
            for name in (
                "pydantic-ai-slim", "pydantic-ai-harness", "pydantic", "PySide6", "qasync",
                "aiosqlite", "httpx", "openai", "anthropic", "pytest", "pytest-asyncio",
            )
        },
        "imports": {},
        "unit_tests": _run([sys.executable, "-m", "pytest", "-q"], timeout=180),
        "live": None,
        "web": None,
    }
    for module in (
        "agent_workbench.app",
        "agent_workbench.application.service",
        "agent_workbench.adapters.registry",
        "agent_workbench.runtime.manager",
        "agent_workbench.ui.main_window",
    ):
        try:
            __import__(module)
            result["imports"][module] = "ok"
        except Exception as exc:  # noqa: BLE001
            result["imports"][module] = f"{type(exc).__name__}: {exc}"

    if args.live:
        result["live"] = {
            "runtime": _run([sys.executable, str(ROOT / ".p0tmp" / "smoke_runtime.py")], timeout=240),
            "collaboration": _run([sys.executable, str(ROOT / ".p0tmp" / "smoke_collab.py")], timeout=240),
        }
    if args.web:
        web = _run([sys.executable, str(ROOT / "scripts" / "p0_web_feasibility.py")], timeout=180)
        result["web"] = web
        evidence = OUT / "web_playwright_feasibility.json"
        if evidence.exists():
            result["web"]["evidence"] = json.loads(evidence.read_text(encoding="utf-8"))
        adapter = _run([sys.executable, str(ROOT / "scripts" / "p0_web_adapter.py")], timeout=180)
        result["web_adapter"] = adapter
        adapter_evidence = OUT / "web_adapter_contract.json"
        if adapter_evidence.exists():
            result["web_adapter"]["evidence"] = json.loads(adapter_evidence.read_text(encoding="utf-8"))
    if not args.live:
        result["live"] = previous.get("live")
    if not args.web:
        result["web"] = previous.get("web")
        result["web_adapter"] = previous.get("web_adapter")

    result["ok"] = (
        result["unit_tests"]["exit_code"] == 0
        and all(value == "ok" for value in result["imports"].values())
        and (not args.live or all(v["exit_code"] == 0 for v in result["live"].values()))
        and (not args.web or (result["web"]["exit_code"] == 0 and result["web_adapter"]["exit_code"] == 0))
    )
    (OUT / "p0-verification.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps({"ok": result["ok"], "path": str(OUT / "p0-verification.json")}, ensure_ascii=False))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
