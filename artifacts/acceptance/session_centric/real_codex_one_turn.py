from __future__ import annotations

import asyncio
import json
import os
import shutil
import tempfile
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


async def main() -> None:
    root = Path(tempfile.mkdtemp(prefix="aw_codex_"))
    workspace = root / "workspace"
    workspace.mkdir()
    (workspace / "README.md").write_text("Codex acceptance workspace\n", encoding="utf-8")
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
        memory=MemoryService(root / "memory.db", project_id="codex-e2e"),
    )
    service = AppService(
        repo=repo,
        credentials=CredentialStore(repo.secrets),
        conversations=ConversationManager(root / "conversations.db"),
        event_bus=bus,
        runtime=runtime,
    )
    session = service.create_session(
        name="Codex 真实单轮",
        adapter_type="codex",
        workspace_path=str(workspace),
    )
    print("SESSION", session.id, session.adapter_type, session.model_config_id, flush=True)
    await runtime.start()
    try:
        service.send_message(session.id, "只回复两个字：收到。不要调用任何工具。")
        last = None
        for i in range(180):
            await asyncio.sleep(1)
            turns = repo.turns.list_by_session(session.id)
            if turns:
                turn = turns[0]
                if turn.status != last:
                    print("TURN", turn.id, turn.status, turn.error, flush=True)
                    last = turn.status
                if turn.status in ("completed", "failed", "interrupted", "budget_blocked"):
                    messages = repo.messages.list(session.id)
                    print("MESSAGES", json.dumps(
                        [{"role": m.role, "kind": m.kind, "content": m.content} for m in messages],
                        ensure_ascii=False,
                    ), flush=True)
                    print("SESSION_STATUS", repo.sessions.get(session.id).status, flush=True)
                    return
        print("TIMEOUT", flush=True)
    finally:
        await runtime.shutdown()
        shutil.rmtree(root, ignore_errors=True)


asyncio.run(main())
