"""Workspace binding lifecycle: empty / switchable / removable, on-demand authorization.

Covers the backend half of "choose the project workspace lazily". UI wiring is a
later stage; these tests drive the real AppService + SQLite, mocking only external
I/O (no real model call, no real subprocess/browser).
"""

from __future__ import annotations

import asyncio
import json
import os
from types import SimpleNamespace

import pytest

from agent_workbench.adapters.codex_native import CodexNativeAdapter, CodexThreadStore
from agent_workbench.application.service import AppService
from agent_workbench.domain.entities import ModelConfig
from agent_workbench.tools.context import SessionDeps
from agent_workbench.tools.workspace_tools import (
    _resolve_inside,
    apply_patch,
    git_status,
    run_command,
    write_file,
)


def _make_service(tmp_path, monkeypatch) -> AppService:
    monkeypatch.setenv("AGENT_WORKBENCH_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    return AppService.create()


def _api_model(service: AppService) -> ModelConfig:
    return service.save_model(
        ModelConfig("", "Test", "custom", "http://127.0.0.1:0/v1", "local"),
        api_key="local-test",
    )


# 1. 无工作区创建 API 会话成功 -------------------------------------------------
@pytest.mark.asyncio
async def test_api_session_without_workspace_creates_cleanly(tmp_path, monkeypatch):
    service = _make_service(tmp_path, monkeypatch)
    try:
        model = _api_model(service)
        session = service.create_session(name="纯聊天", model_config_id=model.id)
        assert session.workspace_path is None
        assert session.status == "idle"
        assert session.permissions["read"] is True
        assert session.permissions["write"] is False
        assert session.permissions["terminal"] is False
        loaded = service.get_session(session.id)
        assert loaded is not None and loaded.workspace_path is None
    finally:
        await service.shutdown()


# 2. 无工作区创建 codex/web 会话成功并标注能力边界 ------------------------------
@pytest.mark.asyncio
async def test_codex_and_web_sessions_without_workspace_are_marked_degraded(tmp_path, monkeypatch):
    service = _make_service(tmp_path, monkeypatch)
    try:
        codex = service.create_session(name="Codex 降级", adapter_type="codex")
        assert codex.workspace_path is None
        assert codex.session_overrides.get("workspace_required") is True

        account = service.create_web_account(label="本地账号", url="http://127.0.0.1:8080")
        web = service.create_session(
            name="Web 降级", adapter_type="web_playwright", web_account_id=account.id,
        )
        assert web.workspace_path is None
        assert web.session_overrides.get("workspace_required") is True
    finally:
        await service.shutdown()


# 3. 设置工作区：解析为绝对路径并创建目录 ---------------------------------------
@pytest.mark.asyncio
async def test_set_workspace_resolves_path_and_creates_dir(tmp_path, monkeypatch):
    service = _make_service(tmp_path, monkeypatch)
    try:
        model = _api_model(service)
        session = service.create_session(name="会话", model_config_id=model.id)
        target = tmp_path / "proj"
        updated = service.set_session_workspace(session.id, str(target))
        assert updated.workspace_path == str(target.resolve())
        assert target.is_dir()
    finally:
        await service.shutdown()


# 4. 运行中切换工作目录被拒（繁忙） --------------------------------------------
@pytest.mark.parametrize("busy_status", ["running", "queued", "tool"])
@pytest.mark.asyncio
async def test_busy_session_rejects_workspace_switch(tmp_path, monkeypatch, busy_status):
    service = _make_service(tmp_path, monkeypatch)
    try:
        model = _api_model(service)
        session = service.create_session(name="会话", model_config_id=model.id)
        service.repo.sessions.set_status(session.id, busy_status)
        with pytest.raises(ValueError, match="会话繁忙"):
            service.set_session_workspace(session.id, str(tmp_path / "other"))
        # 原工作区未被改动
        assert service.get_session(session.id).workspace_path is None
    finally:
        await service.shutdown()


# 5. 切换到新目录后 write/terminal 授权被撤销 ----------------------------------
@pytest.mark.asyncio
async def test_switching_workspace_revokes_write_and_terminal(tmp_path, monkeypatch):
    service = _make_service(tmp_path, monkeypatch)
    try:
        model = _api_model(service)
        first = tmp_path / "dir-a"
        session = service.create_session(
            name="会话", model_config_id=model.id, workspace_path=str(first),
        )
        service.authorize_session_permission(session.id, "write")
        service.authorize_session_permission(session.id, "terminal")

        grants_before = {g["permission"]: g for g in service.session_permission_grants(session.id)}
        assert grants_before["write"]["revoked_at"] is None
        assert grants_before["terminal"]["revoked_at"] is None

        events: list = []
        service.event_bus.subscribe(lambda e: events.append(e))
        second = tmp_path / "dir-b"
        updated = service.set_session_workspace(session.id, str(second))

        assert updated.workspace_path == str(second.resolve())
        assert updated.permissions["write"] is False
        assert updated.permissions["terminal"] is False
        grants_after = {g["permission"]: g for g in service.session_permission_grants(session.id)}
        assert grants_after["write"]["revoked_at"] is not None
        assert grants_after["terminal"]["revoked_at"] is not None

        change = next(e for e in events if e.kind == "session_workspace_changed")
        assert set(change.data["revoked"]) == {"write", "terminal"}
        assert change.data["previous"] == str(first.resolve())
    finally:
        await service.shutdown()


# 6. 移除工作区后 write/terminal 关闭，DB 中 workspace_path 为 NULL --------------
@pytest.mark.asyncio
async def test_removing_workspace_clears_permissions_and_nulls_db(tmp_path, monkeypatch):
    service = _make_service(tmp_path, monkeypatch)
    try:
        model = _api_model(service)
        workspace = tmp_path / "proj"
        session = service.create_session(
            name="会话", model_config_id=model.id, workspace_path=str(workspace),
        )
        service.authorize_session_permission(session.id, "write")
        assert service.get_session(session.id).permissions["write"] is True

        updated = service.set_session_workspace(session.id, None)
        assert updated.workspace_path is None
        assert updated.permissions["write"] is False
        assert updated.permissions["terminal"] is False

        db_value = service.repo.db.scalar(
            "SELECT workspace_path FROM sessions WHERE id=?", (session.id,)
        )
        assert db_value is None
        grants = {g["permission"]: g for g in service.session_permission_grants(session.id)}
        assert grants["write"]["revoked_at"] is not None
    finally:
        await service.shutdown()


# 7. 无工作区授权 write/terminal 报错；有工作区授权落表 -------------------------
@pytest.mark.asyncio
async def test_authorize_permission_requires_workspace_for_write_terminal(tmp_path, monkeypatch):
    service = _make_service(tmp_path, monkeypatch)
    try:
        model = _api_model(service)
        session = service.create_session(name="会话", model_config_id=model.id)

        with pytest.raises(ValueError, match="请先选择项目工作区"):
            service.authorize_session_permission(session.id, "write")
        with pytest.raises(ValueError, match="请先选择项目工作区"):
            service.authorize_session_permission(session.id, "terminal")
        # 无目录 + 写/终端 的创建组合仍然拒绝（带提权标记以越过权限提升闸门，
        # 直接验证工作目录校验）
        with pytest.raises(ValueError, match="工作目录"):
            service.create_session(
                name="越权", model_config_id=model.id,
                permissions={"write": True}, allow_permission_elevation=True,
            )

        workspace = tmp_path / "proj"
        service.set_session_workspace(session.id, str(workspace))
        granted = service.authorize_session_permission(session.id, "write")
        assert granted.permissions["write"] is True
        grant = next(g for g in service.session_permission_grants(session.id) if g["permission"] == "write")
        assert grant["revoked_at"] is None
    finally:
        await service.shutdown()


# 8. 重启后工作区与授权状态正确恢复 ---------------------------------------------
@pytest.mark.asyncio
async def test_workspace_and_grants_survive_restart(tmp_path, monkeypatch):
    service = _make_service(tmp_path, monkeypatch)
    try:
        model = _api_model(service)
        workspace = tmp_path / "proj"
        session = service.create_session(
            name="会话", model_config_id=model.id, workspace_path=str(workspace),
        )
        service.authorize_session_permission(session.id, "write")
        sid = session.id
        expected_workspace = str(workspace.resolve())
    finally:
        await service.shutdown()

    reopened = _make_service(tmp_path, monkeypatch)
    try:
        loaded = reopened.get_session(sid)
        assert loaded is not None
        assert loaded.workspace_path == expected_workspace
        assert loaded.permissions["write"] is True
        grant = next(
            g for g in reopened.session_permission_grants(sid) if g["permission"] == "write"
        )
        assert grant["revoked_at"] is None
    finally:
        await reopened.shutdown()


# 9. 路径逃逸防护：绝对路径 / `..` / 符号链接 ------------------------------------
def test_resolve_inside_blocks_absolute_parent_and_symlink_escape(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("secret", encoding="utf-8")

    with pytest.raises(ValueError, match="不在授权工作区"):
        _resolve_inside(root, str(outside))
    with pytest.raises(ValueError, match="不在授权工作区"):
        _resolve_inside(root, "../outside.txt")

    link = root / "link.txt"
    try:
        os.symlink(str(outside), str(link))
    except OSError as exc:  # Windows 无开发者模式/管理员权限时跳过
        pytest.skip(f"symlink 创建被系统拒绝：{exc}")
    with pytest.raises(ValueError, match="不在授权工作区"):
        _resolve_inside(root, "link.txt")


# 10. 无工作区时文件/命令工具返回 NO_WORKSPACE denied ----------------------------
def test_tools_denied_without_workspace(tmp_path):
    deps = SessionDeps(
        session_id="s1",
        session_name="会话",
        workspace_root=None,
        permissions={"read": True, "write": True, "terminal": True},
        attachments_dir=tmp_path,
    )
    ctx = SimpleNamespace(deps=deps)

    write_result = json.loads(asyncio.run(write_file(ctx, "a.txt", "hello")))
    assert write_result["status"] == "denied"
    assert "NO_WORKSPACE" in write_result["error"]

    patch_result = json.loads(asyncio.run(apply_patch(ctx, "a.txt", "--- /dev/null\n+++ a.txt\n@@ -0,0 +1 @@\n+x\n")))
    assert patch_result["status"] == "denied"
    assert "NO_WORKSPACE" in patch_result["error"]

    command_result = json.loads(asyncio.run(run_command(ctx, "echo hi")))
    assert command_result["status"] == "denied"
    assert "NO_WORKSPACE" in command_result["error"]

    git_result = json.loads(asyncio.run(git_status(ctx)))
    assert git_result["status"] == "denied"
    assert "NO_WORKSPACE" in git_result["error"]


# 11. worker 对缺工作区的 denied 结果发 workspace_required 事件 -------------------
@pytest.mark.asyncio
async def test_worker_emits_workspace_required_event(tmp_path, monkeypatch):
    service = _make_service(tmp_path, monkeypatch)
    try:
        model = _api_model(service)
        session = service.create_session(name="会话", model_config_id=model.id)
        worker = service.runtime.ensure_worker(session.id)

        events: list = []
        service.event_bus.subscribe(lambda e: events.append(e))

        turn = SimpleNamespace(id="turn-1", task_id=None)
        payload = {
            "status": "denied",
            "tool": "write_file",
            "error": "NO_WORKSPACE: 尚未选择项目工作区，无法访问文件或执行命令",
        }
        worker._on_tool_result(
            turn,
            {"call_id": "c1", "tool_name": "write_file", "content": json.dumps(payload)},
        )

        required = next(e for e in events if e.kind == "workspace_required")
        assert required.session_id == session.id
        assert required.data["tool_name"] == "write_file"
        assert "NO_WORKSPACE" in required.data["reason"]
    finally:
        await service.shutdown()


# 附加：Codex 适配器无工作区时不拉起子进程，直接失败 ----------------------------
@pytest.mark.asyncio
async def test_codex_adapter_fails_without_workspace():
    session = SimpleNamespace(
        id="sess-codex", workspace_path=None,
        permissions={"read": True, "write": False, "terminal": False},
        adapter_type="codex",
    )
    adapter = CodexNativeAdapter(
        session=session, thread_store=CodexThreadStore.__new__(CodexThreadStore),
    )
    events: list = []
    adapter.set_event_handler(lambda e: events.append(e))

    await adapter.send_message("hello")
    await adapter.wait_for_completion()

    assert await adapter.get_status() == "failed"
    assert any(
        e.kind == "error" and "未选择项目工作区" in e.data.get("message", "")
        for e in events
    )
