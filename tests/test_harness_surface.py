from __future__ import annotations

import asyncio

import pytest

from agent_workbench.application.service import AppService
from agent_workbench.domain.entities import ModelConfig
from agent_workbench.runtime.conversation import ConversationManager
from agent_workbench.runtime.events import EventBus
from agent_workbench.runtime.manager import RuntimeManager
from agent_workbench.runtime.memory import MemoryService
from agent_workbench.security.credentials import CredentialStore
from agent_workbench.storage.database import Database
from agent_workbench.storage.migrations import apply_migrations
from agent_workbench.storage.repositories import Repository
from agent_workbench.tools import file_index as fi


@pytest.fixture(autouse=True)
def _isolated_data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_WORKBENCH_DATA_DIR", str(tmp_path / "data"))
    fi.close_all()
    yield
    fi.close_all()


@pytest.fixture()
def stack(tmp_path):
    db = Database(tmp_path / "surface.db")
    apply_migrations(db)
    repo = Repository(db)
    bus = EventBus()
    bus.set_journal(repo.events)
    runtime = RuntimeManager(
        repo=repo,
        credentials=CredentialStore(repo.secrets),
        event_bus=bus,
        conversations=ConversationManager(tmp_path / "conversations.db"),
        memory=MemoryService(tmp_path / "memory.db", project_id="test"),
    )
    service = AppService(
        repo=repo,
        credentials=CredentialStore(repo.secrets),
        conversations=ConversationManager(tmp_path / "conversations.db"),
        event_bus=bus,
        runtime=runtime,
    )
    model = repo.models.create(ModelConfig(
        id="m1", display_name="Test", provider="deepseek",
        base_url="https://api.deepseek.com", model_id="deepseek-v4-pro",
    ))
    return service, runtime, model, tmp_path


def test_tool_capabilities_keep_registered_and_executable_separate(stack):
    service, _runtime, _model, _tmp = stack
    payload = service.harness_tool_capabilities()

    names = {row["name"] for row in payload["items"]}
    assert {"git_diff", "search_code", "read_symbol", "index_status", "run_command"} <= names
    assert all(row["executable"] is True for row in payload["items"])  # local tools
    assert payload["counts"]["registered"] == len(payload["items"])
    assert payload["counts"]["executable"] == len(payload["items"])

    sources = {row["name"]: row for row in payload["sources"]}
    assert sources["skills"]["executable"] is False
    assert sources["skills"]["boundary"]
    assert sources["mcp:agent-workbench"]["executable"] is True
    assert payload["counts"]["unavailable_sources"] == 1
    assert payload["counts"]["sources"] == 2


def test_index_status_unknown_session_raises(stack):
    service, _runtime, _model, _tmp = stack
    with pytest.raises(KeyError):
        service.harness_index_status("does-not-exist")


@pytest.mark.asyncio
async def test_index_status_without_workspace_is_explicit(stack):
    service, runtime, model, _tmp = stack
    try:
        session = service.create_session(name="no workspace", model_config_id=model.id)
        payload = service.harness_index_status(session.id)
        assert payload["available"] is False
        assert payload["reason"] == "workspace_not_set"
        assert payload["index"] is None
    finally:
        await runtime.shutdown()


@pytest.mark.asyncio
async def test_index_status_reports_coverage_and_build_state(stack):
    service, runtime, model, tmp_path = stack
    try:
        workspace = tmp_path / "ws"
        (workspace / "src").mkdir(parents=True)
        (workspace / "src" / "app.py").write_text("def boot():\n    return 1\n", encoding="utf-8")
        session = service.create_session(name="indexed", model_config_id=model.id, workspace_path=str(workspace))

        # create_session schedules a background build; wait for it to settle.
        for _ in range(200):
            state = runtime.index_builder.state_for(workspace)
            if state["phase"] == "ready" or state["building"] is False:
                break
            await asyncio.sleep(0.05)

        payload = service.harness_index_status(session.id)
        assert payload["available"] is True
        assert payload["workspace"] == str(workspace)
        assert payload["index"]["parser"] == "regex"
        assert payload["index"]["fts5"] is True
        assert payload["index"]["files"] >= 1
        assert payload["build"]["building"] is False
        assert payload["build"]["phase"] == "ready"
        assert payload["build"]["files"] >= 1
    finally:
        await runtime.shutdown()


@pytest.mark.asyncio
async def test_build_is_scheduled_exactly_once_per_workspace(stack):
    service, runtime, model, tmp_path = stack
    try:
        workspace = tmp_path / "ws2"
        workspace.mkdir()
        (workspace / "a.py").write_text("def f():\n    return 1\n", encoding="utf-8")
        session = service.create_session(name="build", model_config_id=model.id, workspace_path=str(workspace))

        # The manager already scheduled this workspace; a second schedule is
        # refused either because the build runs or the cooldown is active.
        assert runtime.index_builder.schedule(workspace, session.id) is False

        for _ in range(200):
            if runtime.index_builder.state_for(workspace)["building"] is False:
                break
            await asyncio.sleep(0.05)

        final = service.harness_index_status(session.id)
        assert final["build"]["phase"] == "ready"
        assert final["build"]["files"] == 1
        assert final["index"]["files"] == 1
    finally:
        await runtime.shutdown()
