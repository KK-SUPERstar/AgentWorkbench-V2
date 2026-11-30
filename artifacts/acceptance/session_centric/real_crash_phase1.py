from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

from agent_workbench.application.service import AppService
from agent_workbench.runtime.conversation import ConversationManager
from agent_workbench.runtime.events import EventBus
from agent_workbench.runtime.manager import RuntimeManager
from agent_workbench.runtime.memory import MemoryService
from agent_workbench.security.credentials import CredentialStore
from agent_workbench.storage.database import Database
from agent_workbench.storage.migrations import apply_migrations
from agent_workbench.storage.repositories import Repository


def build(root: Path):
    db = Database(root / "workbench.db")
    apply_migrations(db)
    repo = Repository(db)
    bus = EventBus()
    bus.set_journal(repo.events)
    runtime = RuntimeManager(
        repo=repo,
        credentials=CredentialStore(repo.secrets),
        event_bus=bus,
        conversations=ConversationManager(root / "conversations.db"),
        memory=MemoryService(root / "memory.db", project_id="crash"),
    )
    service = AppService(
        repo=repo,
        credentials=CredentialStore(repo.secrets),
        conversations=ConversationManager(root / "conversations.db"),
        event_bus=bus,
        runtime=runtime,
    )
    return repo, runtime, service


async def main() -> None:
    root = Path(os.environ["AW_CRASH_ROOT"])
    root.mkdir(parents=True, exist_ok=True)
    workspace = root / "workspace"
    workspace.mkdir(exist_ok=True)
    (workspace / "README.md").write_text("crash window\n", encoding="utf-8")
    marker = root / "running.json"
    repo, runtime, service = build(root)
    model = service.ensure_codex_model()
    agent = service.create_agent(
        name="崩溃验收",
        model_config_id=model.id,
        adapter_type="codex",
        default_workspace=str(workspace),
    )
    session = service.create_session(name="CrashTurn", agent_id=agent.id)
    await runtime.start()
    runtime.ensure_worker(session.id).enqueue_user(
        "先不要回复。请使用终端执行 Start-Sleep -Seconds 60，然后回复：崩溃验收完成。",
    )
    print("PHASE1_ENQUEUED", session.id, flush=True)
    deadline = asyncio.get_running_loop().time() + 90
    while asyncio.get_running_loop().time() < deadline:
        turns = repo.turns.list_by_session(session.id)
        if turns and turns[-1].status == "running":
            payload = {
                "pid": os.getpid(),
                "session_id": session.id,
                "turn_id": turns[-1].id,
                "root": str(root),
            }
            marker.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            print("PHASE1_TURN_RUNNING", json.dumps(payload, ensure_ascii=False), flush=True)
            # Stay alive until the parent hard-kills this process. A completed
            # turn means the kill window was missed and this run is invalid.
            while True:
                turns = repo.turns.list_by_session(session.id)
                if turns and turns[-1].status in ("completed", "failed", "interrupted"):
                    print("PHASE1_TURN_ENDED_TOO_EARLY", turns[-1].status, flush=True)
                    sys.exit(3)
                await asyncio.sleep(0.05)
        await asyncio.sleep(0.05)
    print("PHASE1_NEVER_RUNNING", flush=True)
    await runtime.shutdown()
    sys.exit(2)


asyncio.run(main())
