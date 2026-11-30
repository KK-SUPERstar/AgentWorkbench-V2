"""End-to-end check of the Codex native route through the real runtime.

It creates a throwaway AgentWorkbench data dir, starts the runtime, creates a
Codex session and sends one prompt. Nothing is mocked: the turn really goes to
`codex app-server` over stdio. If the machine cannot reach chatgpt.com the run
records `blocked` instead of pretending success.

    python scripts/codex_e2e.py --timeout 60
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def prepare_data_dir(value: str) -> Path:
    target = Path(value).expanduser().resolve()
    if target.exists():
        shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True, exist_ok=True)
    os.environ["AGENT_WORKBENCH_DATA_DIR"] = str(target)
    return target


async def run(args) -> dict:
    data_dir = prepare_data_dir(args.data_dir)
    workspace = Path(args.workspace).expanduser().resolve()
    workspace.mkdir(parents=True, exist_ok=True)
    (workspace / "README.md").write_text("# codex e2e\n\n只读探测目录。\n", encoding="utf-8")

    sys.path.insert(0, str(ROOT / "src"))
    from agent_workbench.application.service import AppService  # noqa: E402

    service = AppService.create()
    report: dict = {
        "data_dir": str(data_dir),
        "workspace": str(workspace),
        "home_mode": "shared",
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    events: list[dict] = []

    def on_event(event) -> None:
        if len(events) < 400:
            events.append({"type": event.kind, "session_id": event.session_id, "data": event.data})

    service.event_bus.subscribe(on_event)
    await service.start()
    try:
        session = service.create_session(
            name="Codex E2E",
            model_config_id="",
            workspace_path=str(workspace),
            permissions={"read": True, "write": False, "terminal": False, "dangerous": False},
            adapter_type="codex",
        )
        report["session_id"] = session.id
        report["adapter_type"] = session.adapter_type
        report["model_config_id"] = session.model_config_id
        service.send_message(session.id, args.prompt)

        deadline = time.time() + args.timeout
        final_status = ""
        while time.time() < deadline:
            current = service.get_session(session.id)
            final_status = current.status if current else ""
            messages = service.messages(session.id)
            if any(m.role == "assistant" for m in messages):
                break
            if final_status in ("failed", "paused"):
                break
            await asyncio.sleep(0.5)

        messages = service.messages(session.id)
        assistant = [m for m in messages if m.role == "assistant"]
        notes = [m for m in messages if m.role == "system"]
        report.update(
            {
                "status_after_wait": final_status,
                "assistant_messages": [m.content for m in assistant],
                "notes": [m.content for m in notes],
                "tool_calls": [
                    {
                        "tool": tc.tool_name,
                        "status": tc.status,
                        "exit_code": tc.exit_code,
                        "result": (tc.result_text or "")[:500],
                    }
                    for tc in service.tool_calls(session.id)
                ],
                "usage": assistant[-1].metadata.get("usage") if assistant and assistant[-1].metadata else None,
            }
        )
        if not assistant:
            report["blocked"] = (
                f"{int(args.timeout)}s 内没有收到助手消息；session.status={final_status or 'unknown'}"
            )
            service.stop_session(session.id)
            await asyncio.sleep(2)
            report["status_after_stop"] = (service.get_session(session.id) or session).status
        report["turn_events"] = [e for e in events if e["type"] in ("turn_started", "turn_finished", "codex_approval", "error")]
    finally:
        await service.shutdown()
        report["events_count"] = len(events)
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", default=str(ROOT / ".p0tmp" / "codex_e2e_data"))
    parser.add_argument("--workspace", default=str(ROOT / ".p0tmp" / "codex_ws"))
    parser.add_argument("--prompt", default="用一句中文回答：1+1 等于几？不要使用任何工具。")
    parser.add_argument("--timeout", type=float, default=60.0)
    parser.add_argument("--out", default=str(ROOT / "artifacts" / "acceptance" / "codex_native_e2e.json"))
    args = parser.parse_args()
    report = asyncio.run(run(args))
    report["ok"] = bool(report.get("assistant_messages")) and not report.get("blocked")
    target = Path(args.out)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    summary = {
        key: report.get(key)
        for key in ("ok", "status_after_wait", "assistant_messages", "blocked", "notes", "tool_calls")
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2, default=str)[:4000])
    return 0 if report["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
