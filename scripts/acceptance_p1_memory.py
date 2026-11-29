"""P1 acceptance: project memory and cross-model context reconstruction.

Uses the real DeepSeek and Ark endpoints. A project memory entry is written
through MemoryService, injected into the next run, then the same session is
switched to a different provider/model and asked for both the project fact and
a session token established before the switch.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / ".acceptance" / "p1_memory"
OUT = ROOT / "artifacts" / "acceptance" / "p1_memory.json"
PROVIDERS = ROOT / ".p0tmp" / "providers.json"
PROJECT_CODE = "IRONWOOD"
SESSION_TOKEN = "SESSION-TOKEN-55"


async def _wait_turn(service, session_id: str, after_count: int, timeout: float = 60.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        rows = service.repo.db.query(
            "SELECT * FROM turns WHERE session_id=? ORDER BY seq", (session_id,)
        )
        if len(rows) > after_count and rows[-1]["status"] in ("completed", "failed", "cancelled", "interrupted"):
            return dict(rows[-1])
        await asyncio.sleep(0.25)
    return None


async def _send(service, session_id: str, text: str) -> tuple[dict | None, str]:
    before = len(service.repo.db.query("SELECT id FROM turns WHERE session_id=?", (session_id,)))
    service.send_message(session_id, text)
    turn = await _wait_turn(service, session_id, before)
    messages = service.repo.db.query(
        "SELECT role, content FROM messages WHERE session_id=? ORDER BY rowid", (session_id,)
    )
    assistant = [m["content"] for m in messages if m["role"] == "assistant"]
    return turn, assistant[-1] if assistant else ""


async def main() -> int:
    if DATA.exists():
        shutil.rmtree(DATA)
    os.environ["AGENT_WORKBENCH_DATA_DIR"] = str(DATA / "state")
    from agent_workbench.application.service import AppService
    from agent_workbench.domain.entities import ModelConfig

    providers = json.loads(PROVIDERS.read_text(encoding="utf-8"))
    deepseek = providers["DeepSeek"]
    ark = providers["火山 豆包AI"]
    service = AppService.create()
    await service.start()

    deepseek_model = service.save_model(ModelConfig(
        id="", display_name="DeepSeek Memory", provider="deepseek",
        base_url=deepseek["base"], model_id=deepseek["model"],
        context_limit=128_000, max_output=256, timeout_s=45,
        params={"temperature": 0.0},
    ), api_key=deepseek["key"])
    ark_model = service.save_model(ModelConfig(
        id="", display_name="Ark Memory", provider="ark",
        base_url=ark["base"], model_id=ark["model"],
        context_limit=128_000, max_output=256, timeout_s=45,
        params={"temperature": 0.0},
    ), api_key=ark["key"])
    session = service.create_session(
        name="P1-Memory", model_config_id=deepseek_model.id,
        permissions={"terminal": False, "write": False},
    )

    await service.write_memory(
        service.memory.project_scope,
        f"项目代号是 {PROJECT_CODE}；发布分支是 release/ironwood。",
    )

    turn1, answer1 = await _send(service, session.id, "项目代号是什么？只回答代号。")
    turn2, answer2 = await _send(
        service, session.id,
        f"记住会话口令 {SESSION_TOKEN}，只回复 REMEMBERED。",
    )

    current = service.get_session(session.id)
    assert current is not None
    current.model_config_id = ark_model.id
    service.update_session(current)
    turn3, answer3 = await _send(
        service, session.id,
        "项目代号是什么？会话口令是什么？只回答两个值，用空格分隔。",
    )

    memory_records = await service.list_memory_records(service.memory.project_scope)
    task = service.create_task(
        title="共享记忆验收", goal="验证 Task 交接背景",
        owner_session_id=session.id, session_ids=[session.id],
    )
    await service.memory.append_task_handoff(
        task.id, turn_id="seed-turn", session_id=session.id,
        output="共享结论：库存接口使用 snake_case，交接令牌 TASK-HANDOFF-88。",
    )
    shared_context = await service.memory.context(session_id=session.id, task_id=task.id)
    ok = (
        turn1 is not None and turn1["status"] == "completed" and PROJECT_CODE in answer1
        and turn2 is not None and turn2["status"] == "completed" and "REMEMBERED" in answer2
        and turn3 is not None and turn3["status"] == "completed"
        and PROJECT_CODE in answer3 and SESSION_TOKEN in answer3
        and len(memory_records) == 1
        and "TASK-HANDOFF-88" in shared_context
    )
    payload = {
        "ok": bool(ok),
        "project_code": PROJECT_CODE,
        "session_token": SESSION_TOKEN,
        "project_memory_path": memory_records[0].path if memory_records else None,
        "project_memory_version": memory_records[0].version if memory_records else None,
        "task_shared_memory": {
            "task_id": task.id,
            "context_injected": "TASK-HANDOFF-88" in shared_context,
            "context_preview": shared_context[:500],
        },
        "turns": [
            {"phase": "deepseek_project_memory", "turn": turn1, "assistant": answer1},
            {"phase": "deepseek_session_token", "turn": turn2, "assistant": answer2},
            {"phase": "ark_cross_model_context", "turn": turn3, "assistant": answer3},
        ],
        "final_model": {
            "id": service.get_session(session.id).model_config_id,
            "name": service.get_model(service.get_session(session.id).model_config_id).display_name,
        },
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    await service.shutdown()
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
