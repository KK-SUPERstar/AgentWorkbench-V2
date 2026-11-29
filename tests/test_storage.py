from __future__ import annotations

import pytest

from agent_workbench.domain.entities import Collaboration, ModelConfig, Session, Turn
from agent_workbench.storage.database import Database
from agent_workbench.storage.migrations import apply_migrations, current_version
from agent_workbench.storage.repositories import Repository


@pytest.fixture()
def repo(tmp_path):
    db = Database(tmp_path / "test.db")
    apply_migrations(db)
    return Repository(db)


def make_model() -> ModelConfig:
    return ModelConfig(
        id="m1", display_name="Test", provider="deepseek",
        base_url="https://api.deepseek.com", model_id="deepseek-v4-pro",
    )


def make_session(model: ModelConfig) -> Session:
    return Session(
        id="s1", name="S1", model_config_id=model.id, model_snapshot=model.snapshot(),
        workspace_path=None, permissions={"read": True, "write": False, "terminal": False, "dangerous": False},
    )


def test_migration_version(repo):
    assert current_version(repo.db) == 3


def test_model_and_session_crud(repo):
    model = repo.models.create(make_model())
    assert repo.models.count() == 1
    session = repo.sessions.create(make_session(model))
    assert repo.sessions.get(session.id).name == "S1"
    session.name = "renamed"
    repo.sessions.update(session)
    assert repo.sessions.get(session.id).name == "renamed"
    with pytest.raises(ValueError):
        repo.models.delete(model.id)
    repo.sessions.delete(session.id)
    repo.models.delete(model.id)
    assert repo.models.count() == 0


def test_turn_and_message_sequence(repo):
    model = repo.models.create(make_model())
    session = repo.sessions.create(make_session(model))
    t1 = repo.turns.create(turn_id="t1", session_id=session.id, trigger="user")
    t2 = repo.turns.create(turn_id="t2", session_id=session.id, trigger="user")
    assert (t1.seq, t2.seq) == (1, 2)
    repo.messages.add(message_id="m1", session_id=session.id, turn_id=t1.id, role="user", kind="text", content="hi")
    repo.messages.add(message_id="m2", session_id=session.id, turn_id=t1.id, role="assistant", kind="text", content="hello")
    assert [m.content for m in repo.messages.list(session.id)] == ["hi", "hello"]


def test_delivery_dedupe_and_budget(repo):
    model = repo.models.create(make_model())
    s1 = repo.sessions.create(make_session(model))
    s2 = Session(id="s2", name="S2", model_config_id=model.id, model_snapshot=model.snapshot())
    repo.sessions.create(s2)
    collab = repo.collaborations.create(Collaboration(
        id="c1", mode="relay", initiator_session_id=s1.id, partner_session_id=s2.id,
        direction="two_way", status="running", max_deliveries=1,
    ))
    d, reason = repo.deliveries.enqueue_checked(
        delivery_id="d1", collaboration_id=collab.id, sender_session_id=s1.id,
        recipient_session_id=s2.id, source_turn_id="t1", causation_id="t1", body="hi",
    )
    assert d is not None and reason == "ok"
    dup, reason = repo.deliveries.enqueue_checked(
        delivery_id="d2", collaboration_id=collab.id, sender_session_id=s1.id,
        recipient_session_id=s2.id, source_turn_id="t1", causation_id="t1", body="hi again",
    )
    assert dup is None and "重复" in reason
    over, reason = repo.deliveries.enqueue_checked(
        delivery_id="d3", collaboration_id=collab.id, sender_session_id=s1.id,
        recipient_session_id=s2.id, source_turn_id="t2", causation_id="t2", body="next",
    )
    assert over is None and "最大" in reason
    assert repo.collaborations.get(collab.id).status == "ended"


def test_recover_running_delivery_to_uncertain(repo):
    model = repo.models.create(make_model())
    s1 = repo.sessions.create(make_session(model))
    s2 = repo.sessions.create(Session(id="s2", name="S2", model_config_id=model.id, model_snapshot=model.snapshot()))
    repo.collaborations.create(Collaboration(
        id="c1", mode="relay", initiator_session_id=s1.id, partner_session_id=s2.id,
        direction="two_way", status="running", max_deliveries=10,
    ))
    repo.deliveries.enqueue_checked(
        delivery_id="d1", collaboration_id="c1", sender_session_id=s1.id,
        recipient_session_id=s2.id, source_turn_id="t1", causation_id="t1", body="hi",
    )
    claimed = repo.deliveries.claim_next(s2.id)
    assert claimed is not None
    assert repo.deliveries.recover_startup() == 1
    assert repo.deliveries.get("d1").status == "uncertain"
