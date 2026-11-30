from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path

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
    return repo, runtime


async def main() -> None:
    root = Path(os.environ["AW_CRASH_ROOT"])
    marker = json.loads((root / "running.json").read_text(encoding="utf-8"))
    turn_id = marker["turn_id"]
    session_id = marker["session_id"]
    repo, runtime = build(root)
    before = {
        "turns": int(repo.db.scalar("SELECT COUNT(*) FROM turns") or 0),
        "status": repo.turns.get(turn_id).status,
    }
    await runtime.start()
    try:
        turn = repo.turns.get(turn_id)
        verifications = repo.turns.list_turn_verifications("pending")
        after = {
            "turns": int(repo.db.scalar("SELECT COUNT(*) FROM turns") or 0),
            "status": turn.status,
            "error": turn.error,
            "verification_count": len(verifications),
            "worker_count": len(runtime.workers),
            "adapter_instances": sum(
                1 for worker in runtime.workers.values() if getattr(worker, "_adapter", None) is not None
            ),
        }
        print("PHASE2_BEFORE", json.dumps(before, ensure_ascii=False), flush=True)
        print("PHASE2_AFTER_START", json.dumps(after, ensure_ascii=False), flush=True)
        assert before["turns"] == after["turns"] == 1, (before, after)
        assert after["status"] == "interrupted", after
        assert after["verification_count"] == 1, after
        assert verifications[0]["turn_id"] == turn_id, verifications
        assert verifications[0]["session_id"] == session_id, verifications
        assert verifications[0]["reason"] == "crash_mid_turn", verifications
        assert after["adapter_instances"] == 0, after
        await asyncio.sleep(3)
        stable = {
            "turns": int(repo.db.scalar("SELECT COUNT(*) FROM turns") or 0),
            "status": repo.turns.get(turn_id).status,
            "verification_count": len(repo.turns.list_turn_verifications("pending")),
            "running_or_queued": int(repo.db.scalar(
                "SELECT COUNT(*) FROM turns WHERE status IN ('running','queued')"
            ) or 0),
        }
        print("PHASE2_STABLE", json.dumps(stable, ensure_ascii=False), flush=True)
        assert stable["turns"] == 1, stable
        assert stable["status"] == "interrupted", stable
        assert stable["verification_count"] == 1, stable
        assert stable["running_or_queued"] == 0, stable
        print("CRASH_RECOVERY_OK", turn_id, flush=True)
        print("CRASH_DB", str(root / "workbench.db"), flush=True)
    finally:
        await runtime.shutdown()


asyncio.run(main())
