"""Acceptance: real model produces command/file/test/model-output audit events."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / ".acceptance" / "p4_events"
WORKSPACE = DATA / "workspace"
OUT = ROOT / "artifacts" / "acceptance" / "p4_execution_events.json"
PROVIDERS = ROOT / ".p0tmp" / "providers.json"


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
        id="", display_name="DeepSeek P4 Events", provider="deepseek",
        base_url=provider["base"], model_id=provider["model"],
        context_limit=128_000, max_output=512, timeout_s=120,
        params={"temperature": 0.0},
    ), api_key=provider["key"])
    session = service.create_session(
        name="P4-Events", model_config_id=model.id, workspace_path=str(WORKSPACE),
        permissions={"terminal": True, "write": True},
    )
    command = (
        f'& {ROOT / ".venv" / "Scripts" / "python.exe"} -m pytest -q '
        f'{ROOT / "tests" / "test_execution_events.py"}'
    )
    service.send_message(
        session.id,
        "Call write_file exactly once to create event_probe.txt with content EVENT-OK. "
        f"Then call run_command exactly once with command `{command}` and timeout 120. "
        "Then reply EVENT-DONE. Do not call any other tool.",
    )
    deadline = time.monotonic() + 180
    turn = None
    while time.monotonic() < deadline:
        rows = service.repo.db.query(
            "SELECT * FROM turns WHERE session_id=? ORDER BY started_at", (session.id,)
        )
        if rows and rows[-1]["status"] in ("completed", "failed", "cancelled"):
            turn = rows[-1]
            break
        await asyncio.sleep(0.5)
    events = service.repo.execution_events.list(session_id=session.id, limit=1000)
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        kinds = {e.kind for e in events}
        if {"model_output", "turn_finished"} <= kinds:
            break
        await asyncio.sleep(0.2)
        events = service.repo.execution_events.list(session_id=session.id, limit=1000)
    tool_calls = service.repo.db.query(
        "SELECT tool_name,status,exit_code,result_text FROM tool_calls WHERE session_id=? ORDER BY created_at",
        (session.id,),
    )
    kinds = [e.kind for e in events]
    by_kind = {k: [e for e in events if e.kind == k] for k in set(kinds)}
    file_event = (by_kind.get("file_change") or [None])[-1]
    command_event = (by_kind.get("command") or [None])[-1]
    test_event = (by_kind.get("test_result") or [None])[-1]
    output_event = (by_kind.get("model_output") or [None])[-1]
    finish_event = (by_kind.get("turn_finished") or [None])[-1]
    probe = WORKSPACE / "event_probe.txt"
    result = {
        "ok": (
            turn is not None and turn["status"] == "completed"
            and {"tool_call", "tool_result", "command", "file_change", "test_result",
                 "model_output", "turn_finished"} <= set(kinds)
            and probe.exists() and "EVENT-OK" in probe.read_text(encoding="utf-8")
            and command_event is not None
            and test_event is not None and test_event.payload.get("exit_code") == 0
            and output_event is not None and "EVENT-DONE" in str(output_event.payload.get("text"))
            and finish_event is not None
            and (finish_event.payload.get("usage") or {}).get("requests", 0) >= 1
            and all(e.task_id for e in events if e.kind in ("turn_started", "turn_finished", "model_output"))
        ),
        "session_id": session.id,
        "turn": dict(turn) if turn else None,
        "event_counts": {k: len(v) for k, v in sorted(by_kind.items())},
        "tool_calls": [dict(r) for r in tool_calls],
        "file_change": file_event.payload if file_event else None,
        "command": command_event.payload if command_event else None,
        "test_result": test_event.payload if test_event else None,
        "model_output": output_event.payload if output_event else None,
        "usage_event": finish_event.payload if finish_event else None,
        "file_written": probe.exists(),
        "file_content": probe.read_text(encoding="utf-8") if probe.exists() else None,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    await service.shutdown()
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
