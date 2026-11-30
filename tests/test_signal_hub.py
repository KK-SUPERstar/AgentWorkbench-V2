from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from agent_workbench.domain.entities import Collaboration, ModelConfig, Session
from agent_workbench.runtime.events import EventBus
from agent_workbench.runtime.signal_hub import CollaborationSignalHub, PeerSignal
from agent_workbench.tools.collaboration_tools import get_peer_status
from agent_workbench.tools.context import ActiveCollaboration, SessionDeps
from agent_workbench.storage.database import Database
from agent_workbench.storage.migrations import apply_migrations
from agent_workbench.storage.repositories import Repository


@pytest.fixture()
def repo(tmp_path):
    db = Database(tmp_path / "signal.db")
    apply_migrations(db)
    return Repository(db)


def _model() -> ModelConfig:
    return ModelConfig(
        id="m1", display_name="Test", provider="deepseek",
        base_url="https://api.deepseek.com", model_id="deepseek-v4-pro",
    )


def _setup(repo):
    model = repo.models.create(_model())
    sessions = [
        repo.sessions.create(Session(
            id=f"s{i}", name=f"Agent {i}", model_config_id=model.id,
            model_snapshot=model.snapshot(),
        ))
        for i in (1, 2, 3)
    ]
    a, b, c = sessions
    collab = repo.collaborations.create(Collaboration(
        id="collab1", mode="active", initiator_session_id=a.id,
        partner_session_id=b.id, direction="two_way", status="running",
    ))
    for session in sessions:
        repo.collaborations.add_member(collab.id, session.id)
    repo.collab_edges.add(collab.id, a.id, b.id)
    repo.collab_edges.add(collab.id, b.id, c.id)
    bus = EventBus()
    hub = CollaborationSignalHub(repo, bus)
    hub.start()
    return hub, bus, collab, sessions


def test_snapshot_is_scoped_to_directed_neighbours(repo):
    hub, bus, collab, (a, b, c) = _setup(repo)
    try:
        bus.emit("session_status", b.id, status="running")
        bus.emit("turn_started", b.id, turn_id="turn1", trigger="delivery")
        bus.emit("assistant_delta", b.id, turn_id="turn1", text="working")

        peers = hub.snapshot(a.id)
        assert [item["session_id"] for item in peers] == [b.id]
        assert peers[0]["status"] == "running"
        assert peers[0]["stale"] is False
        assert hub.snapshot(a.id, target_session_id=c.id) == []
        assert hub.signals_for_session(b.id)[0]["status"] == "running"
    finally:
        hub.stop()


def test_turn_finished_and_close_are_reflected(repo):
    hub, bus, collab, (a, b, _c) = _setup(repo)
    try:
        bus.emit("session_status", b.id, status="running")
        bus.emit("turn_finished", b.id, turn_id="turn1", status="completed")
        peer = hub.snapshot(a.id)[0]
        assert peer["turn_status"] == "completed"
        assert peer["status"] == "idle"

        hub.close(collab.id)
        assert hub.snapshot(a.id) == []
        assert hub.signals_for_session(b.id) == []
    finally:
        hub.stop()


def test_collaboration_lifecycle_events_normalize_running(repo):
    hub, bus, collab, (a, b, _c) = _setup(repo)
    try:
        bus.emit("collaboration", a.id, status="started", collaboration_id=collab.id)
        bus.emit("turn_started", b.id, turn_id="turn1", trigger="delivery")
        assert hub.snapshot(a.id)[0]["status"] == "running"

        bus.emit("collaboration", a.id, status="paused", collaboration_id=collab.id)
        assert hub.snapshot(a.id)[0]["status"] == "paused"

        bus.emit("collaboration", a.id, status="resumed", collaboration_id=collab.id)
        assert hub.snapshot(a.id)[0]["status"] == "running"
    finally:
        hub.stop()


def test_pause_masks_active_peer_status(repo):
    hub, bus, collab, (a, b, _c) = _setup(repo)
    try:
        bus.emit("session_status", b.id, status="running")
        bus.emit("tool_call", b.id, turn_id="turn1", tool="read_file")
        assert hub.snapshot(a.id)[0]["status"] == "tool"

        hub.set_status(collab.id, "paused")
        assert hub.snapshot(a.id)[0]["status"] == "paused"
        assert hub.signals_for_session(b.id)[0]["status"] == "paused"

        hub.set_status(collab.id, "running")
        assert hub.snapshot(a.id)[0]["status"] == "tool"
    finally:
        hub.stop()


def test_peer_signal_marks_long_silence_as_stale():
    old = (datetime.now(timezone.utc) - timedelta(seconds=60)).isoformat()
    signal = PeerSignal(
        collaboration_id="collab1", session_id="s1", name="Agent",
        status="running", last_event_at=old,
    )
    assert signal.is_stale() is True
    assert signal.to_dict()["stale"] is True
    assert signal.to_dict()["last_event_age_s"] is not None


def test_get_peer_status_returns_snapshot_and_denies_outside_peer(repo, tmp_path):
    hub, bus, collab, (a, b, c) = _setup(repo)
    try:
        bus.emit("session_status", b.id, status="tool")
        deps = SessionDeps(
            session_id=a.id,
            session_name=a.name,
            workspace_root=tmp_path,
            permissions={},
            attachments_dir=tmp_path,
            collaboration=ActiveCollaboration(
                collaboration_id=collab.id,
                mode="active",
                self_session_id=a.id,
                peer_session_id=b.id,
                peer_name=b.name,
            ),
            peer_signals=lambda target=None: hub.snapshot(a.id, target),
        )
        ctx = SimpleNamespace(deps=deps)

        result = json.loads(asyncio.run(get_peer_status(ctx)))
        assert result["status"] == "success"
        assert result["peers"][0]["status"] == "tool"

        denied = json.loads(asyncio.run(get_peer_status(ctx, target_session_id=c.id)))
        assert denied["status"] == "denied"
    finally:
        hub.stop()
