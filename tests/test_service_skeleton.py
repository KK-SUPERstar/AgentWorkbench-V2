"""R2.1 — service skeletons, dependency direction and shadow delegation.

These tests lock the *shape* of the split, not its size: seven services exist,
they are reachable from ``AppService``, they never import the API layer or the
facade back, and the methods that already moved still behave exactly as before.
"""

from __future__ import annotations

import ast
import inspect
from pathlib import Path
from types import SimpleNamespace

import pytest

from agent_workbench.application.service import AppService
from agent_workbench.application.services import (
    CollaborationService,
    HarnessService,
    MemoryDomainService,
    ModelService,
    Services,
    SessionService,
    SupervisionService,
    TaskService,
    build_services,
)
from agent_workbench.domain.entities import ModelConfig, Session
from agent_workbench.runtime.events import EventBus
from agent_workbench.storage.database import Database
from agent_workbench.storage.migrations import apply_migrations
from agent_workbench.storage.repositories import Repository

SERVICES_DIR = Path(__file__).resolve().parents[1] / "src" / "agent_workbench" / "application" / "services"


@pytest.fixture()
def repo(tmp_path):
    db = Database(tmp_path / "services.db")
    apply_migrations(db)
    return Repository(db)


def _runtime_stub():
    return SimpleNamespace(
        index_builder=SimpleNamespace(state_for=lambda workspace: {"phase": "idle", "workspace": workspace}),
    )


def test_build_services_returns_seven_domains(repo):
    services = build_services(repo=repo, runtime=_runtime_stub(), event_bus=EventBus())

    assert isinstance(services, Services)
    assert isinstance(services.session, SessionService)
    assert isinstance(services.task, TaskService)
    assert isinstance(services.memory, MemoryDomainService)
    assert isinstance(services.collaboration, CollaborationService)
    assert isinstance(services.supervision, SupervisionService)
    assert isinstance(services.model, ModelService)
    assert isinstance(services.harness, HarnessService)
    assert set(services.as_dict()) == {
        "session", "task", "memory", "collaboration", "supervision", "model", "harness",
    }


def test_services_share_repo_and_do_not_own_state(repo):
    services = build_services(repo=repo, runtime=_runtime_stub(), event_bus=EventBus())
    assert all(service.repo is repo for service in services.as_dict().values())
    # 服务不各自持有数据库连接或额外状态
    assert all(not hasattr(service, "db") for service in services.as_dict().values())


def _service_imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
        elif isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
    return modules


def test_services_never_import_api_or_facade():
    for path in SERVICES_DIR.glob("*.py"):
        modules = _service_imports(path)
        bad = {
            name for name in modules
            if name.startswith("agent_workbench.api")
            or name == "agent_workbench.application.service"
        }
        assert not bad, f"{path.name} 引入了禁止的层：{bad}"


def test_service_package_has_no_sql():
    """R2.1 不允许把 SQL 搬进服务层；指纹必须保持 42/22。"""
    for path in SERVICES_DIR.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        for marker in ("SELECT ", "INSERT ", "UPDATE ", "DELETE FROM"):
            assert marker not in text, f"{path.name} 出现 SQL 字面量：{marker}"


def test_facade_delegates_harness_reads(repo):
    model = ModelConfig(
        id="m1", display_name="Test", provider="deepseek",
        base_url="https://api.deepseek.com", model_id="deepseek-v4-pro",
    )
    repo.models.create(model)
    session = repo.sessions.create(
        Session(id="s1", name="S1", model_config_id=model.id, model_snapshot=model.snapshot())
    )
    service = AppService(
        repo=repo,
        credentials=SimpleNamespace(),
        conversations=SimpleNamespace(),
        event_bus=EventBus(),
        runtime=SimpleNamespace(index_builder=SimpleNamespace(state_for=lambda ws: {"phase": "idle"})),
        memory=SimpleNamespace(),
    )

    calls: list[str] = []
    harness = service.services.harness
    harness.harness_tool_capabilities = lambda: calls.append("tools") or {"items": []}
    harness.harness_index_status = lambda sid: calls.append(f"index:{sid}") or {"available": False}
    harness.latest_turn_error = lambda sid: calls.append(f"error:{sid}") or None

    assert service.harness_tool_capabilities() == {"items": []}
    assert service.harness_index_status(session.id) == {"available": False}
    assert service.latest_turn_error(session.id) is None
    assert calls == ["tools", f"index:{session.id}", f"error:{session.id}"]


def test_moved_method_signatures_are_frozen():
    assert list(inspect.signature(AppService.harness_tool_capabilities).parameters) == ["self"]
    assert list(inspect.signature(AppService.harness_index_status).parameters) == ["self", "session_id"]
    assert list(inspect.signature(AppService.latest_turn_error).parameters) == ["self", "session_id"]


def test_harness_capabilities_semantics_unchanged(repo):
    harness = HarnessService(repo=repo, runtime=_runtime_stub(), event_bus=EventBus())
    payload = harness.harness_tool_capabilities()

    assert set(payload) == {"items", "sources", "counts"}
    counts = payload["counts"]
    assert counts["registered"] == len(payload["items"])
    assert counts["executable"] == sum(1 for tool in payload["items"] if tool["executable"])
    assert counts["local_executable"] == sum(
        1 for tool in payload["items"] if tool["executable"] and tool["source"] == "local"
    )
    assert counts["sources"] == len(payload["sources"])
    assert counts["unavailable_sources"] == sum(1 for source in payload["sources"] if not source["executable"])


def test_harness_index_status_requires_session(repo):
    harness = HarnessService(repo=repo, runtime=_runtime_stub(), event_bus=EventBus())
    with pytest.raises(KeyError):
        harness.harness_index_status("nope")


def test_harness_index_status_without_workspace(repo):
    model = ModelConfig(
        id="m1", display_name="Test", provider="deepseek",
        base_url="https://api.deepseek.com", model_id="deepseek-v4-pro",
    )
    repo.models.create(model)
    session = repo.sessions.create(
        Session(id="s1", name="S1", model_config_id=model.id, model_snapshot=model.snapshot())
    )
    harness = HarnessService(repo=repo, runtime=_runtime_stub(), event_bus=EventBus())

    payload = harness.harness_index_status(session.id)

    assert payload["available"] is False
    assert payload["reason"] == "workspace_not_set"
    assert payload["index"] is None and payload["build"] is None

