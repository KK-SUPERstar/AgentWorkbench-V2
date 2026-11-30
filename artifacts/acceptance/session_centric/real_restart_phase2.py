from __future__ import annotations

import asyncio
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

ROOT_FILE = Path(tempfile.gettempdir()) / "aw_restart_root.txt"


async def main() -> None:
    root = Path(ROOT_FILE.read_text(encoding="utf-8").strip())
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
        memory=MemoryService(root / "memory.db", project_id="restart"),
    )
    service = AppService(
        repo=repo,
        credentials=CredentialStore(repo.secrets),
        conversations=ConversationManager(root / "conversations.db"),
        event_bus=bus,
        runtime=runtime,
    )
    sub = service.list_subscriptions()[0]
    service.set_subscription_enabled(sub.id, True)
    print("PHASE2_SUB", sub.id, "cursor", sub.cursor_seq, flush=True)
    await runtime.start()
    try:
        for _ in range(960):
            await asyncio.sleep(0.25)
            turns = [
                t for t in repo.turns.list_by_session(sub.subscriber_session_id)
                if t.trigger == "subscription"
            ]
            if turns and all(t.status == "completed" for t in turns):
                print("PHASE2_A_TURNS", [(t.id, t.status, t.causation_id) for t in turns], flush=True)
                print("PHASE2_CURSOR", repo.subscriptions.get(sub.id).cursor_seq, flush=True)
                print("PHASE2_OK", flush=True)
                return
        raise TimeoutError("phase2 subscription turn did not complete")
    finally:
        await runtime.shutdown()


asyncio.run(main())
