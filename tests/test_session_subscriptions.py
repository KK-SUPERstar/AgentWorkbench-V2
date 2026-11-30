from __future__ import annotations

import asyncio
import json

import pytest

from agent_workbench.domain.entities import (
    Collaboration,
    ModelConfig,
    Session,
    SessionSubscription,
    utc_now,
)
from agent_workbench.runtime.events import EventBus, RuntimeEvent
from agent_workbench.runtime.subscriptions import SubscriptionRuntime
from agent_workbench.storage.database import Database
from agent_workbench.storage.migrations import apply_migrations, current_version
from agent_workbench.storage.repositories import Repository


@pytest.fixture()
def repo(tmp_path):
    db = Database(tmp_path / "subscriptions.db")
    apply_migrations(db)
    return Repository(db)


def _model() -> ModelConfig:
    return ModelConfig(
        id="m1", display_name="Test", provider="deepseek",
        base_url="https://api.deepseek.com", model_id="deepseek-v4-pro",
    )


def _setup(repo: Repository):
    model = repo.models.create(_model())
    a = repo.sessions.create(Session(
        id="s_a", name="A", model_config_id=model.id, model_snapshot=model.snapshot(),
    ))
    b = repo.sessions.create(Session(
        id="s_b", name="B", model_config_id=model.id, model_snapshot=model.snapshot(),
    ))
    c = repo.sessions.create(Session(
        id="s_c", name="C", model_config_id=model.id, model_snapshot=model.snapshot(),
    ))
    collab = repo.collaborations.create(Collaboration(
        id="collab1", mode="active", initiator_session_id=a.id,
        partner_session_id=b.id, direction="two_way", status="running",
    ))
    for session in (a, b, c):
        repo.collaborations.add_member(collab.id, session.id)
    repo.collab_edges.add(collab.id, a.id, b.id)
    repo.collab_edges.add(collab.id, b.id, c.id)
    return collab, (a, b, c)


def _sub(
    *,
    sub_id: str = "sub1",
    subscriber: str = "s_b",
    collab: str = "collab1",
    sources: list[str] | None = None,
    mode: str = "observe",
    **kwargs,
) -> SessionSubscription:
    return SessionSubscription(
        id=sub_id,
        subscriber_session_id=subscriber,
        collaboration_id=collab,
        source_session_ids=sources or ["s_a"],
        trigger_mode=mode,
        **kwargs,
    )


def _runtime(repo: Repository, bus: EventBus, wake=None) -> SubscriptionRuntime:
    runtime = SubscriptionRuntime(repo, bus, wake=wake)
    runtime.start()
    return runtime


def _grant(repo: Repository, subscription_id: str = "sub1") -> None:
    repo.subscriptions.grant_wake(subscription_id, granted_by="test")


def test_event_journal_is_persisted_before_dispatch(repo):
    bus = EventBus()
    bus.set_journal(repo.events)
    seen: list[int | None] = []
    bus.subscribe(lambda event: seen.append(event.seq))

    bus.emit("session_status", "s_a", status="running")
    bus.emit("assistant_delta", "s_a", text="ignored by journal")

    rows = repo.db.query("SELECT event_id, kind, status FROM session_events ORDER BY seq")
    assert [row["kind"] for row in rows] == ["session_status"]
    assert rows[0]["status"] == "running"
    assert seen[0] is not None and seen[0] == 1
    assert seen[1] is None


def test_critical_event_not_dispatched_when_journal_write_fails():
    class BrokenJournal:
        @staticmethod
        def accepts(kind: str) -> bool:
            return kind == "session_status"

        @staticmethod
        def append(**kwargs):
            raise RuntimeError("disk unavailable")

    bus = EventBus()
    bus.set_journal(BrokenJournal())
    seen: list[str] = []
    bus.subscribe(lambda event: seen.append(event.kind))
    bus.emit("session_status", "s_a", status="running")
    assert seen == []
    bus.emit("assistant_delta", "s_a", text="non-critical still flows")
    assert seen == ["assistant_delta"]


def test_observe_records_inbox_and_advances_cursor(repo):
    collab, (a, _b, _c) = _setup(repo)
    repo.subscriptions.create(_sub(mode="observe"))
    bus = EventBus()
    bus.set_journal(repo.events)
    runtime = _runtime(repo, bus)
    try:
        bus.emit("session_status", a.id, status="running", collaboration_id=collab.id)
        rows = repo.inbox.list_for_session("s_b")
        assert len(rows) == 1
        assert rows[0].status == "observed"
        assert rows[0].kind == "session_status"
        assert repo.subscriptions.get("sub1").cursor_seq == rows[0].event_seq
    finally:
        runtime.stop()


def test_source_filter_and_directed_edge_reject_event(repo):
    collab, (a, _b, c) = _setup(repo)
    repo.subscriptions.create(_sub(mode="observe", sources=[c.id]))
    bus = EventBus()
    bus.set_journal(repo.events)
    runtime = _runtime(repo, bus)
    try:
        # a -> b is the only edge; c is not a source of b.
        bus.emit("session_status", a.id, status="running", collaboration_id=collab.id)
        assert repo.inbox.list_for_session("s_b") == []
        # Filter matches c but there is no c -> b edge.
        bus.emit("session_status", c.id, status="running", collaboration_id=collab.id)
        assert repo.inbox.list_for_session("s_b") == []
    finally:
        runtime.stop()


@pytest.mark.asyncio
async def test_wake_batches_and_calls_callback_once(repo):
    collab, (a, _b, _c) = _setup(repo)
    wakes: list[list[str]] = []
    repo.subscriptions.create(_sub(
        mode="wake", batch_window_ms=0, max_events_per_wake=10,
        max_wakes_per_minute=100, cooldown_s=0,
    ))
    _grant(repo)
    bus = EventBus()
    bus.set_journal(repo.events)
    runtime = _runtime(repo, bus, wake=lambda _session, ids: wakes.append(ids))
    try:
        bus.emit("session_status", a.id, status="running", collaboration_id=collab.id)
        bus.emit("session_status", a.id, status="tool", collaboration_id=collab.id)
        for _ in range(20):
            await asyncio.sleep(0.01)
            if wakes:
                break
        assert len(wakes) == 1
        assert len(wakes[0]) == 2
        assert all(item.startswith("inbox_") for item in wakes[0])
    finally:
        runtime.stop()


@pytest.mark.asyncio
async def test_cooldown_does_not_split_burst_into_multiple_wakes(repo):
    collab, (a, _b, _c) = _setup(repo)
    wakes: list[list[str]] = []
    repo.subscriptions.create(_sub(
        mode="wake", batch_window_ms=0, max_events_per_wake=10,
        max_wakes_per_minute=100, cooldown_s=10,
    ))
    _grant(repo)
    bus = EventBus()
    bus.set_journal(repo.events)
    runtime = _runtime(repo, bus, wake=lambda _session, ids: wakes.append(ids))
    try:
        for status in ("running", "tool", "idle"):
            bus.emit("session_status", a.id, status=status, collaboration_id=collab.id)
        for _ in range(30):
            await asyncio.sleep(0.01)
            if wakes:
                break
        await asyncio.sleep(0.05)
        assert len(wakes) == 1
        assert len(wakes[0]) == 3
    finally:
        runtime.stop()


def test_duplicate_event_does_not_create_duplicate_inbox(repo):
    collab, (a, _b, _c) = _setup(repo)
    repo.subscriptions.create(_sub(mode="observe"))
    bus = EventBus()
    bus.set_journal(repo.events)
    runtime = _runtime(repo, bus)
    try:
        bus.emit("session_status", a.id, status="running", collaboration_id=collab.id)
        # Re-dispatch the same durable event; edge is re-checked but the unique
        # (subscription_id, event_seq) constraint must keep one inbox row.
        event = repo.events.list_after(0)[0]
        runtime._on_event(RuntimeEvent(
            kind=event.kind, session_id=event.session_id, data=event.payload,
            event_id=event.event_id, seq=event.seq, timestamp=event.created_at,
        ))
        assert len(repo.inbox.list_for_session("s_b")) == 1
    finally:
        runtime.stop()


def test_paused_subscription_does_not_record(repo):
    collab, (a, _b, _c) = _setup(repo)
    repo.subscriptions.create(_sub(mode="observe", enabled=False))
    bus = EventBus()
    bus.set_journal(repo.events)
    runtime = _runtime(repo, bus)
    try:
        bus.emit("session_status", a.id, status="running", collaboration_id=collab.id)
        assert repo.inbox.list_for_session("s_b") == []
    finally:
        runtime.stop()


def test_chain_depth_blocks_wake_and_marks_inbox(repo):
    collab, (a, _b, _c) = _setup(repo)
    repo.subscriptions.create(_sub(mode="wake", max_chain_depth=2, batch_window_ms=0))
    _grant(repo)
    bus = EventBus()
    bus.set_journal(repo.events)
    runtime = _runtime(repo, bus, wake=lambda *_: None)
    try:
        bus.emit(
            "session_status", a.id, status="running", collaboration_id=collab.id,
            chain_depth=3,
        )
        rows = repo.inbox.list_for_session("s_b")
        assert len(rows) == 1
        assert rows[0].status == "blocked"
        assert "链" in (rows[0].error or "")
    finally:
        runtime.stop()


def test_startup_recovery_marks_claimed_uncertain(repo):
    collab, (a, _b, _c) = _setup(repo)
    repo.subscriptions.create(_sub(mode="wake"))
    _grant(repo)
    bus = EventBus()
    bus.set_journal(repo.events)
    runtime = _runtime(repo, bus)
    try:
        bus.emit("session_status", a.id, status="running", collaboration_id=collab.id)
        item = repo.inbox.list_for_session("s_b")[0]
        repo.inbox.claim("s_b", [item.id])
        assert repo.inbox.recover_startup() == 1
        recovered = repo.inbox.get(item.id)
        assert recovered is not None
        assert recovered.status == "uncertain"
        assert "人工核验" in (recovered.error or "")
    finally:
        runtime.stop()


def test_trace_and_chain_depth_survive_journal_and_delivery(repo):
    collab, (a, b, _c) = _setup(repo)
    turn = repo.turns.create(
        turn_id="turn1", session_id=a.id, trigger="user",
        collaboration_id=collab.id, chain_depth=2,
        trace_id="trace1", correlation_id="corr1", causation_id="evt0",
        root_turn_id="turn0", status="running",
    )
    assert turn.chain_depth == 2
    assert turn.causation_id == "evt0"
    assert turn.root_turn_id == "turn0"
    delivery, reason = repo.deliveries.enqueue_checked(
        delivery_id="d1", collaboration_id=collab.id, sender_session_id=a.id,
        recipient_session_id=b.id, source_turn_id=turn.id, causation_id=turn.id,
        body="next", chain_depth=3, trace_id="trace1", correlation_id="corr1",
    )
    assert reason == "ok"
    assert delivery is not None and delivery.chain_depth == 3
    assert delivery.trace_id == "trace1"

    bus = EventBus()
    bus.set_journal(repo.events)
    bus.emit(
        "delivery", b.id, status="queued", collaboration_id=collab.id,
        source_session_id=a.id, chain_depth=3, trace_id="trace1",
        correlation_id="corr1", causation_id=turn.id, root_turn_id="root1",
    )
    event = repo.events.list_after(0)[-1]
    assert event.source_session_id == a.id
    assert event.trace_id == "trace1"
    assert event.correlation_id == "corr1"
    assert event.causation_id == turn.id
    assert event.root_turn_id == "root1"
    assert event.chain_depth == 3


def test_backfill_replays_events_after_explicit_cursor(repo):
    collab, (a, _b, _c) = _setup(repo)
    bus = EventBus()
    bus.set_journal(repo.events)
    bus.emit("session_status", a.id, status="running", collaboration_id=collab.id)
    after_first = repo.events.latest_seq()
    bus.emit("session_status", a.id, status="tool", collaboration_id=collab.id)

    sub = _sub(mode="observe")
    sub.cursor_seq = after_first
    repo.subscriptions.create(sub)
    runtime = _runtime(repo, bus)
    try:
        assert runtime.backfill(sub.id) == 1
        rows = repo.inbox.list_for_session("s_b")
        assert len(rows) == 1
        assert rows[0].event_seq == after_first + 1
    finally:
        runtime.stop()


def test_claim_pending_deduplicates_batch_across_subscriptions(repo):
    collab, (a, _b, _c) = _setup(repo)
    repo.subscriptions.create(_sub(sub_id="sub1", mode="wake"))
    repo.subscriptions.create(_sub(sub_id="sub2", mode="wake"))
    _grant(repo, "sub1")
    _grant(repo, "sub2")
    bus = EventBus()
    bus.set_journal(repo.events)
    runtime = _runtime(repo, bus)
    try:
        bus.emit("session_status", a.id, status="running", collaboration_id=collab.id)
        rows = repo.inbox.list_for_session("s_b")
        assert len(rows) == 2
        claimed = repo.inbox.claim_pending("s_b", collaboration_id=collab.id)
        assert len(claimed) == 2
        assert repo.inbox.claim_pending("s_b", collaboration_id=collab.id) == []
    finally:
        runtime.stop()


def test_migration_8_grants_and_three_axis_columns(repo):
    assert current_version(repo.db) >= 8
    collab, (a, b, _c) = _setup(repo)
    sub = _sub(mode="wake")
    repo.subscriptions.create(sub)
    assert repo.subscriptions.has_wake_grant(sub.id) is False
    repo.subscriptions.grant_wake(sub.id, granted_by="user", reason="explicit")
    assert repo.subscriptions.has_wake_grant(sub.id) is True
    repo.subscriptions.revoke_wake(sub.id)
    assert repo.subscriptions.has_wake_grant(sub.id) is False

    repo.sessions.set_connection_state(b.id, "connected", "probe ok")
    refreshed = repo.sessions.get(b.id)
    assert refreshed is not None
    assert refreshed.connection_state == "connected"
    assert refreshed.connection_detail == "probe ok"
    assert refreshed.last_connected_at


@pytest.mark.asyncio
async def test_cross_subscription_wake_ledger_wakes_once(repo):
    collab, (a, _b, _c) = _setup(repo)
    wakes: list[list[str]] = []
    repo.subscriptions.create(_sub(
        sub_id="sub1", mode="wake", batch_window_ms=0,
        max_wakes_per_minute=100, cooldown_s=0,
    ))
    repo.subscriptions.create(_sub(
        sub_id="sub2", mode="wake", batch_window_ms=0,
        max_wakes_per_minute=100, cooldown_s=0,
    ))
    _grant(repo, "sub1")
    _grant(repo, "sub2")
    bus = EventBus()
    bus.set_journal(repo.events)
    runtime = _runtime(repo, bus, wake=lambda _session, ids: wakes.append(ids))
    try:
        bus.emit("session_status", a.id, status="running", collaboration_id=collab.id)
        for _ in range(30):
            await asyncio.sleep(0.01)
            if wakes:
                break
        await asyncio.sleep(0.05)
        assert len(wakes) == 1
        assert repo.db.scalar("SELECT COUNT(*) FROM session_wake_ledger") == 1
    finally:
        runtime.stop()


def test_wake_without_grant_degrades_to_blocked_observe(repo):
    collab, (a, _b, _c) = _setup(repo)
    repo.subscriptions.create(_sub(mode="wake"))
    bus = EventBus()
    bus.set_journal(repo.events)
    runtime = _runtime(repo, bus)
    try:
        bus.emit("session_status", a.id, status="running", collaboration_id=collab.id)
        sub = repo.subscriptions.get("sub1")
        assert sub is not None
        assert sub.status == "blocked"
        assert sub.status_reason == "no_grant"
        assert sub.enabled is False
        assert repo.inbox.list_for_session("s_b") == []
    finally:
        runtime.stop()


def test_claim_pending_does_not_mix_collaborations(repo):
    collab, (a, b, _c) = _setup(repo)
    second = repo.collaborations.create(Collaboration(
        id="collab2", mode="active", initiator_session_id=a.id,
        partner_session_id=b.id, direction="two_way", status="running",
    ))
    repo.collaborations.add_member(second.id, a.id)
    repo.collaborations.add_member(second.id, b.id)
    repo.collab_edges.add(second.id, a.id, b.id)
    repo.subscriptions.create(_sub(sub_id="sub1", collab="collab1", mode="wake"))
    repo.subscriptions.create(_sub(sub_id="sub2", collab="collab2", mode="wake"))
    _grant(repo, "sub1")
    _grant(repo, "sub2")
    bus = EventBus()
    bus.set_journal(repo.events)
    runtime = _runtime(repo, bus)
    try:
        bus.emit("session_status", a.id, status="running", collaboration_id="collab1")
        bus.emit("session_status", a.id, status="tool", collaboration_id="collab2")
        claimed = repo.inbox.claim_pending("s_b", collaboration_id="collab1")
        assert len(claimed) == 1
        assert claimed[0].payload["collaboration_id"] == "collab1"
        rest = repo.inbox.list_for_session("s_b")
        assert any(item.payload["collaboration_id"] == "collab2" for item in rest)
    finally:
        runtime.stop()


def test_interrupted_turn_requires_manual_verification(repo):
    collab, (a, _b, _c) = _setup(repo)
    repo.turns.create(turn_id="turn_running", session_id=a.id, trigger="user", status="running")
    assert repo.turns.mark_interrupted() == 1
    pending = repo.turns.list_turn_verifications()
    assert len(pending) == 1
    assert pending[0]["reason"] == "crash_mid_turn"
    repo.turns.resolve_turn_verification("turn_running", status="confirmed_not_done")
    turn = repo.turns.get("turn_running")
    assert turn is not None and turn.status == "failed"


def test_claim_pending_filters_before_limit_prevents_cold_collaboration_starvation(repo):
    collab, _sessions = _setup(repo)
    repo.subscriptions.create(_sub(sub_id="sub1", collab=collab.id, mode="wake"))
    assert repo.db.scalar(
        "SELECT COUNT(*) FROM sqlite_master WHERE type='index' "
        "AND name='idx_inbox_collab_event'"
    ) == 1
    now = "2026-11-30T00:00:00+00:00"
    for seq in range(1, 61):
        repo.db.execute(
            "INSERT INTO session_inbox(id, subscription_id, session_id, event_seq, event_id, "
            "kind, payload_json, status, attempt_count, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                f"inbox_cold_{seq}", "sub1", "s_b", seq, f"evt_cold_{seq}",
                "session_status", json.dumps({"collaboration_id": "collab2"}),
                "queued", 0, now,
            ),
        )
    repo.db.execute(
        "INSERT INTO session_inbox(id, subscription_id, session_id, event_seq, event_id, "
        "kind, payload_json, status, attempt_count, created_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?)",
        (
            "inbox_hot", "sub1", "s_b", 61, "evt_hot", "session_status",
            json.dumps({"collaboration_id": "collab1"}), "queued", 0, now,
        ),
    )

    claimed = repo.inbox.claim_pending("s_b", collaboration_id="collab1", limit=1)
    assert [item.id for item in claimed] == ["inbox_hot"]
    assert repo.db.scalar(
        "SELECT status FROM session_inbox WHERE id='inbox_hot'"
    ) == "claimed"


def test_blocked_reason_is_journaled_once_during_backfill(repo):
    collab, (a, _b, _c) = _setup(repo)
    repo.subscriptions.create(_sub(mode="wake"))
    for index in range(3):
        repo.events.append(
            event_id=f"evt_blocked_{index}",
            kind="session_status",
            session_id=a.id,
            collaboration_id=collab.id,
            status="running",
            payload={"source_session_id": a.id, "collaboration_id": collab.id},
        )
    bus = EventBus()
    bus.set_journal(repo.events)
    runtime = _runtime(repo, bus)
    try:
        runtime.backfill("sub1")
    finally:
        runtime.stop()
    count = repo.db.scalar(
        "SELECT COUNT(*) FROM session_events WHERE kind='subscription_blocked'"
    )
    assert count == 1
    sub = repo.subscriptions.get("sub1")
    assert sub is not None and sub.status == "blocked" and sub.enabled is False


def test_archive_pauses_only_watching_and_restore_does_not_resume_manual_pause(repo):
    _collab, _sessions = _setup(repo)
    repo.subscriptions.create(_sub(sub_id="sub1", mode="wake"))
    repo.subscriptions.create(_sub(sub_id="sub2", mode="wake"))
    repo.subscriptions.set_enabled("sub2", False)

    assert repo.subscriptions.disable_for_session("s_b") == 1
    sub1 = repo.subscriptions.get("sub1")
    sub2 = repo.subscriptions.get("sub2")
    assert sub1 is not None and sub1.status == "paused"
    assert sub1.status_reason == "session_archived" and sub1.enabled is False
    assert sub2 is not None and sub2.status == "paused" and sub2.status_reason is None

    assert repo.subscriptions.restore_for_session("s_b") == 1
    sub1 = repo.subscriptions.get("sub1")
    sub2 = repo.subscriptions.get("sub2")
    assert sub1 is not None and sub1.status == "watching" and sub1.enabled is True
    assert sub2 is not None and sub2.status == "paused" and sub2.enabled is False


def test_wake_ledger_cleanup_and_recent_wake_count(repo):
    _collab, _sessions = _setup(repo)
    repo.subscriptions.create(_sub(sub_id="sub1", mode="wake"))
    repo.db.execute(
        "INSERT INTO session_wake_ledger(session_id, wake_key, event_id, subscription_id, created_at) "
        "VALUES (?,?,?,?,?)",
        ("s_b", "old", "old", "sub1", "2020-01-01T00:00:00.000+00:00"),
    )
    repo.db.execute(
        "INSERT INTO session_wake_ledger(session_id, wake_key, event_id, subscription_id, created_at) "
        "VALUES (?,?,?,?,?)",
        ("s_b", "new1", "new1", "sub1", utc_now()),
    )
    repo.db.execute(
        "INSERT INTO session_wake_ledger(session_id, wake_key, event_id, subscription_id, created_at) "
        "VALUES (?,?,?,?,?)",
        ("s_b", "new2", "new2", "sub1", utc_now()),
    )
    assert repo.subscriptions.cleanup_wake_ledger(older_than_hours=24) == 1
    assert repo.db.scalar("SELECT COUNT(*) FROM session_wake_ledger") == 2


def test_cooldown_uses_persisted_last_wake_at(repo):
    _collab, _sessions = _setup(repo)
    repo.subscriptions.create(_sub(sub_id="sub1", mode="wake", cooldown_s=3600))
    bus = EventBus()
    bus.set_journal(repo.events)
    runtime = _runtime(repo, bus)
    try:
        sub = repo.subscriptions.get("sub1")
        assert sub is not None
        sub.last_wake_at = utc_now()
        assert runtime._can_wake(sub) is False
    finally:
        runtime.stop()


def test_wake_rate_limit_counts_batches_not_events(repo):
    _collab, _sessions = _setup(repo)
    repo.subscriptions.create(_sub(sub_id="sub1", mode="wake", max_wakes_per_minute=2))
    for index in range(2):
        repo.events.append(
            event_id=f"wake_batch_{index}",
            kind="subscription",
            session_id="s_b",
            status="wake",
            payload={"subscription_id": "sub1", "event_count": 10},
        )
    assert repo.subscriptions.count_recent_wake_batches("sub1", seconds=60) == 2
    bus = EventBus()
    bus.set_journal(repo.events)
    runtime = _runtime(repo, bus)
    try:
        sub = repo.subscriptions.get("sub1")
        assert sub is not None
        assert runtime._can_wake(sub) is False
    finally:
        runtime.stop()


def test_pending_wake_orders_subscriptions_by_priority(repo):
    collab, (a, _b, _c) = _setup(repo)
    repo.subscriptions.create(_sub(sub_id="low", collab=collab.id, mode="wake", priority=1))
    repo.subscriptions.create(_sub(sub_id="high", collab=collab.id, mode="wake", priority=10))
    now = utc_now()
    for index, sub_id in enumerate(("low", "high")):
        repo.db.execute(
            "INSERT INTO session_inbox(id, subscription_id, session_id, event_seq, event_id, "
            "kind, payload_json, status, attempt_count, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                f"inbox_{sub_id}", sub_id, "s_b", index + 1, f"evt_{sub_id}",
                "session_status", json.dumps({"collaboration_id": collab.id}),
                "queued", 0, now,
            ),
        )
    rows = repo.subscriptions.pending_wake()
    assert [row.subscription_id for row in rows] == ["high", "low"]
