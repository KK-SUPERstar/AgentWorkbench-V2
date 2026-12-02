"""V3.4 编排器：成员快照 + 状态机（只调度不执行）。"""
from __future__ import annotations

import pytest

from agent_workbench.runtime.events import EventBus
from agent_workbench.runtime.manager import RuntimeManager
from agent_workbench.security.credentials import CredentialStore
from agent_workbench.storage.database import Database
from agent_workbench.storage.migrations import MIGRATIONS, apply_migrations
from agent_workbench.storage.repositories import Repository


@pytest.fixture()
def repo(tmp_path):
    from agent_workbench.domain.entities import ModelConfig

    db = Database(tmp_path / "t.db")
    apply_migrations(db)
    repository = Repository(db)
    repository.models.create(ModelConfig(
        id="m1", display_name="m", provider="openai",
        base_url="http://127.0.0.1:1/v1", model_id="local",
    ))
    return repository


def _make_agent(repo, agent_id: str):
    from agent_workbench.domain.entities import AgentProfile

    repo.agents.create(AgentProfile(
        id=agent_id, name=agent_id, model_config_id="m1",
        default_workspace=None,
    ))


@pytest.fixture()
def runtime(repo):
    _make_agent(repo, "agent_a")
    _make_agent(repo, "agent_b")
    return RuntimeManager(
        repo=repo,
        credentials=CredentialStore(repo.secrets),
        event_bus=EventBus(),
        conversations=None,
        memory=None,
    )


def test_migration_21_tables(repo):
    assert any(version == 21 for version, _ in MIGRATIONS)
    for table in ("group_session_members", "group_run_state"):
        row = repo.db.query_one(
            "SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,)
        )
        assert row is not None


@pytest.mark.asyncio
async def test_group_session_members_snapshot(repo, runtime):
    events = []
    runtime.event_bus.subscribe(lambda ev: events.append(ev))
    result = await runtime.create_group_v3(
        name="g", objective="o", member_agent_ids=["agent_a", "agent_b"],
    )
    gse = result["group_session"].id
    members = repo.groups.snapshot_members(gse)
    assert {m["agent_id"] for m in members} == {"agent_a", "agent_b"}
    assert all(m["context_id"] for m in members), "快照必须带成员执行上下文"
    # 状态初始 running。
    state = repo.groups.get_run_state(gse)
    assert state["state"] == "running"
    await runtime.shutdown()


@pytest.mark.asyncio
async def test_orchestrator_state_machine(repo, runtime):
    events = []
    runtime.event_bus.subscribe(lambda ev: events.append(ev))
    result = await runtime.create_group_v3(
        name="g", objective="o", member_agent_ids=["agent_a"],
    )
    gse = result["group_session"].id

    advanced = runtime.orchestrator_advance(gse)
    assert advanced["state"] == "running" and advanced["current_round"] == 1

    paused = runtime.orchestrator_pause(gse, reason="验收中")
    assert paused["state"] == "paused"

    completed = runtime.orchestrator_complete(gse, verdict="pass")
    assert completed["state"] == "completed"

    await runtime.shutdown()
    kinds = [ev.kind for ev in events]
    assert "group.round_advanced" in kinds
    assert "group.paused" in kinds
    assert "group.task_completed" in kinds
