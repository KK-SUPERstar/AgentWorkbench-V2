from __future__ import annotations

import asyncio

import pytest

from agent_workbench.domain.entities import Collaboration, ModelConfig, Session, SessionSubscription
from agent_workbench.runtime.conversation import ConversationManager
from agent_workbench.runtime.events import EventBus
from agent_workbench.runtime.manager import RuntimeManager
from agent_workbench.runtime.memory import MemoryService
from agent_workbench.security.credentials import CredentialStore
from agent_workbench.storage.database import Database
from agent_workbench.storage.migrations import apply_migrations
from agent_workbench.storage.repositories import Repository


def _model() -> ModelConfig:
    return ModelConfig(
        id="m1", display_name="Test", provider="deepseek",
        base_url="https://api.deepseek.com", model_id="deepseek-v4-pro",
    )


def _repo(tmp_path) -> Repository:
    db = Database(tmp_path / "multi.db")
    apply_migrations(db)
    return Repository(db)


def _sessions(repo: Repository):
    model = repo.models.create(_model())
    rows = []
    for session_id, name in (("s_a", "A"), ("s_b", "B"), ("s_c", "C")):
        rows.append(repo.sessions.create(Session(
            id=session_id, name=name, model_config_id=model.id, model_snapshot=model.snapshot(),
        )))
    return rows


def _manager(tmp_path, repo: Repository) -> RuntimeManager:
    bus = EventBus()
    bus.set_journal(repo.events)
    return RuntimeManager(
        repo=repo,
        credentials=CredentialStore(repo.secrets),
        event_bus=bus,
        conversations=ConversationManager(tmp_path / "conversations.db"),
        memory=MemoryService(tmp_path / "memory.db", project_id="test"),
    )


def test_repository_supports_multiple_active_collaborations(tmp_path):
    repo = _repo(tmp_path)
    a, b, c = _sessions(repo)
    for collab_id, partner in (("c1", b), ("c2", c)):
        repo.collaborations.create(Collaboration(
            id=collab_id, mode="active", initiator_session_id=a.id,
            partner_session_id=partner.id, direction="two_way", status="running",
        ))
        repo.collaborations.add_member(collab_id, a.id)
        repo.collaborations.add_member(collab_id, partner.id)
    assert {item.id for item in repo.collaborations.active_for_session_all(a.id)} == {"c1", "c2"}


@pytest.mark.asyncio
async def test_manager_accepts_same_session_in_two_collaborations(tmp_path):
    repo = _repo(tmp_path)
    a, b, c = _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        first = await manager.start_collaboration(
            initiator_session_id=a.id, partner_session_id=b.id,
            mode="active", direction="two_way", initial_task="任务一",
        )
        second = await manager.start_collaboration(
            initiator_session_id=a.id, partner_session_id=c.id,
            mode="active", direction="two_way", initial_task="任务二",
        )
        assert first.id != second.id
        assert first.task_id != second.task_id
        assert {item.id for item in manager.active_collaborations(a.id)} == {first.id, second.id}
        assert len(repo.collaborations.members(first.id)) == 2
        assert len(repo.collaborations.members(second.id)) == 2
    finally:
        await manager.shutdown()


@pytest.mark.asyncio
async def test_multi_collaboration_delivery_keeps_task_trace_and_chain(tmp_path):
    repo = _repo(tmp_path)
    a, b, c = _sessions(repo)
    manager = _manager(tmp_path, repo)
    try:
        first = await manager.start_collaboration(
            initiator_session_id=a.id, partner_session_id=b.id,
            mode="active", direction="two_way", initial_task="任务一",
        )
        second = await manager.start_collaboration(
            initiator_session_id=a.id, partner_session_id=c.id,
            mode="active", direction="two_way", initial_task="任务二",
        )
        turn_one = repo.turns.create(
            turn_id="turn_one", session_id=a.id, trigger="user",
            collaboration_id=first.id, task_id=first.task_id,
            chain_depth=0, trace_id="trace_one", correlation_id="trace_one",
            root_turn_id="turn_one", status="running",
        )
        turn_two = repo.turns.create(
            turn_id="turn_two", session_id=a.id, trigger="user",
            collaboration_id=second.id, task_id=second.task_id,
            chain_depth=0, trace_id="trace_two", correlation_id="trace_two",
            root_turn_id="turn_two", status="running",
        )
        one = await manager.send_from_collaboration(
            first.id, a.id, b.id, "给 B", turn_one.id,
        )
        two = await manager.send_from_collaboration(
            second.id, a.id, c.id, "给 C", turn_two.id,
        )
        assert one["status"] == "queued" and two["status"] == "queued"
        d1 = repo.deliveries.get(one["delivery_id"])
        d2 = repo.deliveries.get(two["delivery_id"])
        assert d1 is not None and d2 is not None
        assert d1.task_id == first.task_id and d2.task_id == second.task_id
        assert d1.chain_depth == 1 and d2.chain_depth == 1
        assert d1.trace_id == "trace_one" and d2.trace_id == "trace_two"

        turn_reply = repo.turns.create(
            turn_id="turn_reply", session_id=b.id, trigger="delivery",
            collaboration_id=first.id, task_id=first.task_id,
            chain_depth=1, trace_id="trace_one", correlation_id="trace_one",
            root_turn_id="turn_one", status="running",
        )
        reply = await manager.send_from_collaboration(
            first.id, b.id, a.id, "回 A", turn_reply.id,
        )
        d3 = repo.deliveries.get(reply["delivery_id"])
        assert d3 is not None
        assert d3.chain_depth == 2
        assert d3.collaboration_id == first.id
        assert d3.task_id == first.task_id
        assert d3.trace_id == "trace_one"
        assert d3.source_turn_id == "turn_reply"
    finally:
        await manager.shutdown()


def test_signal_hub_isolates_two_collaborations_of_one_session(tmp_path):
    repo = _repo(tmp_path)
    a, b, c = _sessions(repo)
    for collab_id, partner in (("c1", b), ("c2", c)):
        repo.collaborations.create(Collaboration(
            id=collab_id, mode="active", initiator_session_id=a.id,
            partner_session_id=partner.id, direction="two_way", status="running",
        ))
        for session in (a, partner):
            repo.collaborations.add_member(collab_id, session.id)
        repo.collab_edges.add(collab_id, a.id, partner.id)
        repo.collab_edges.add(collab_id, partner.id, a.id)

    bus = EventBus()
    from agent_workbench.runtime.signal_hub import CollaborationSignalHub

    hub = CollaborationSignalHub(repo, bus)
    hub.open(repo.collaborations.get("c1"))
    hub.open(repo.collaborations.get("c2"))
    try:
        bus.emit("session_status", a.id, status="running", collaboration_id="c1")
        assert hub.snapshot(b.id)[0]["status"] == "running"
        # c sees A in its own c2 projection; c1 activity must not leak into it.
        assert hub.snapshot(c.id)[0]["status"] == "idle"
        bus.emit("session_status", a.id, status="tool", collaboration_id="c2")
        assert hub.snapshot(c.id)[0]["status"] == "tool"
        # A's own signal is updated in both collaboration states, while the
        # viewer-facing peer lists stay scoped to their own collaboration.
        assert hub.signals_for_session(a.id, collaboration_id="c1")[0]["status"] == "running"
        assert hub.signals_for_session(a.id, collaboration_id="c2")[0]["status"] == "tool"
    finally:
        hub.stop()


@pytest.mark.asyncio
async def test_runtime_start_catches_up_durable_events_after_process_gap(tmp_path):
    repo = _repo(tmp_path)
    a, b, _c = _sessions(repo)
    collab = repo.collaborations.create(Collaboration(
        id="c_restart", mode="active", initiator_session_id=b.id,
        partner_session_id=a.id, direction="two_way", status="running",
    ))
    for session in (a, b):
        repo.collaborations.add_member(collab.id, session.id)
    repo.collab_edges.add(collab.id, b.id, a.id)
    repo.subscriptions.create(SessionSubscription(
        id="sub_restart",
        subscriber_session_id=a.id,
        collaboration_id=collab.id,
        source_session_ids=[b.id],
        event_kinds=["turn_finished"],
        trigger_mode="observe",
        cursor_seq=0,
    ))
    manager = _manager(tmp_path, repo)
    # Emit while no SubscriptionRuntime listener is attached: this is the
    # process-gap event that a restarted RuntimeManager must catch up.
    manager.event_bus.emit(
        "turn_finished", b.id, status="completed", collaboration_id=collab.id,
    )
    assert repo.inbox.list_for_session(a.id) == []
    await manager.start()
    try:
        rows = repo.inbox.list_for_session(a.id)
        assert len(rows) == 1
        assert rows[0].status == "observed"
        assert repo.subscriptions.get("sub_restart").cursor_seq >= 1
    finally:
        await manager.shutdown()
