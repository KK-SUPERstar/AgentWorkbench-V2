"""M0 memory-space persistence, access policy, service gating and deletion tests.

Covers the migration 10 model in docs/design/memory/AUDIT-AND-MODEL.md:
memory_spaces / memory_entries / memory_grants, MemoryAccessPolicy ACL checks,
AppService memory facade, SessionDeletion purge modes and the Harness
memory_enabled gate in build_agent / SessionDeps.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from agent_workbench.application.memory_policy import MemoryAccessPolicy
from agent_workbench.application.service import AppService
from agent_workbench.application.session_deletion import SessionDeletionService
from agent_workbench.runtime.agent_builder import build_agent
from agent_workbench.storage.migrations import run_migrations
from agent_workbench.storage.repositories import Repository
from agent_workbench.tools.context import SessionDeps


def _repo(tmp_path: Path) -> Repository:
    conn = sqlite3.connect(tmp_path / "test.db")
    run_migrations(conn)
    conn.commit()
    return Repository(conn)


def _make_service(tmp_path: Path) -> AppService:
    repo = _repo(tmp_path)
    model = repo.models.create(
        name="测试模型",
        provider="test",
        model_id="gpt-test",
        api_key="",
        base_url="",
        temperature=0.7,
        max_tokens=1024,
    )
    return AppService(repo=repo, data_dir=tmp_path, model_config_id=model.id)


def _make_session(service: AppService, tmp_path: Path, *, memory_scope: str = "agent"):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    return service.create_session(
        name="记忆测试",
        workspace_path=str(workspace),
        memory_enabled=True,
        memory_scope=memory_scope,
    )


# ---------------------------------------------------------------------------
# migration 10 schema
# ---------------------------------------------------------------------------

def test_migration10_creates_memory_tables(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    version = repo.conn.execute("PRAGMA user_version").fetchone()[0]
    assert version >= 10
    names = {
        row[0]
        for row in repo.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND "
            "name IN ('memory_spaces','memory_entries','memory_grants')"
        ).fetchall()
    }
    assert names == {"memory_spaces", "memory_entries", "memory_grants"}


def test_migration10_idempotent_on_existing_db(tmp_path: Path) -> None:
    conn = sqlite3.connect(tmp_path / "test.db")
    run_migrations(conn)
    run_migrations(conn)
    assert conn.execute("PRAGMA user_version").fetchone()[0] >= 10
    conn.close()


# ---------------------------------------------------------------------------
# MemorySpaceRepository
# ---------------------------------------------------------------------------

def test_space_identity_constraints(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    space = repo.memory_spaces.create(kind="project", name="proj-a", display_name="项目 A")
    assert space.id.startswith("memspace_")
    assert space.kind == "project"
    assert space.archived is False

    # (kind, name) is unique.
    with pytest.raises(sqlite3.IntegrityError):
        repo.memory_spaces.create(kind="project", name="proj-a", display_name="重复")
    # Unknown kind is rejected.
    with pytest.raises(sqlite3.IntegrityError):
        repo.memory_spaces.create(kind="galaxy", name="x", display_name="X")
    # Session space must carry a session_id.
    with pytest.raises(sqlite3.IntegrityError):
        repo.memory_spaces.create(kind="session", name="sess-x", display_name="S")

    fetched = repo.memory_spaces.get(space.id)
    assert fetched is not None and fetched.name == "proj-a"
    assert repo.memory_spaces.find_by_name("project", "proj-a") is not None
    assert repo.memory_spaces.find_by_name("workgroup", "missing") is None


def test_space_archive_and_listing_filters(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    live = repo.memory_spaces.create(kind="agent", name="agent-1", display_name="A1")
    archived = repo.memory_spaces.create(kind="agent", name="agent-2", display_name="A2")
    repo.memory_spaces.archive(archived.id)

    all_spaces = repo.memory_spaces.list_all()
    active = repo.memory_spaces.list_active()
    assert {s.id for s in all_spaces} >= {live.id, archived.id}
    assert live.id in {s.id for s in active}
    assert archived.id not in {s.id for s in active}
    assert repo.memory_spaces.get(archived.id).archived is True


def test_ensure_space_idempotent(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    first = repo.memory_spaces.ensure(kind="workspace", name="ws-1", display_name="WS")
    second = repo.memory_spaces.ensure(kind="workspace", name="ws-1", display_name="WS")
    assert first.id == second.id


# ---------------------------------------------------------------------------
# MemoryEntryRepository + MemoryGrantRepository
# ---------------------------------------------------------------------------

def test_entry_crud_versions_and_unique_path(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    space = repo.memory_spaces.create(kind="project", name="proj", display_name="P")
    entry = repo.memory_entries.create(
        space_id=space.id, path="MEMORY.md", title="主记忆",
        content="alpha", entry_type="user_note", source_session_id=None,
    )
    assert entry.id.startswith("mentry_")
    assert entry.version == 1

    updated = repo.memory_entries.update(entry.id, "beta")
    assert updated.version == 2 and updated.content == "beta"
    assert repo.memory_entries.get(entry.id).version == 2

    with pytest.raises(sqlite3.IntegrityError):
        repo.memory_entries.create(
            space_id=space.id, path="MEMORY.md", title="dup", content="x",
        )
    listed = repo.memory_entries.list_for_space(space.id)
    assert [e.id for e in listed] == [entry.id]
    assert repo.memory_entries.get_by_path(space.id, "MEMORY.md").id == entry.id
    assert repo.memory_entries.get_by_path(space.id, "nope.md") is None


def test_entry_foreign_key_and_delete(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    space = repo.memory_spaces.create(kind="project", name="proj", display_name="P")
    entry = repo.memory_entries.create(
        space_id=space.id, path="MEMORY.md", title="t", content="c",
    )
    with pytest.raises(sqlite3.IntegrityError):
        repo.memory_entries.create(
            space_id="memspace_missing", path="x.md", title="t", content="c",
        )
    assert repo.memory_entries.delete(entry.id) is True
    assert repo.memory_entries.get(entry.id) is None
    assert repo.memory_entries.delete(entry.id) is False


def test_grant_crud_unique_constraint_and_listing(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    session = _make_session(_make_service(tmp_path / "svc"), tmp_path / "svc")
    space = repo.memory_spaces.create(kind="workgroup", name="wg", display_name="WG")
    grant = repo.memory_grants.grant(
        space_id=space.id, session_id=session.id,
        permissions="read", granted_by="user",
    )
    assert grant.id.startswith("mgrant_") and grant.revoked is False

    with pytest.raises(sqlite3.IntegrityError):
        repo.memory_grants.grant(
            space_id=space.id, session_id=session.id,
            permissions="read", granted_by="user",
        )
    # Invalid permission rejected.
    with pytest.raises(sqlite3.IntegrityError):
        repo.memory_grants.grant(
            space_id=space.id, session_id="other",
            permissions="destroy", granted_by="user",
        )

    assert repo.memory_grants.find(space.id, session.id) is not None
    [listed] = repo.memory_grants.list_for_session(session.id)
    assert listed.id == grant.id
    assert repo.memory_grants.list_for_space(space.id)[0].id == grant.id

    repo.memory_grants.revoke(grant.id)
    assert repo.memory_grants.find(space.id, session.id) is None
    # Re-grant after revoke is allowed.
    again = repo.memory_grants.grant(
        space_id=space.id, session_id=session.id,
        permissions="read,write", granted_by="user",
    )
    assert again.permissions == "read,write"


def test_grant_revoked_excluded_from_active_lookup(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    svc_dir = tmp_path / "svc"
    session = _make_session(_make_service(svc_dir), svc_dir)
    space = repo.memory_spaces.create(kind="project", name="p", display_name="P")
    grant = repo.memory_grants.grant(space.id, session.id, "read", "user")
    repo.memory_grants.revoke(grant.id)
    assert repo.memory_grants.list_for_session(session.id) == []
    assert repo.memory_grants.list_for_space(space.id) == []


# ---------------------------------------------------------------------------
# MemoryAccessPolicy
# ---------------------------------------------------------------------------

def test_policy_owner_scopes_always_allowed(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    svc_dir = tmp_path / "svc"
    session = _make_session(_make_service(svc_dir), svc_dir)
    agent_space = repo.memory_spaces.create(kind="agent", name=session.agent_id, display_name="A")
    session_space = repo.memory_spaces.create(
        kind="session", name=session.id, display_name="S", session_id=session.id,
    )
    policy = MemoryAccessPolicy(repo)

    assert policy.check(session.agent_id, agent_space.id, "read") is True
    assert policy.check(session.agent_id, agent_space.id, "write") is True
    assert policy.check(session.agent_id, session_space.id, "read") is True
    assert policy.check(session.agent_id, session_space.id, "write") is True


def test_policy_shared_spaces_require_grants(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    svc_dir = tmp_path / "svc"
    session = _make_session(_make_service(svc_dir), svc_dir)
    other_agent_space = repo.memory_spaces.create(kind="agent", name="agent_other", display_name="O")
    project_space = repo.memory_spaces.create(kind="project", name="proj", display_name="P")
    policy = MemoryAccessPolicy(repo)

    # No grant: deny and explain.
    allowed, reason = policy.check_with_reason(session.agent_id, project_space.id, "read")
    assert allowed is False and "授权" in reason
    assert policy.check(session.agent_id, other_agent_space.id, "write") is False
    # Unknown space is a deny, not an exception.
    assert policy.check(session.agent_id, "memspace_missing", "read") is False

    repo.memory_grants.grant(project_space.id, session.id, "read", "user")
    assert policy.check(session.agent_id, project_space.id, "read") is True
    # read grant must not confer write.
    allowed, reason = policy.check_with_reason(session.agent_id, project_space.id, "write")
    assert allowed is False and "write" in reason

    repo.memory_grants.grant(other_agent_space.id, session.id, "read,write", "user")
    assert policy.check(session.agent_id, other_agent_space.id, "write") is True


def test_policy_archived_space_is_read_only(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    svc_dir = tmp_path / "svc"
    session = _make_session(_make_service(svc_dir), svc_dir)
    space = repo.memory_spaces.create(kind="workgroup", name="wg", display_name="WG")
    repo.memory_grants.grant(space.id, session.id, "read,write", "user")
    repo.memory_spaces.archive(space.id)
    policy = MemoryAccessPolicy(repo)

    assert policy.check(session.agent_id, space.id, "read") is True
    allowed, reason = policy.check_with_reason(session.agent_id, space.id, "write")
    assert allowed is False and "归档" in reason


def test_policy_invalid_permission_denied(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    svc_dir = tmp_path / "svc"
    session = _make_session(_make_service(svc_dir), svc_dir)
    space = repo.memory_spaces.create(kind="agent", name=session.agent_id, display_name="A")
    policy = MemoryAccessPolicy(repo)
    assert policy.check(session.agent_id, space.id, "destroy") is False


# ---------------------------------------------------------------------------
# AppService facade
# ---------------------------------------------------------------------------

def test_service_ensure_memory_space_and_entry(tmp_path: Path) -> None:
    service = _make_service(tmp_path)
    session = _make_session(service, tmp_path)

    space = service.ensure_memory_space("project", "proj-x", display_name="项目 X")
    assert space.kind == "project"
    again = service.ensure_memory_space("project", "proj-x", display_name="项目 X")
    assert again.id == space.id

    entry = service.save_memory_entry(
        session.agent_id, space.id, path="MEMORY.md",
        title="t", content="hello",
    )
    assert entry.version == 1 and entry.content == "hello"
    updated = service.save_memory_entry(
        session.agent_id, space.id, path="MEMORY.md",
        title="t", content="hello v2",
    )
    assert updated.version == 2 and updated.content == "hello v2"


def test_service_save_memory_entry_enforces_acl(tmp_path: Path) -> None:
    service = _make_service(tmp_path)
    session = _make_session(service, tmp_path)
    foreign = service.ensure_memory_space("agent", "agent_stranger", display_name="陌生人")

    with pytest.raises(PermissionError):
        service.save_memory_entry(
            session.agent_id, foreign.id, path="MEMORY.md",
            title="t", content="hack",
        )

    service.grant_memory_access(foreign.id, session.id, "read,write")
    entry = service.save_memory_entry(
        session.agent_id, foreign.id, path="MEMORY.md",
        title="t", content="allowed",
    )
    assert entry.content == "allowed"


def test_service_list_and_read_memory_entries(tmp_path: Path) -> None:
    service = _make_service(tmp_path)
    session = _make_session(service, tmp_path)
    space = service.ensure_memory_space("project", "proj", display_name="P")
    service.grant_memory_access(space.id, session.id, "read")
    service.save_memory_entry(
        session.agent_id, space.id, path="MEMORY.md", title="a", content="A",
    )
    # Save through a second write-capable path: grant write first.
    service.grant_memory_access(space.id, session.id, "read,write")
    service.save_memory_entry(
        session.agent_id, space.id, path="notes/x.md", title="b", content="B",
    )

    entries = service.list_memory_entries(session.agent_id, space.id)
    assert {e.path for e in entries} == {"MEMORY.md", "notes/x.md"}
    record = service.read_memory_entry(session.agent_id, space.id, "notes/x.md")
    assert record is not None and record.content == "B"

    # Read denied without grant: another agent.
    with pytest.raises(PermissionError):
        service.read_memory_entry("agent_stranger", space.id, "MEMORY.md")
    assert service.read_memory_entry(session.agent_id, space.id, "missing.md") is None


def test_service_grant_and_revoke_memory_access(tmp_path: Path) -> None:
    service = _make_service(tmp_path)
    session = _make_session(service, tmp_path)
    space = service.ensure_memory_space("workgroup", "wg", display_name="WG")

    with pytest.raises(ValueError):
        service.grant_memory_access(space.id, session.id, "destroy")
    grant = service.grant_memory_access(space.id, session.id, "read")
    assert grant.permissions == "read"

    service.revoke_memory_access(grant.id)
    with pytest.raises(PermissionError):
        service.list_memory_entries(session.agent_id, space.id)


def test_service_grant_validates_space_and_session(tmp_path: Path) -> None:
    service = _make_service(tmp_path)
    session = _make_session(service, tmp_path)
    with pytest.raises(KeyError):
        service.grant_memory_access("memspace_missing", session.id, "read")
    space = service.ensure_memory_space("project", "p", display_name="P")
    with pytest.raises(KeyError):
        service.grant_memory_access(space.id, "sess_missing", "read")


def test_service_resolve_session_memory_spaces(tmp_path: Path) -> None:
    service = _make_service(tmp_path)
    session = _make_session(service, tmp_path, memory_scope="agent")
    spaces = service.resolve_session_memory_spaces(session.id)
    kinds = {s.kind for s in spaces}
    # Owner agent + session spaces always exist, no grants needed.
    assert {"agent", "session"} <= kinds

    project = service.ensure_memory_space("project", "proj", display_name="P")
    service.grant_memory_access(project.id, session.id, "read")
    with_grant = service.resolve_session_memory_spaces(session.id)
    assert project.id in {s.id for s in with_grant}

    with pytest.raises(KeyError):
        service.resolve_session_memory_spaces("sess_missing")


def test_service_resolve_spaces_excludes_archived_and_revoked(tmp_path: Path) -> None:
    service = _make_service(tmp_path)
    session = _make_session(service, tmp_path)
    wg = service.ensure_memory_space("workgroup", "wg", display_name="WG")
    grant = service.grant_memory_access(wg.id, session.id, "read")
    assert wg.id in {s.id for s in service.resolve_session_memory_spaces(session.id)}

    service.revoke_memory_access(grant.id)
    assert wg.id not in {s.id for s in service.resolve_session_memory_spaces(session.id)}

    grant2 = service.grant_memory_access(wg.id, session.id, "read")
    service.repo.memory_spaces.archive(wg.id)
    # Archived spaces are still resolvable for read but policy blocks writes;
    # resolve only surfaces active spaces.
    assert wg.id not in {s.id for s in service.resolve_session_memory_spaces(session.id)}
    service.revoke_memory_access(grant2.id)


# ---------------------------------------------------------------------------
# SessionDeletion purge modes
# ---------------------------------------------------------------------------

def _seed_session_memory(service: AppService, session) -> tuple:
    own_space = service.ensure_memory_space(
        "session", session.id, display_name="会话空间", session_id=session.id,
    )
    own_entry = service.save_memory_entry(
        session.agent_id, own_space.id, path="MEMORY.md", title="s", content="session-only",
    )
    shared_space = service.ensure_memory_space("project", "shared-proj", display_name="共享")
    service.grant_memory_access(shared_space.id, session.id, "read,write")
    shared_entry = service.save_memory_entry(
        session.agent_id, shared_space.id, path="MEMORY.md", title="p", content="project memory",
    )
    return own_space, own_entry, shared_space, shared_entry


async def test_delete_session_keep_preserves_memory(tmp_path: Path) -> None:
    service = _make_service(tmp_path)
    session = _make_session(service, tmp_path)
    own_space, own_entry, shared_space, shared_entry = _seed_session_memory(service, session)

    await service.delete_session(session.id, memory_mode="keep")
    with pytest.raises(KeyError):
        service.repo.sessions.get(session.id)
    # Memory rows survive.
    assert service.repo.memory_entries.get(own_entry.id) is not None
    assert service.repo.memory_entries.get(shared_entry.id) is not None
    assert service.repo.memory_spaces.get(own_space.id) is not None
    assert service.repo.memory_grants.find(shared_space.id, session.id) is not None


async def test_delete_session_purge_session_only(tmp_path: Path) -> None:
    service = _make_service(tmp_path)
    session = _make_session(service, tmp_path)
    own_space, own_entry, shared_space, shared_entry = _seed_session_memory(service, session)

    await service.delete_session(session.id, memory_mode="purge_session_only")
    # Session's own entries and grants gone.
    assert service.repo.memory_entries.get(own_entry.id) is None
    assert service.repo.memory_grants.find(shared_space.id, session.id) is None
    # Shared project memory and the session space row itself are preserved.
    assert service.repo.memory_entries.get(shared_entry.id) is not None
    assert service.repo.memory_spaces.get(own_space.id) is not None
    assert service.repo.memory_spaces.get(shared_space.id) is not None


async def test_delete_session_purge_all_archives_space(tmp_path: Path) -> None:
    service = _make_service(tmp_path)
    session = _make_session(service, tmp_path)
    own_space, own_entry, shared_space, shared_entry = _seed_session_memory(service, session)

    await service.delete_session(session.id, memory_mode="purge_all")
    assert service.repo.memory_entries.get(own_entry.id) is None
    archived = service.repo.memory_spaces.get(own_space.id)
    assert archived is not None and archived.archived is True
    # Shared memory preserved.
    assert service.repo.memory_entries.get(shared_entry.id) is not None
    assert service.repo.memory_spaces.get(shared_space.id).archived is False


async def test_delete_session_rejects_unknown_mode(tmp_path: Path) -> None:
    service = _make_service(tmp_path)
    session = _make_session(service, tmp_path)
    with pytest.raises(ValueError):
        await service.delete_session(session.id, memory_mode="nuke")


async def test_deletion_service_unknown_session_raises(tmp_path: Path) -> None:
    service = _make_service(tmp_path)
    deletions = SessionDeletionService(service.repo, service.runtime)
    with pytest.raises(KeyError):
        await deletions.delete("sess_missing", memory_mode="keep")


# ---------------------------------------------------------------------------
# Harness gating: build_agent memory_enabled
# ---------------------------------------------------------------------------

def _deps(tmp_path: Path, *, memory_authorized: bool, memory_enabled: bool = True) -> SessionDeps:
    return SessionDeps(
        session_id="sess_test",
        agent_id="agent_test",
        workspace=tmp_path,
        permissions={"read": True, "write": False, "terminal": False, "browser": False},
        event_bus=None,  # type: ignore[arg-type]
        message_repo=None,  # type: ignore[arg-type]
        tool_call_repo=None,  # type: ignore[arg-type]
        event_repo=None,  # type: ignore[arg-type]
        runtime_root=tmp_path,
        memory_authorized=memory_authorized,
        memory_enabled=memory_enabled,
    )


def test_build_agent_without_memory_has_no_memory_tools(tmp_path: Path) -> None:
    deps = _deps(tmp_path, memory_authorized=False)
    agent = build_agent(
        model=None,  # type: ignore[arg-type]
        system_prompt="system",
        deps=deps,
        enabled_tool_names=set(),
    )
    toolset_names = set()
    for toolset in agent._function_toolset.tools:  # type: ignore[attr-defined]
        toolset_names.update(toolset.tools.keys())
    assert not any(name.startswith("memory") for name in toolset_names)


def test_build_agent_with_memory_registers_memory_tools(tmp_path: Path) -> None:
    deps = _deps(tmp_path, memory_authorized=True)
    agent = build_agent(
        model=None,  # type: ignore[arg-type]
        system_prompt="system",
        deps=deps,
        enabled_tool_names=set(),
    )
    toolset_names: set[str] = set()
    for toolset in agent._function_toolset.tools:  # type: ignore[attr-defined]
        toolset_names.update(toolset.tools.keys())
    assert "memory_read" in toolset_names
    assert "memory_write" in toolset_names


def test_session_deps_memory_flags_default_off() -> None:
    deps = SessionDeps(
        session_id="s", agent_id="a", workspace=None,
        permissions={}, event_bus=None, message_repo=None,  # type: ignore[arg-type]
        tool_call_repo=None, event_repo=None,  # type: ignore[arg-type]
        runtime_root=None,
    )
    assert deps.memory_authorized is False
    assert deps.memory_enabled is False
