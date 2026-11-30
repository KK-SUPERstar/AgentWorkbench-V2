"""Memory M0 authorization policy tests.

Real AppService + tmp_path + real SQLite. Mocked only external I/O: no model
call, no subprocess, no browser. Covers default-deny, grant modes, revocation,
space isolation, injection priority, auto-record without read right,
cross-model persistence, tool-layer isolation and migration idempotency.
"""

from __future__ import annotations

import pathlib

import pytest

from agent_workbench.application.service import AppService
from agent_workbench.domain.entities import ModelConfig
from agent_workbench.storage.database import Database
from agent_workbench.storage.migrations import apply_migrations, current_version
from agent_workbench.utils.ids import new_id


def _make_service(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> AppService:
    monkeypatch.setenv("AGENT_WORKBENCH_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    return AppService.create()


def _api_model(service: AppService) -> ModelConfig:
    return service.save_model(
        ModelConfig("", "Test", "custom", "http://127.0.0.1:0/v1", "local"),
        api_key="local-test",
    )


def _seed_entry(service: AppService, space_id: str, title: str, content: str) -> dict:
    """Insert an entry directly (bypassing policy) to seed a shared space."""
    return service.repo.memory.entries.create({
        "id": new_id("ment"),
        "space_id": space_id,
        "kind": "note",
        "title": title,
        "content": content,
        "source": "user",
        "contributed_session_id": None,
        "content_hash": None,
        "lineage_id": None,
    })


# 1. 默认拒绝 -----------------------------------------------------------------
@pytest.mark.asyncio
async def test_default_denied_empty_context_and_audit(tmp_path, monkeypatch):
    service = _make_service(tmp_path, monkeypatch)
    try:
        model = _api_model(service)
        session = service.create_session(name="S1", model_config_id=model.id)
        project = service.ensure_memory_space("project")
        _seed_entry(service, project["id"], "项目约定", "项目里的历史约定")

        context = await service.memory_context(session_id=session.id)
        assert context.strip() == ""
        denied = service.list_memory_access_log(session_id=session.id, action="denied")
        assert denied, "拒绝判定必须写审计"
    finally:
        await service.shutdown()


# 2. 授权后注入 ---------------------------------------------------------------
@pytest.mark.asyncio
async def test_grant_then_inject(tmp_path, monkeypatch):
    service = _make_service(tmp_path, monkeypatch)
    try:
        model = _api_model(service)
        session = service.create_session(name="S1", model_config_id=model.id)
        project = service.ensure_memory_space("project")
        _seed_entry(service, project["id"], "项目约定", "Python 3.12 约定")

        service.grant_memory_access(session.id, project["id"], "read", "persistent")
        context = await service.memory_context(session_id=session.id)
        assert "Python 3.12 约定" in context
        assert any(log["action"] == "inject" for log in
                   service.list_memory_access_log(session_id=session.id, space_id=project["id"]))
    finally:
        await service.shutdown()


# 3. 单次授权一次后消费 -------------------------------------------------------
@pytest.mark.asyncio
async def test_once_grant_consumed_after_one_inject(tmp_path, monkeypatch):
    service = _make_service(tmp_path, monkeypatch)
    try:
        model = _api_model(service)
        session = service.create_session(name="S1", model_config_id=model.id)
        project = service.ensure_memory_space("project")
        _seed_entry(service, project["id"], "条目", "单次可见内容")

        service.grant_memory_access(session.id, project["id"], "read", "once")
        first = await service.memory_context(session_id=session.id)
        assert "单次可见内容" in first

        second = await service.memory_context(session_id=session.id)
        assert second.strip() == ""
        grant = service.list_memory_grants(session_id=session.id, include_revoked=True)[0]
        assert grant["revoked_at"] is not None
        assert grant["consumed_at"] is not None
    finally:
        await service.shutdown()


# 4. 限时授权过期后拒绝 -------------------------------------------------------
@pytest.mark.asyncio
async def test_timed_grant_expired_denied(tmp_path, monkeypatch):
    service = _make_service(tmp_path, monkeypatch)
    try:
        model = _api_model(service)
        session = service.create_session(name="S1", model_config_id=model.id)
        project = service.ensure_memory_space("project")
        _seed_entry(service, project["id"], "条目", "限时可见内容")

        service.grant_memory_access(session.id, project["id"], "read", "timed", ttl_seconds=1)
        # Force expiry in the past without waiting in real time.
        service.repo.db.execute(
            "UPDATE memory_grants SET expires_at=? WHERE session_id=? AND space_id=?",
            ("2000-01-01T00:00:00.000+00:00", session.id, project["id"]),
        )
        context = await service.memory_context(session_id=session.id)
        assert context.strip() == ""
    finally:
        await service.shutdown()


# 5. 撤销即阻 -----------------------------------------------------------------
@pytest.mark.asyncio
async def test_revoke_blocks_immediately(tmp_path, monkeypatch):
    service = _make_service(tmp_path, monkeypatch)
    try:
        model = _api_model(service)
        session = service.create_session(name="S1", model_config_id=model.id)
        project = service.ensure_memory_space("project")
        _seed_entry(service, project["id"], "条目", "撤销前可见")

        service.grant_memory_access(session.id, project["id"], "read", "persistent")
        service.revoke_memory_access(session_id=session.id, space_id=project["id"])
        context = await service.memory_context(session_id=session.id)
        assert context.strip() == ""
    finally:
        await service.shutdown()


# 6. 空间隔离：A 工作组授权不覆盖 B 工作组 -----------------------------------
@pytest.mark.asyncio
async def test_space_isolation(tmp_path, monkeypatch):
    service = _make_service(tmp_path, monkeypatch)
    try:
        model = _api_model(service)
        session = service.create_session(name="S1", model_config_id=model.id)
        wg_a = service.ensure_memory_space("workgroup", owner_id="wg-a")
        wg_b = service.ensure_memory_space("workgroup", owner_id="wg-b")
        _seed_entry(service, wg_a["id"], "A", "属于 A 工作组")
        _seed_entry(service, wg_b["id"], "B", "属于 B 工作组")

        service.add_workgroup_member(wg_a["id"], session.id)
        service.add_workgroup_member(wg_b["id"], session.id)
        service.grant_memory_access(session.id, wg_a["id"], "read", "persistent")
        context = await service.memory_context(session_id=session.id)
        assert "属于 A 工作组" in context
        assert "属于 B 工作组" not in context
    finally:
        await service.shutdown()


# 7. 注入优先级：工作组 > 项目 > 会话 ----------------------------------------
@pytest.mark.asyncio
async def test_inject_priority_order(tmp_path, monkeypatch):
    service = _make_service(tmp_path, monkeypatch)
    try:
        model = _api_model(service)
        session = service.create_session(name="S1", model_config_id=model.id)
        project = service.ensure_memory_space("project")
        workgroup = service.ensure_memory_space("workgroup", owner_id="wg-1")
        session_space = service.ensure_memory_space("session", owner_id=session.id)
        _seed_entry(service, workgroup["id"], "WG", "工作组内容")
        _seed_entry(service, project["id"], "PRJ", "项目内容")
        _seed_entry(service, session_space["id"], "SES", "会话内容")

        service.add_workgroup_member(workgroup["id"], session.id)
        for space in (workgroup, project, session_space):
            service.grant_memory_access(session.id, space["id"], "read", "persistent")

        context = await service.memory_context(session_id=session.id)
        assert context.index("工作组内容") < context.index("项目内容") < context.index("会话内容")
    finally:
        await service.shutdown()


# 8. 自动记录不自动获得读取权 -------------------------------------------------
@pytest.mark.asyncio
async def test_auto_record_does_not_grant_read(tmp_path, monkeypatch):
    service = _make_service(tmp_path, monkeypatch)
    try:
        model = _api_model(service)
        session = service.create_session(name="S1", model_config_id=model.id)
        session_space = service.ensure_memory_space("session", owner_id=session.id)

        entry = await service.upsert_memory_entry(
            session_space["id"], "自动记录", "刚记下的自动内容",
            source="auto", contributed_session_id=session.id,
        )
        assert entry["id"]
        context = await service.memory_context(session_id=session.id)
        assert context.strip() == ""
    finally:
        await service.shutdown()


# 9. 跨模型：换模型后记忆与授权仍有效 ----------------------------------------
@pytest.mark.asyncio
async def test_memory_survives_model_switch(tmp_path, monkeypatch):
    service = _make_service(tmp_path, monkeypatch)
    try:
        model_a = _api_model(service)
        session = service.create_session(name="S1", model_config_id=model_a.id)
        project = service.ensure_memory_space("project")
        _seed_entry(service, project["id"], "条目", "跨模型保留的内容")
        service.grant_memory_access(session.id, project["id"], "read", "persistent")

        model_b = service.save_model(
            ModelConfig("", "Test B", "custom", "http://127.0.0.1:0/v2", "local-b"),
            api_key="local-test",
        )
        session.model_config_id = model_b.id
        service.update_session(session)

        context = await service.memory_context(session_id=session.id)
        assert "跨模型保留的内容" in context
        grants = service.list_memory_grants(session_id=session.id)
        assert grants and grants[0]["space_id"] == project["id"]
    finally:
        await service.shutdown()


# 14. 工具层不暴露记忆库路径 --------------------------------------------------
def test_tool_layer_exposes_no_memory_paths(tmp_path, monkeypatch):
    tools_dir = pathlib.Path(__file__).resolve().parents[1] / "src" / "agent_workbench" / "tools"
    forbidden = ("memory.db", "memory_dir", "memory_entries", "memory_grants", "memory_spaces")
    for file in tools_dir.glob("*.py"):
        text = file.read_text(encoding="utf-8")
        for token in forbidden:
            assert token not in text, f"工具层暴露记忆库标识：{file.name} -> {token}"


# 15. 迁移幂等，版本为当前最高 ----------------------------------------------
def test_migration_idempotent_and_version_10(tmp_path):
    from agent_workbench.storage.migrations import MIGRATIONS

    expected = max(version for version, _ in MIGRATIONS)
    db = Database(tmp_path / "idempotent.db")
    apply_migrations(db)
    assert current_version(db) == expected
    apply_migrations(db)
    assert current_version(db) == expected
