"""Diagnose the Codex native route against the real app-server.

Usage:
    python scripts/codex_probe.py                 # account + thread only
    python scripts/codex_probe.py --home isolated # private CODEX_HOME
    python scripts/codex_probe.py --turn "..."    # also run one real turn

Exit codes: 0 healthy, 2 auth/network blocked, 3 protocol error.
No credential is read or printed; only `account/read` output is shown.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from agent_workbench.adapters.codex_app_server import (  # noqa: E402
    POOL,
    CodexAppServerError,
    CodexLaunchConfig,
)


async def probe(home: str, turn_text: str | None, timeout: float) -> dict:
    started = time.perf_counter()
    report: dict = {"home_mode": home, "steps": []}
    config = CodexLaunchConfig.build(home_mode=home, cwd=str(Path.cwd()))
    report["codex_home"] = config.codex_home
    report["command"] = config.command
    process = await POOL.get(config)
    try:
        info = await process.initialize()
        report["steps"].append("initialize")
        report["server"] = info

        account = await process.request("account/read", {"refreshToken": False}, timeout=45)
        report["account"] = account
        report["steps"].append("account/read")

        thread = await process.request(
            "thread/start",
            {"cwd": str(Path.cwd()), "approvalPolicy": "on-request", "sandbox": "read-only"},
            timeout=90,
        )
        thread_id = (thread.get("thread") or {}).get("id")
        report["thread_id"] = thread_id
        report["model"] = thread.get("model")
        report["model_provider"] = thread.get("modelProvider")
        report["steps"].append("thread/start")

        if turn_text and thread_id:
            turn = await process.request(
                "turn/start", {"threadId": thread_id, "input": [{"type": "text", "text": turn_text}]}, timeout=90
            )
            turn_id = (turn.get("turn") or {}).get("id")
            report["turn_id"] = turn_id
            report["steps"].append("turn/start")
            done = asyncio.Event()
            status = {"value": ""}

            def listener(method: str, params: dict) -> None:
                if method == "turn/completed" and params.get("threadId") == thread_id:
                    status["value"] = str((params.get("turn") or {}).get("status") or "")
                    done.set()

            process.add_listener(listener)
            try:
                await asyncio.wait_for(done.wait(), timeout=timeout)
                report["turn_status"] = status["value"]
                report["steps"].append("turn/completed")
            except asyncio.TimeoutError:
                report["turn_status"] = "timeout"
                report["blocked"] = (
                    f"回合在 {int(timeout)}s 内没有完成：模型请求未返回（多为网络不可达或账号未授权）"
                )
                try:
                    await process.request(
                        "turn/interrupt", {"threadId": thread_id, "turnId": turn_id}, timeout=20
                    )
                    report["steps"].append("turn/interrupt")
                except Exception:
                    pass
            finally:
                process.remove_listener(listener)
    finally:
        report["elapsed_s"] = round(time.perf_counter() - started, 1)
        await POOL.close_all()
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--home", choices=["shared", "isolated"], default="shared")
    parser.add_argument("--turn", default=None)
    parser.add_argument("--timeout", type=float, default=90.0)
    parser.add_argument("--out", default="artifacts/acceptance/codex_native_probe.json")
    args = parser.parse_args()
    try:
        report = asyncio.run(probe(args.home, args.turn, args.timeout))
    except CodexAppServerError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        return 3
    ok = bool(report.get("thread_id")) and not report.get("blocked")
    report["ok"] = ok
    target = Path(args.out)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2, default=str)[:4000])
    if report.get("blocked"):
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
