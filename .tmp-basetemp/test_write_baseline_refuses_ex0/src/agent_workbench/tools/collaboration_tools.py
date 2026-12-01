from __future__ import annotations

import json
from typing import Any

from pydantic_ai import RunContext

from agent_workbench.tools.context import SessionDeps


def _json(data: dict[str, Any]) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


async def list_peers(ctx: RunContext[SessionDeps]) -> str:
    """List sessions this session is authorized to message in the current collaboration."""
    collab = ctx.deps.collaboration
    if collab is None:
        return _json({"status": "error", "peers": [], "error": "当前会话没有进行中的协作"})
    peers = [
        {"session_id": sid, "name": name}
        for sid, name in collab.allowed_targets.items()
        if sid != collab.self_session_id
    ]
    return _json({"status": "success", "peers": peers})


async def get_peer_status(ctx: RunContext[SessionDeps], target_session_id: str = "") -> str:
    """Read the latest status of peers authorized by the current collaboration.

    This is a read-only snapshot. It does not wait, poll, or wake the peer.
    """
    collab = ctx.deps.collaboration
    if collab is None:
        return _json({"status": "error", "peers": [], "error": "当前会话没有进行中的协作"})
    if ctx.deps.peer_signals is None:
        return _json({"status": "error", "peers": [], "error": "协作信号通道未就绪"})
    target = target_session_id.strip() or None
    peers = ctx.deps.peer_signals(target)
    if target and not peers:
        return _json({
            "status": "denied",
            "peers": [],
            "error": "目标会话不在当前协作的可见范围内",
        })
    return _json({"status": "success", "peers": peers})


async def send_message(ctx: RunContext[SessionDeps], target_session_id: str, content: str) -> str:
    """Send a message to an authorized peer session. The peer is woken automatically."""
    collab = ctx.deps.collaboration
    if collab is None:
        return _json({"status": "denied", "error": "当前会话没有进行中的协作"})
    if target_session_id not in collab.allowed_targets:
        return _json({"status": "denied", "error": "目标会话不在本次协作授权范围内"})
    if target_session_id == collab.self_session_id:
        return _json({"status": "denied", "error": "不能向自己发送协作消息"})
    if not content.strip():
        return _json({"status": "error", "error": "消息内容不能为空"})
    if collab.send is None:
        return _json({"status": "error", "error": "协作发送通道未就绪"})
    result = await collab.send(target_session_id, content)
    return _json(result)


async def finish_collaboration(ctx: RunContext[SessionDeps], reason: str = "") -> str:
    """End the current collaboration. Use this when the task is complete or cannot continue."""
    collab = ctx.deps.collaboration
    if collab is None:
        return _json({"status": "error", "error": "当前会话没有进行中的协作"})
    if collab.finish is None:
        return _json({"status": "error", "error": "协作结束通道未就绪"})
    result = await collab.finish(reason)
    return _json(result)
