from __future__ import annotations

import asyncio
import json
import shutil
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
        memory=MemoryService(root / "memory.db", project_id="e2e"),
    )
    service = AppService(
        repo=repo,
        credentials=CredentialStore(repo.secrets),
        conversations=ConversationManager(root / "conversations.db"),
        event_bus=bus,
        runtime=runtime,
    )
    return repo, bus, runtime, service


async def wait_for(predicate, timeout: float, label: str):
    for _ in range(int(timeout * 4)):
        value = predicate()
        if value:
            return value
        await asyncio.sleep(0.25)
    raise TimeoutError(label)


def create_collaboration(repo, runtime, *, initiator: str, partner: str, task_text: str):
    collab_id = new_id("collab")
    task = Task(
        id=new_id("task"),
        title=task_text[:120],
        goal=task_text,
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
        initial_task=task_text,
        task_id=task.id,
    )
    repo.collaborations.create(collab)
    for session_id, role in ((initiator, "initiator"), (partner, "partner")):
        repo.collaborations.add_member(collab.id, session_id, role)
    repo.collab_edges.add(collab.id, initiator, partner)
    repo.collab_edges.add(collab.id, partner, initiator)
    runtime.signals.open(collab)
    return collab, task


async def main() -> None:
    root = Path(tempfile.mkdtemp(prefix="aw_e2e_"))
    workspace = root / "workspace"
    workspace.mkdir()
    (workspace / "README.md").write_text("E2E workspace\n", encoding="utf-8")
    repo, bus, runtime, service = build(root)
    codex_model = service.ensure_codex_model()
    agent = service.create_agent(
        name="共享配置",
        model_config_id=codex_model.id,
        adapter_type="codex",
        default_workspace=str(workspace),
        system_prompt="你是验收会话。只完成用户给出的最小动作。",
    )
    other_agent = service.create_agent(
        name="另一配置",
        model_config_id=codex_model.id,
        adapter_type="codex",
        default_workspace=str(workspace),
    )
    a = service.create_session(name="A 监听者", agent_id=agent.id)
    b = service.create_session(name="B 开发", agent_id=agent.id)
    c = service.create_session(name="C 测试", agent_id=other_agent.id)
    assert a.agent_id == b.agent_id == agent.id
    assert c.agent_id == other_agent.id
    assert a.id != b.id and a.id != c.id and b.id != c.id
    assert a.agent_snapshot.get("system_prompt") == agent.system_prompt
    # Mutating the reusable profile must not rewrite the frozen session snapshot.
    agent.system_prompt = "配置已改"
    service.update_agent(agent)
    frozen = repo.sessions.get(a.id)
    assert frozen is not None
    assert frozen.system_prompt == "你是验收会话。只完成用户给出的最小动作。"
    print("AGENT_PROFILE_FREEZE_OK", a.id, b.id, c.id, flush=True)

    await runtime.start()
    try:
        first, _task1 = create_collaboration(
            repo, runtime,
            initiator=b.id, partner=a.id,
            task_text="只回复三个字：B一完成。不要调用任何工具。",
        )
        second, _task2 = create_collaboration(
            repo, runtime,
            initiator=c.id, partner=a.id,
            task_text="只回复三个字：C一完成。不要调用任何工具。",
        )
        sub_b = service.create_subscription(
            subscriber_session_id=a.id,
            collaboration_id=first.id,
            source_session_ids=[b.id],
            event_kinds=["turn_finished"],
            trigger_mode="wake",
            wake_authorized=True,
            batch_window_ms=200,
            cooldown_s=0,
            max_wakes_per_minute=20,
        )
        sub_c = service.create_subscription(
            subscriber_session_id=a.id,
            collaboration_id=second.id,
            source_session_ids=[c.id],
            event_kinds=["turn_finished"],
            trigger_mode="wake",
            wake_authorized=True,
            batch_window_ms=200,
            cooldown_s=0,
            max_wakes_per_minute=20,
        )
        print("SUBSCRIPTIONS", sub_b.id, sub_c.id, flush=True)

        def a_sub_turns():
            return [
                turn for turn in repo.turns.list_by_session(a.id)
                if turn.trigger == "subscription"
            ]

        def completed_turns(session_id, minimum=1):
            turns = repo.turns.list_by_session(session_id)
            if len(turns) < minimum:
                return None
            if any(t.status in ("queued", "running") for t in turns[:minimum]):
                return None
            return turns

        # Idle listening must not call the model; the subscription only records
        # and waits for an actual source event.
        await asyncio.sleep(8)
        assert a_sub_turns() == [], a_sub_turns()
        print("IDLE_LISTEN_NO_MODEL_CALL_OK", flush=True)

        # Sequential real turns keep Codex startup contention bounded while
        # still exercising two independent collaborations and two wake turns.
        runtime.ensure_worker(b.id).enqueue_user(
            "只回复三个字：B一完成。不要调用任何工具。", collaboration_id=first.id,
        )
        b_done = await wait_for(lambda: completed_turns(b.id), 180, "B first turn")
        print("B_FIRST", [(t.id, t.status, t.error) for t in b_done], flush=True)
        assert b_done[0].status == "completed", b_done[0].error

        one = await wait_for(
            lambda: a_sub_turns() if a_sub_turns() and a_sub_turns()[0].status == "completed" else None,
            180, "A first subscription turn",
        )
        print("A_FIRST_WAKE", [(t.id, t.status, t.subscription_id, t.collaboration_id) for t in one], flush=True)

        runtime.ensure_worker(c.id).enqueue_user(
            "只回复三个字：C一完成。不要调用任何工具。", collaboration_id=second.id,
        )
        c_done = await wait_for(lambda: completed_turns(c.id), 180, "C first turn")
        print("C_FIRST", [(t.id, t.status, t.error) for t in c_done], flush=True)
        assert c_done[0].status == "completed", c_done[0].error

        turns = await wait_for(
            lambda: a_sub_turns() if len(a_sub_turns()) >= 2 and all(
                t.status == "completed" for t in a_sub_turns()
            ) else None,
            180, "A second subscription turn",
        )
        print("A_WAKE_TURNS", [(t.id, t.status, t.subscription_id, t.collaboration_id) for t in turns], flush=True)
        assert all(t.status == "completed" for t in turns)
        assert {t.collaboration_id for t in turns} == {first.id, second.id}
        connection = repo.sessions.get(a.id).connection_state
        print("A_CONNECTION", connection, flush=True)
        assert connection != "disconnected"
        print("MULTI_COLLAB_WAKE_OK", len(turns), flush=True)

        # Continue the same collaboration: B produces another real turn and
        # A's persisted subscription receives it without polling.
        runtime.ensure_worker(b.id).enqueue_user(
            "只回复三个字：B二完成。不要调用任何工具。", collaboration_id=first.id,
        )
        b_second = await wait_for(lambda: completed_turns(b.id, 2), 180, "B second turn")
        print("B_SECOND", [(t.id, t.status) for t in b_second], flush=True)
        turns2 = await wait_for(
            lambda: a_sub_turns() if len(a_sub_turns()) >= 3 and all(
                t.status == "completed" for t in a_sub_turns()
            ) else None,
            180, "A third wake",
        )
        print("A_SECOND_WAKE", [(t.id, t.status, t.collaboration_id) for t in turns2], flush=True)
        assert len(turns2) >= 3

        # Restart catch-up: emit a durable turn_finished while no runtime
        # listener is attached, then start a fresh RuntimeManager on the same DB.
        await runtime.shutdown()
        bus.emit(
            "turn_finished",
            b.id,
            status="completed",
            collaboration_id=first.id,
            turn_id="turn_after_crash",
            trace_id="trace_after_crash",
            correlation_id="trace_after_crash",
            root_turn_id="turn_after_crash",
        )
        print("EVENT_WHILE_STOPPED", repo.events.latest_seq(), flush=True)
        repo2, bus2, runtime2, service2 = build(root)
        await runtime2.start()
        try:
            def restart_done():
                turns = [
                    t for t in repo2.turns.list_by_session(a.id)
                    if t.trigger == "subscription"
                ]
                if len(turns) < 4:
                    return None
                if any(t.status in ("queued", "running") for t in turns):
                    return None
                if not all(t.status == "completed" for t in turns):
                    return None
                return turns
            turns3 = await wait_for(restart_done, 240, "restart catch-up wake")
            print("RESTART_CATCHUP_TURNS", [(t.id, t.status, t.causation_id) for t in turns3], flush=True)
            assert any(t.causation_id for t in turns3)
            print("RESTART_CATCHUP_OK", flush=True)
        finally:
            await runtime2.shutdown()
    finally:
        await runtime.shutdown()
        shutil.rmtree(root, ignore_errors=True)


asyncio.run(main())
