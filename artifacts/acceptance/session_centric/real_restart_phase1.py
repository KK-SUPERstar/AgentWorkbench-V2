from __future__ import annotations

import asyncio
import tempfile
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

ROOT_FILE = Path(tempfile.gettempdir()) / "aw_restart_root.txt"


async def main() -> None:
    root = Path(tempfile.mkdtemp(prefix="aw_restart_"))
    ROOT_FILE.write_text(str(root), encoding="utf-8")
    workspace = root / "workspace"
    workspace.mkdir()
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
    model = service.ensure_codex_model()
    agent = service.create_agent(
        name="重启验收配置", model_config_id=model.id,
        adapter_type="codex", default_workspace=str(workspace),
    )
    a = service.create_session(name="A 监听", agent_id=agent.id)
    b = service.create_session(name="B 来源", agent_id=agent.id)
    collab_id = new_id("collab")
    task = Task(
        id=new_id("task"), title="重启验收", goal="重启验收",
        status="running", owner_session_id=b.id,
        budget={"max_deliveries": 10},
        progress={"collaboration_id": collab_id, "delivery_count": 0},
    )
    repo.tasks.create(task, [a.id, b.id])
    collab = Collaboration(
        id=collab_id, mode="active", initiator_session_id=b.id,
        partner_session_id=a.id, direction="two_way", status="running",
        max_deliveries=10, initial_task="重启验收", task_id=task.id,
    )
    repo.collaborations.create(collab)
    for sid, role in ((b.id, "initiator"), (a.id, "partner")):
        repo.collaborations.add_member(collab.id, sid, role)
    repo.collab_edges.add(collab.id, b.id, a.id)
    repo.collab_edges.add(collab.id, a.id, b.id)
    runtime.signals.open(collab)
    sub = service.create_subscription(
        subscriber_session_id=a.id,
        collaboration_id=collab.id,
        source_session_ids=[b.id],
        event_kinds=["turn_finished"],
        trigger_mode="wake",
        wake_authorized=True,
        batch_window_ms=200,
        cooldown_s=0,
    )
    service.set_subscription_enabled(sub.id, False)
    await runtime.start()
    try:
        runtime.ensure_worker(b.id).enqueue_user(
            "只回复三个字：重启前。不要调用任何工具。", collaboration_id=collab.id,
        )
        for _ in range(720):
            await asyncio.sleep(0.25)
            turns = repo.turns.list_by_session(b.id)
            if turns and turns[0].status in ("completed", "failed", "interrupted"):
                break
        turn = repo.turns.list_by_session(b.id)[0]
        print("PHASE1_B_TURN", turn.id, turn.status, turn.error, flush=True)
        assert turn.status == "completed", turn.error
        print("PHASE1_CURSOR", repo.subscriptions.get(sub.id).cursor_seq, flush=True)
        print("PHASE1_LATEST", repo.events.latest_seq(), flush=True)
    finally:
        await runtime.shutdown()
    print("PHASE1_DONE", root, flush=True)


asyncio.run(main())
