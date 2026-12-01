from __future__ import annotations

import asyncio
import inspect
import sys
from types import SimpleNamespace

import pytest

from agent_workbench.tools.registry import ToolRegistry, ToolSpec, default_registry


def _session(**permissions):
    base = {"read": True, "write": False, "terminal": False}
    base.update(permissions)
    return SimpleNamespace(permissions=base, tool_policy={})


def test_default_registry_names_are_unique_and_described():
    registry = default_registry()
    names = registry.names()
    assert len(names) == len(set(names))
    assert {"git_status", "run_command", "write_file", "apply_patch"} <= set(names)
    assert {"search_code", "read_symbol", "index_status"} <= set(names)
    described = {item["name"]: item for item in registry.describe()}
    assert described["run_command"]["permission"] == "terminal"
    assert described["write_file"]["side_effect"] is True
    assert described["search_code"]["capability"] == "file_intelligence"


def test_registry_respects_permissions_and_workspace(tmp_path):
    registry = default_registry()

    empty = registry.for_session(
        session=_session(write=True, terminal=True), workspace=None, collaboration_mode=None
    )
    assert empty == []

    read_only = registry.for_session(
        session=_session(), workspace=tmp_path, collaboration_mode=None
    )
    names = {spec.name for spec in read_only}
    assert "git_status" in names
    assert "search_code" in names
    assert "run_command" not in names
    assert "write_file" not in names

    full = registry.for_session(
        session=_session(write=True, terminal=True), workspace=tmp_path, collaboration_mode=None
    )
    full_names = {spec.name for spec in full}
    assert {"run_command", "write_file", "apply_patch"} <= full_names


def test_registry_gates_collaboration_tools_by_mode(tmp_path):
    registry = default_registry()
    relay = registry.for_session(
        session=_session(), workspace=tmp_path, collaboration_mode="relay"
    )
    assert "send_message" not in {spec.name for spec in relay}

    active = registry.for_session(
        session=_session(), workspace=tmp_path, collaboration_mode="active"
    )
    assert {"list_peers", "get_peer_status", "send_message", "finish_collaboration"} <= {
        spec.name for spec in active
    }


def test_registry_honours_tool_policy_allow_and_deny(tmp_path):
    registry = default_registry()
    deny = SimpleNamespace(permissions={"read": True}, tool_policy={"deny": ["read_symbol"]})
    names = {spec.name for spec in registry.for_session(session=deny, workspace=tmp_path, collaboration_mode=None)}
    assert "read_symbol" not in names and "search_code" in names

    allow = SimpleNamespace(permissions={"read": True}, tool_policy={"allow": ["git_status"]})
    names = {spec.name for spec in registry.for_session(session=allow, workspace=tmp_path, collaboration_mode=None)}
    assert names == {"git_status"}


def test_wrapped_tool_keeps_signature_and_name():
    async def sample(ctx, path: str, content: str = "") -> str:
        """Sample tool."""
        return path + content

    registry = ToolRegistry()
    spec = registry.register(ToolSpec(name="sample", func=sample, timeout_s=5.0))
    wrapped = registry.callable_for(spec.name)
    assert wrapped.__name__ == "sample"
    assert inspect.signature(wrapped) == inspect.signature(sample)
    assert (wrapped.__doc__ or "").startswith("Sample tool")


def test_wrapped_tool_enforces_timeout():
    async def slow(ctx) -> str:
        await asyncio.sleep(0.2)
        return "late"

    registry = ToolRegistry()
    registry.register(ToolSpec(name="slow", func=slow, timeout_s=0.02))
    with pytest.raises(asyncio.TimeoutError):
        asyncio.run(registry.callable_for("slow")(None))


def test_duplicate_registration_is_rejected():
    async def tool(ctx) -> str:
        return "x"

    registry = ToolRegistry()
    registry.register(ToolSpec(name="dup", func=tool))
    with pytest.raises(ValueError):
        registry.register(ToolSpec(name="dup", func=tool))


def test_default_registry_registers_git_diff_as_read_only(tmp_path):
    registry = default_registry()
    described = {item["name"]: item for item in registry.describe()}
    assert described["git_diff"]["permission"] == "read"
    assert described["git_diff"]["side_effect"] is False
    assert described["git_diff"]["capability"] == "git"

    names = {spec.name for spec in registry.for_session(session=_session(), workspace=tmp_path, collaboration_mode=None)}
    assert "git_diff" in names


def test_default_registry_declares_sources_with_honest_boundaries():
    registry = default_registry()
    sources = {source.name: source for source in registry.sources()}
    assert set(sources) == {"mcp:agent-workbench", "skills"}

    mcp = sources["mcp:agent-workbench"]
    assert mcp.kind == "mcp" and mcp.executable is True and mcp.transport == "stdio"
    assert "max_bytes" in mcp.note  # same name, different contract from local read_file

    skills = sources["skills"]
    assert skills.executable is False
    assert "Skills 运行时" in skills.boundary


def test_non_executable_spec_is_never_exposed(tmp_path):
    async def ghost(ctx) -> str:
        return "never"

    registry = ToolRegistry()
    registry.register(ToolSpec(name="ghost", func=ghost, executable=False))
    exposed = registry.for_session(session=_session(), workspace=tmp_path, collaboration_mode=None)
    assert "ghost" not in {spec.name for spec in exposed}
    assert "ghost" in registry.names()  # still discoverable for the capability matrix


def test_duplicate_source_is_rejected():
    from agent_workbench.tools.registry import ToolSource

    registry = ToolRegistry()
    registry.register_source(ToolSource(name="s", kind="skills", executable=False))
    with pytest.raises(ValueError):
        registry.register_source(ToolSource(name="s", kind="skills", executable=False))


@pytest.mark.skipif(sys.platform != "win32", reason="WindowsWorkspace capability is Windows-only")
def test_agent_builder_assembles_index_tool_from_registry(tmp_path, monkeypatch):
    from pydantic_ai.models.test import TestModel

    import agent_workbench.runtime.agent_builder as builder
    from agent_workbench.domain.entities import ModelConfig, Session
    from agent_workbench.tools.context import SessionDeps

    (tmp_path / "a.py").write_text("def hi():\n    return 1\n", encoding="utf-8")
    monkeypatch.setattr(builder, "build_model", lambda *a, **k: TestModel(call_tools=["index_status"]))
    session = Session(
        id="s1", name="t", model_config_id="m", model_snapshot={},
        workspace_path=str(tmp_path), permissions={"read": True},
    )
    model_config = ModelConfig(
        id="m", display_name="t", provider="openai", base_url="", model_id="x", context_limit=8000,
    )
    deps = SessionDeps(
        session_id="s1", session_name="t", workspace_root=tmp_path,
        permissions={"read": True}, attachments_dir=tmp_path,
    )
    agent = builder.build_agent(session, model_config, "k", deps)
    result = asyncio.run(agent.run("index please", deps=deps))
    payload = str(result.output)
    assert "index_status" in payload
    assert "files" in payload

