"""F1/F2 regression tests for the long-term memory Agent surface.

F1: the Agent must never receive a harness memory tool. Authorization-gated
context reaches the model only through `deps.memory_context` (service layer).
F2: completed turns are deterministically recorded into the session's own
space via the service-layer `record_turn_memory` provider; no grant is created,
and disabling `auto_record` stops the writes.

Real AppService + tmp_path + real SQLite; the model client is built but never
called (no upstream request is made).
"""

from __future__ import annotations

import pathlib
from pathlib import Path

import pytest

from agent_workbench.application.service import AppService
from agent_workbench.config import attachments_dir
from agent_workbench.domain.entities import ModelConfig
from agent_workbench.runtime.agent_builder import build_agent
from agent_workbench.tools.context import SessionDeps

MEMORY_TOOL_NAMES = {"read_memory", "search_memory", "write_memory", "delete_memory"}


def _make_service(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> AppService:
    monkeypatch.setenv("AGENT_WORKBENCH_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    return AppService.create()


def _api_model(service: AppService) -> ModelConfig:
    return service.save_model(
        ModelConfig("", "Test", "custom", "http://127.0.0.1:0/v1", "local"),
        api_key="local-test",
    )


def _collect_tool_names(agent) -> set[str]:
    names: set[str] = set()
    seen: set[int] = set()

    def walk(toolset: object) -> None:
        if id(toolset) in seen:
            return
        seen.add(id(toolset))
        tools = getattr(toolset, "tools", None)
        if isinstance(tools, dict):
            names.update(tools.keys())
        wrapped = getattr(toolset, "wrapped", None)
        if wrapped is not None:
            walk(wrapped)
        nested = getattr(toolset, "toolsets", None)
        if isinstance(nested, list):
            for child in nested:
                walk(child)

    for toolset in agent.toolsets:
        walk(toolset)
    for toolset in getattr(agent, "_cap_toolsets", []):
        walk(toolset)
    return names


def _deps(session, *, memory_context: str = "", authorized: bool = False, workspace=None) -> SessionDeps:
    return SessionDeps(
        session_id=session.id,
        session_name=session.name,
        workspace_root=Path(workspace) if workspace else None,
        permissions=dict(session.permissions),
        attachments_dir=attachments_dir(),
        memory_context=memory_context,
        memory_authorized=authorized,
    )


# -- F1: no memory tool is exposed to the Agent ------------------------------


@pytest.mark.asyncio
async def test_agent_exposes_no_memory_tools_unauthorized(tmp_path, monkeypatch):
    service = _make_service(tmp_path, monkeypatch)
    try:
        model = _api_model(service)
        session = service.create_session(
            name="S1", model_config_id=model.id, workspace_path=str(tmp_path),
        )
        agent = build_agent(
            session, model, "local-test", _deps(session, workspace=str(tmp_path)),
        )

        names = _collect_tool_names(agent)
        # Sanity: the collector really reaches capability toolsets.
        assert "read_file" in names
        assert MEMORY_TOOL_NAMES.isdisjoint(names)
    finally:
        await service.shutdown()


@pytest.mark.asyncio
async def test_agent_exposes_no_memory_tools_authorized(tmp_path, monkeypatch):
    service = _make_service(tmp_path, monkeypatch)
    try:
        model = _api_model(service)
        session = service.create_session(
            name="S2", model_config_id=model.id, workspace_path=str(tmp_path),
        )
        agent = build_agent(
            session, model, "local-test",
            _deps(session, memory_context="历史偏好：简洁回答", authorized=True, workspace=str(tmp_path)),
        )

        names = _collect_tool_names(agent)
        assert "read_file" in names
        assert MEMORY_TOOL_NAMES.isdisjoint(names)
    finally:
        await service.shutdown()


@pytest.mark.asyncio
async def test_memory_block_in_instructions_is_policy_gated(tmp_path, monkeypatch):
    service = _make_service(tmp_path, monkeypatch)
    try:
        model = _api_model(service)
        session = service.create_session(name="S3", model_config_id=model.id)

        unauthorized = build_agent(session, model, "local-test", _deps(session))
        unauthorized_text = str(getattr(unauthorized, "_instructions", ""))
        assert "<project-and-shared-memory>" not in unauthorized_text
        assert "历史偏好" not in unauthorized_text

        authorized = build_agent(
            session, model, "local-test",
            _deps(session, memory_context="历史偏好：简洁回答", authorized=True),
        )
        authorized_text = str(getattr(authorized, "_instructions", ""))
        assert "<project-and-shared-memory>" in authorized_text
        assert "历史偏好：简洁回答" in authorized_text
    finally:
        await service.shutdown()


@pytest.mark.asyncio
async def test_message_group_uses_chat_prompt_and_hides_verdict_tool(tmp_path, monkeypatch):
    service = _make_service(tmp_path, monkeypatch)
    try:
        model = _api_model(service)
        session = service.create_session(
            name="Chat member", model_config_id=model.id, workspace_path=str(tmp_path),
        )
        deps = _deps(session, workspace=str(tmp_path))
        deps.group_id = "grp_chat"
        deps.group_handoff = "message"

        agent = build_agent(session, model, "local-test", deps)
        instructions = str(getattr(agent, "_instructions", ""))
        names = _collect_tool_names(agent)

        assert "<group-chat-relay>" in instructions
        assert "不要检查 workspace/git/index" in instructions
        assert "<group-verdict>" not in instructions
        assert "report_verdict" not in names
    finally:
        await service.shutdown()


# -- F2: deterministic turn summary auto-record ------------------------------


@pytest.mark.asyncio
async def test_record_turn_writes_own_session_summary(tmp_path, monkeypatch):
    service = _make_service(tmp_path, monkeypatch)
    try:
        model = _api_model(service)
        session = service.create_session(name="S4", model_config_id=model.id)
        entry = await service.record_turn_memory(
            session_id=session.id, turn_id="turn-1",
            user_text="怎么打包这个 Python 项目？\n第二步忽略",
            assistant_text="用 pyinstaller 打包，先装依赖。",
            tool_names=["run_command", "git_status"],
        )

        assert entry is not None
        assert entry["kind"] == "turn_summary"
        assert entry["source"] == "auto"
        assert entry["contributed_session_id"] == session.id
        space = service.ensure_memory_space("session", owner_id=session.id)
        entries = service.list_memory_entries(space["id"])
        assert len(entries) == 1
        body = entries[0]["content"]
        assert "turn_id: turn-1" in body
        assert "怎么打包这个 Python 项目？" in body
        assert "pyinstaller" in body
        assert "run_command" in body and "git_status" in body

        logs = service.list_memory_access_log(session_id=session.id)
        assert any(log["action"] == "write" and log["source"] == "auto" for log in logs)
    finally:
        await service.shutdown()


@pytest.mark.asyncio
async def test_auto_record_disabled_writes_nothing(tmp_path, monkeypatch):
    service = _make_service(tmp_path, monkeypatch)
    try:
        model = _api_model(service)
        session = service.create_session(name="S5", model_config_id=model.id)
        service.update_memory_settings(auto_record=False)

        entry = await service.record_turn_memory(
            session_id=session.id, turn_id="turn-1",
            user_text="不会被记录的诉求", assistant_text="回复", tool_names=[],
        )
        assert entry is None
        space = service.ensure_memory_space("session", owner_id=session.id)
        assert service.list_memory_entries(space["id"]) == []
    finally:
        await service.shutdown()


@pytest.mark.asyncio
async def test_auto_recorded_entry_is_not_injected_without_grant(tmp_path, monkeypatch):
    service = _make_service(tmp_path, monkeypatch)
    try:
        model = _api_model(service)
        session = service.create_session(name="S6", model_config_id=model.id)
        await service.record_turn_memory(
            session_id=session.id, turn_id="turn-1",
            user_text="私人诉求", assistant_text="私人回复", tool_names=[],
        )

        # No grant is created by auto-record; injection must stay empty.
        context = await service.memory_context(session_id=session.id)
        assert context.strip() == ""
        assert service.list_memory_grants(session_id=session.id) == []
    finally:
        await service.shutdown()


@pytest.mark.asyncio
async def test_two_turns_produce_two_independent_entries(tmp_path, monkeypatch):
    service = _make_service(tmp_path, monkeypatch)
    try:
        model = _api_model(service)
        session = service.create_session(name="S7", model_config_id=model.id)
        first = await service.record_turn_memory(
            session_id=session.id, turn_id="turn-1",
            user_text="第一个问题", assistant_text="第一个回答", tool_names=[],
        )
        second = await service.record_turn_memory(
            session_id=session.id, turn_id="turn-2",
            user_text="第二个问题", assistant_text="第二个回答", tool_names=["write_file"],
        )

        assert first["id"] != second["id"]
        space = service.ensure_memory_space("session", owner_id=session.id)
        entries = service.list_memory_entries(space["id"])
        assert len(entries) == 2
        bodies = {e["content"] for e in entries}
        assert any("turn_id: turn-1" in body and "第一个回答" in body for body in bodies)
        assert any("turn_id: turn-2" in body and "第二个回答" in body for body in bodies)
    finally:
        await service.shutdown()
