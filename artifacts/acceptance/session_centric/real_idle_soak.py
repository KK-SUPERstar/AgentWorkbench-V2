from __future__ import annotations

import asyncio
import json
import os
import shutil
import tempfile
import time
from pathlib import Path

from agent_workbench.application.service import AppService
from agent_workbench.domain.entities import Collaboration, Task
from agent_workbench.runtime.conversation import ConversationManager
from agent_workbench.runtime.events import EventBus
from agent_workbench.runtime.manager import RuntimeManager
from agent_workbench.runtime.memory import MemoryService
from agent_workbench.security.credentials import CredentialStore
from agent_workbench.storage.database import Database
from agent_workbench.storage.migrations import apply_migrations
from agent_workbench.storage.repositories import Repository
from agent_workbench.utils.ids import new_id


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
        memory=MemoryService(root / "memory.db", project_id="soak"),
    )
    service = AppService(
        repo=repo,
        credentials=CredentialStore(repo.secrets),
        conversations=ConversationManager(root / "conversations.db"),
        event_bus=bus,
        runtime=runtime,
    )
    return repo, bus, runtime, service


def create_collaboration(repo, runtime, *, initiator: str, partner: str) -> Collaboration:
    collab_id = new_id("collab")
    text = "空闲监听 soak，不产生任何真实回合。"
    task = Task(
        id=new_id("task"),
        title="idle soak",
        goal=text,
        status="running",
        owner_session_id=initiator,
        budget={"max_deliveries": 20},
        progress={"collaboration_id": collab_id, "delivery_count": 0},
    )
    repo.tasks.create(task, [initiator, partner])
    collab = Collaboration(
        id=collab_id,
        mode="active",
        initiator_session_id=initiator,
        partner_session_id=partner,
        direction="two_way",
        status="running",
        max_deliveries=20,
        initial_task=text,
        task_id=task.id,
    )
    repo.collaborations.create(collab)
    for session_id, role in ((initiator, "initiator"), (partner, "partner")):
        repo.collaborations.add_member(collab.id, session_id, role)
    repo.collab_edges.add(collab.id, initiator, partner)
    repo.collab_edges.add(collab.id, partner, initiator)
    runtime.signals.open(collab)
    return collab


async def main() -> None:
    duration = int(os.environ.get("AW_IDLE_SOAK_SECONDS", "600"))
    root = Path(tempfile.mkdtemp(prefix="aw_soak_"))
    workspace = root / "workspace"
    workspace.mkdir()
    (workspace / "README.md").write_text("idle soak\n", encoding="utf-8")
    repo, _bus, runtime, service = build(root)
    model = service.ensure_codex_model()
    agent = service.create_agent(
        name="Soak 配置",
        model_config_id=model.id,
        adapter_type="codex",
        default_workspace=str(workspace),
    )
    a = service.create_session(name="Soak 监听者", agent_id=agent.id)
    b = service.create_session(name="Soak 来源", agent_id=agent.id)
    collab = create_collaboration(repo, runtime, initiator=b.id, partner=a.id)
    sub = service.create_subscription(
        subscriber_session_id=a.id,
        collaboration_id=collab.id,
        source_session_ids=[b.id],
        event_kinds=["turn_finished"],
        trigger_mode="observe",
        wake_authorized=False,
    )
    baseline = {
        "turns": int(repo.db.scalar("SELECT COUNT(*) FROM turns") or 0),
        "messages": int(repo.db.scalar("SELECT COUNT(*) FROM messages") or 0),
        "usage_rows": int(repo.db.scalar("SELECT COUNT(*) FROM turns WHERE usage_json IS NOT NULL") or 0),
        "tool_calls": int(repo.db.scalar("SELECT COUNT(*) FROM tool_calls") or 0),
        "inbox": repo.inbox.pending_count(a.id),
    }
    started = time.time()
    print("SOAK_START", json.dumps({
        "duration_s": duration,
        "root": str(root),
        "a": a.id,
        "b": b.id,
        "collab": collab.id,
        "sub": sub.id,
        "baseline": baseline,
    }, ensure_ascii=False), flush=True)
    await runtime.start()
    try:
        last_report = started
        while time.time() - started < duration:
            await asyncio.sleep(min(30, max(1, duration - (time.time() - started))))
            now = time.time()
            if now - last_report >= 60:
                print("SOAK_HEARTBEAT", json.dumps({
                    "elapsed_s": round(now - started, 1),
                    "turns": int(repo.db.scalar("SELECT COUNT(*) FROM turns") or 0),
                    "adapter_instances": sum(
                        1 for worker in runtime.workers.values() if getattr(worker, "_adapter", None) is not None
                    ),
                    "worker_count": len(runtime.workers),
                }, ensure_ascii=False), flush=True)
                last_report = now
        final = {
            "elapsed_s": round(time.time() - started, 1),
            "turns": int(repo.db.scalar("SELECT COUNT(*) FROM turns") or 0),
            "messages": int(repo.db.scalar("SELECT COUNT(*) FROM messages") or 0),
            "usage_rows": int(repo.db.scalar("SELECT COUNT(*) FROM turns WHERE usage_json IS NOT NULL") or 0),
            "tool_calls": int(repo.db.scalar("SELECT COUNT(*) FROM tool_calls") or 0),
            "inbox": repo.inbox.pending_count(a.id),
            "worker_count": len(runtime.workers),
            "adapter_instances": sum(
                1 for worker in runtime.workers.values() if getattr(worker, "_adapter", None) is not None
            ),
            "model_events": int(repo.db.scalar(
                "SELECT COUNT(*) FROM session_events WHERE kind IN ('assistant_delta','tool_call','turn_finished')"
            ) or 0),
        }
        print("SOAK_FINAL", json.dumps(final, ensure_ascii=False), flush=True)
        assert final["turns"] == baseline["turns"] == 0, final
        assert final["messages"] == baseline["messages"] == 0, final
        assert final["usage_rows"] == baseline["usage_rows"] == 0, final
        assert final["tool_calls"] == baseline["tool_calls"] == 0, final
        assert final["inbox"] == baseline["inbox"] == 0, final
        assert final["adapter_instances"] == 0, final
        assert final["model_events"] == 0, final
        assert final["elapsed_s"] >= duration, final
        print("IDLE_SOAK_OK", final["elapsed_s"], flush=True)
    finally:
        await runtime.shutdown()
        shutil.rmtree(root, ignore_errors=True)


asyncio.run(main())
