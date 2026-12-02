"""Workspace 服务（V3.2）：默认工作区自动分配 + 工作区校验。

- 创建 Agent 时同事务语义内自动分配独立默认工作区
  ``<data_root>/workspaces/agents/<agent_id>``（G04：目录创建失败则 Agent 不落库）。
- direct chat 使用 Agent 默认工作区；task 会话工作区必填（服务端校验）。
- 不对用户已有目录自动 git init。
"""
from __future__ import annotations

import os
from pathlib import Path

from agent_workbench import config


def agent_default_workspace_path(agent_id: str) -> Path:
    """确定性默认工作区路径：重试幂等。"""
    return config.app_data_dir() / "workspaces" / "agents" / agent_id


def ensure_default_workspace(agent_id: str) -> Path:
    """创建 Agent 的默认工作区目录；失败抛错（调用方不得落库 Agent）。"""
    path = agent_default_workspace_path(agent_id)
    path.mkdir(parents=True, exist_ok=True)
    if not path.is_dir():
        raise RuntimeError(f"默认工作区创建失败：{path}")
    return path


def validate_workspace(workspace: str | None, *, required: bool = False) -> str | None:
    """校验工作区存在且可用；required=True 时缺失即抛错（G03）。"""
    resolved = (workspace or "").strip()
    if not resolved:
        if required:
            raise ValueError("任务会话必须绑定工作区")
        return None
    path = Path(resolved).expanduser()
    if not path.is_dir():
        raise ValueError(f"工作区不存在：{resolved}")
    return str(path)
