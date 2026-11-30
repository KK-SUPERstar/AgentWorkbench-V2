import asyncio
from types import SimpleNamespace

import pytest

from agent_workbench.adapters.base import AdapterNotAvailable
from agent_workbench.adapters.registry import create_adapter
from agent_workbench.domain.entities import Collaboration, ModelConfig, Session
from agent_workbench.storage.database import Database
from agent_workbench.storage.migrations import apply_migrations
from agent_workbench.storage.repositories import Repository


@pytest.fixture()
def repo(tmp_path):
    db = Database(tmp_path / "test.db")
    apply_migrations(db)
    return Repository(db)


def _model(repo: Repository) -> ModelConfig:
    return repo.models.create(ModelConfig(
        id="", display_name="m", provider="deepseek", base_url="https://api.deepseek.com",
        model_id="deepseek-v4-pro", credential_ref="cred",
    ))


def _session(repo: Repository, model_id: str, name: str) -> Session:
    return repo.sessions.create(Session(
        id=f"sess_{name}", name=name, model_config_id=model_id,
        model_snapshot={}, workspace_path=None, system_prompt="", permissions={},
    ))


def test_web_agent_requires_bound_account(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_WORKBENCH_DATA_DIR", str(tmp_path))
    session = SimpleNamespace(id="sess-web", permissions={"read": True}, workspace_path=str(tmp_path))
    adapter = create_adapter("web_playwright", session=session)

    async def run():
        await adapter.send_message("hello")
        await adapter.wait_for_completion()

    with pytest.raises(AdapterNotAvailable):
        asyncio.run(run())


def test_session_adapter_type_defaults_to_pydantic_ai(repo):
    model = _model(repo)
    session = _session(repo, model.id, "a")
    loaded = repo.sessions.get(session.id)
    assert loaded is not None
    assert loaded.adapter_type == "pydantic_ai"


def test_collaboration_members_and_directed_edges(repo):
    model = _model(repo)
    a = _session(repo, model.id, "a")
    b = _session(repo, model.id, "b")
    c = _session(repo, model.id, "c")
    collab = repo.collaborations.create(Collaboration(
        id="c1", mode="relay", initiator_session_id=a.id, partner_session_id=b.id,
        direction="two_way", status="running", max_deliveries=20, initial_task="go",
    ))
    repo.collaborations.add_member(collab.id, a.id, "initiator")
    repo.collaborations.add_member(collab.id, b.id, "partner")
    repo.collaborations.add_member(collab.id, c.id, "member")
    repo.collab_edges.add(collab.id, a.id, b.id)
    repo.collab_edges.add(collab.id, b.id, c.id)
    repo.collab_edges.add(collab.id, c.id, a.id)
    repo.collab_edges.add(collab.id, a.id, b.id)  # duplicate ignored

    assert repo.collaborations.members(collab.id) == [a.id, b.id, c.id]
    assert repo.collab_edges.targets(collab.id, a.id) == [b.id]
    assert repo.collab_edges.targets(collab.id, b.id) == [c.id]
    assert repo.collab_edges.targets(collab.id, c.id) == [a.id]
    assert repo.collaborations.active_for_session(c.id).id == collab.id
    assert len(repo.collab_edges.list(collab.id)) == 3
