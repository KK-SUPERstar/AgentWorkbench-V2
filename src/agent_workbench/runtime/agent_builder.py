from __future__ import annotations

from pathlib import Path

from pydantic_ai import Agent
from pydantic_ai.capabilities import WindowsWorkspace
from pydantic_ai_harness import FileSystem, SummarizingCompaction, TieredCompaction, ClearToolResults

from agent_workbench.config import DEFAULT_MAX_READ_CHARS
from agent_workbench.domain.entities import ModelConfig, Session
from agent_workbench.providers.factory import build_model, model_settings
from agent_workbench.tools.collaboration_tools import (
    finish_collaboration,
    get_peer_status,
    list_peers,
    send_message,
)
from agent_workbench.tools.context import SessionDeps
from agent_workbench.tools.workspace_tools import apply_patch, git_status, run_command, write_file


def _read_tools() -> list[str]:
    return ["read_file", "list_files", "search_files"]


def _tool_allowed(session: Session, name: str) -> bool:
    policy = session.tool_policy or {}
    allowed = {str(item) for item in (policy.get("allow") or [])}
    denied = {str(item) for item in (policy.get("deny") or [])}
    if name in denied:
        return False
    return not allowed or name in allowed


def build_agent(
    session: Session,
    model_config: ModelConfig,
    api_key: str,
    deps: SessionDeps,
) -> Agent[SessionDeps, str]:
    model = build_model(model_config, api_key)
    capabilities = []
    tools = []

    workspace = Path(session.workspace_path).expanduser() if session.workspace_path else None
    if workspace is not None:
        capabilities.append(WindowsWorkspace(str(workspace)))
        file_tools = [name for name in _read_tools() if _tool_allowed(session, name)]
        if file_tools:
            capabilities.append(
                FileSystem(
                    root_dir=str(workspace),
                    tools=file_tools,
                    max_read_chars=DEFAULT_MAX_READ_CHARS,
                    max_read_lines=2000,
                    max_list_results=500,
                    max_search_results=200,
                )
            )

    # Reuse the official compaction stack: cheap tool-result clearing first,
    # then an LLM summary only when the history is still near the window.
    capabilities.append(
        TieredCompaction(
            tiers=[
                ClearToolResults(keep_pairs=3),
                SummarizingCompaction(keep_messages=12, preserve_first_user_message=True),
            ],
            target_fraction=0.75,
            context_window=max(8_000, int(model_config.context_limit)),
        )
    )

    # F1: the harness Memory capability is deliberately NOT mounted. Its
    # built-in read/search/write/delete tools are independent of the
    # `inject_memory` switch, so mounting it would let an unauthorized Agent
    # read or erase memory directly. Authorization-gated context reaches the
    # model only through `deps.memory_context` (service layer, policy-decided);
    # no memory tool is ever exposed to the Agent.

    if workspace is not None and session.permissions.get("read", True) and _tool_allowed(session, "git_status"):
        tools.append(git_status)
    if workspace is not None and session.permissions.get("terminal", False) and _tool_allowed(session, "run_command"):
        tools.append(run_command)
    if workspace is not None and session.permissions.get("write", False):
        if _tool_allowed(session, "write_file"):
            tools.append(write_file)
        if _tool_allowed(session, "apply_patch"):
            tools.append(apply_patch)

    if deps.collaboration is not None and deps.collaboration.mode == "active":
        collaboration_tools = [
            (list_peers, "list_peers"),
            (get_peer_status, "get_peer_status"),
            (send_message, "send_message"),
            (finish_collaboration, "finish_collaboration"),
        ]
        tools.extend(tool for tool, name in collaboration_tools if _tool_allowed(session, name))

    permission_text = ", ".join(k for k, v in session.permissions.items() if v) or "无"
    workspace_text = str(workspace) if workspace else "（未设置工作目录，仅聊天）"
    no_workspace_note = ""
    if workspace is None and (session.permissions.get("write") or session.permissions.get("terminal")):
        no_workspace_note = (
            "\nFile tools are unavailable: the user must first choose a project folder; "
            "do not attempt file or command operations."
        )
    instructions = (
        "You are a session in AgentWorkbench, a Windows 11 desktop multi-session agent workbench.\n"
        f"Session: {session.name}. Workspace: {workspace_text}. Enabled permissions: {permission_text}.\n"
        "Use the provided tools for real work. Never claim a file operation, command, or message succeeded "
        "unless a tool result confirms it. If a tool is denied, explain the permission boundary instead of "
        "trying to bypass it. Keep answers concise unless the user asks for detail.\n"
    ) + no_workspace_note
    if deps.collaboration is not None:
        c = deps.collaboration
        instructions += (
            f"\nYou are in a collaboration with session '{c.peer_name}' ({c.peer_session_id}). "
            "Use list_peers to see authorized targets, get_peer_status for a read-only status "
            "snapshot when you need to know whether a peer is running or finished, send_message "
            "to hand work to a peer, and finish_collaboration when the task is complete. "
            "Do not poll get_peer_status in a loop. Only those targets are authorized. "
            "Do not invent messages or claim a peer replied.\n"
        )
    if deps.memory_context.strip():
        instructions += (
            "\n<project-and-shared-memory>\n"
            f"{deps.memory_context.strip()}\n"
            "</project-and-shared-memory>\n"
            "This block is durable project/task context from previous sessions. "
            "Use it as background; current tool results and user instructions take precedence.\n"
        )
    if session.system_prompt.strip():
        instructions += "\nSession-specific instructions:\n" + session.system_prompt.strip() + "\n"

    return Agent(
        model,
        deps_type=SessionDeps,
        capabilities=capabilities,
        tools=tools,
        instructions=instructions,
        model_settings=model_settings(model_config),
    )
