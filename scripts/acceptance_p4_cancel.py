"""P4 acceptance: a real model starts a long PowerShell command, then the
user cancels it. Verify the turn/tool are cancelled and the process stops
writing its heartbeat file."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / ".acceptance" / "p4_cancel"
WORKSPACE = DATA / "workspace"
OUT = ROOT / "artifacts" / "acceptance" / "p4_cancel.json"
PROVIDERS = ROOT / ".p0tmp" / "providers.json"
HEARTBEAT = "cancel_probe.log"


async def main() -> int:
    if DATA.exists():
        shutil.rmtree(DATA)
    WORKSPACE.mkdir(parents=True)
    os.environ["AGENT_WORKBENCH_DATA_DIR"] = str(DATA / "state")
    provider = json.loads(PROVIDERS.read_text(encoding="utf-8"))["DeepSeek"]
    from agent_workbench.application.service import AppService
    from agent_workbench.domain.entities import ModelConfig

    service = AppService.create()
    await service.start()
    model = service.save_model(ModelConfig(
        id="", display_name="DeepSeek P4 Cancel", provider="deepseek",
        base_url=provider["base"], model_id=provider["model"],
        context_limit=128_000, max_output=128, timeout_s=60,
        params={"temperature": 0.0},
    ), api_key=provider["key"])
    session = service.create_session(
        name="P4-Cancel", model_config_id=model.id, workspace_path=str(WORKSPACE),
        permissions={"terminal": True, "write": True},
    )
    command = (
        "$i=0; while ($i -lt 90) { Add-Content -LiteralPath 'cancel_probe.log' "
        "-Value $i; Start-Sleep -Seconds 1; $i++ }"
    )
    service.send_message(
        session.id,
        f"Call run_command exactly once with command \"{command}\" and timeout 120. "
        "Do not call any other tool.",
    )
    deadline = time.monotonic() + 90
    running = None
    while time.monotonic() < deadline:
        rows = service.repo.db.query(
            "SELECT * FROM tool_calls WHERE session_id=? AND tool_name='run_command' "
            "ORDER BY created_at", (session.id,)
        )
        if rows and rows[-1]["status"] == "running":
            running = rows[-1]
            break
        await asyncio.sleep(0.2)
    if running is None:
        result = {"ok": False, "error": "long run_command never reached running"}
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(result, ensure_ascii=False, indent=2))
        await service.shutdown()
        return 1
    probe = WORKSPACE / HEARTBEAT
    probe_deadline = time.monotonic() + 10
    while time.monotonic() < probe_deadline and not probe.exists():
        await asyncio.sleep(0.2)
    size_before_cancel = probe.stat().st_size if probe.exists() else 0
    await asyncio.sleep(2.0)
    cancelled_at = time.monotonic()
    stopped = service.stop_session(session.id)
    deadline = time.monotonic() + 30
    turn = None
    while time.monotonic() < deadline:
        rows = service.repo.db.query(
            "SELECT * FROM turns WHERE session_id=? ORDER BY started_at", (session.id,)
        )
        if rows and rows[-1]["status"] in ("cancelled", "failed", "completed"):
            turn = rows[-1]
            break
        await asyncio.sleep(0.2)
    cancel_latency = round(time.monotonic() - cancelled_at, 2)
    tool_rows = service.repo.db.query(
        "SELECT * FROM tool_calls WHERE session_id=? AND tool_name='run_command'", (session.id,)
    )
    tool = dict(tool_rows[-1]) if tool_rows else None
    size_at_cancel = probe.stat().st_size if probe.exists() else 0
    await asyncio.sleep(4.0)
    size_after_wait = probe.stat().st_size if probe.exists() else 0
    messages = service.repo.db.query(
        "SELECT content FROM messages WHERE session_id=? AND role='assistant'", (session.id,)
    )
    result = {
        "ok": (
            stopped
            and turn is not None and turn["status"] == "cancelled"
            and tool is not None and tool["status"] == "cancelled"
            and size_after_wait == size_at_cancel
            and not any("LONG-TOOL-DONE" in (m["content"] or "") for m in messages)
        ),
        "stop_requested": stopped,
        "turn": dict(turn) if turn else None,
        "tool": tool,
        "cancel_latency_s": cancel_latency,
        "heartbeat_size_before_cancel": size_before_cancel,
        "heartbeat_size_at_cancel": size_at_cancel,
        "heartbeat_size_after_4s": size_after_wait,
        "assistant_messages": [m["content"] for m in messages],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    await service.shutdown()
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
