"""V3.2 Workspace 服务：默认工作区自动分配（G04）+ 工作区校验（G03）。

app_data_dir 通过 monkeypatch 指向 tmp，避免污染真实数据目录。
"""
from __future__ import annotations

from pathlib import Path

import pytest

import agent_workbench.config as config
from agent_workbench.application.workspace_service import (
    agent_default_workspace_path,
    ensure_default_workspace,
    validate_workspace,
)


@pytest.fixture()
def data_root(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "app_data_dir", lambda: tmp_path)
    return tmp_path


def test_g04_default_workspace_auto_assigned(data_root):
    path = ensure_default_workspace("agent_x")
    assert path == agent_default_workspace_path("agent_x")
    assert path.is_dir()
    assert path == data_root / "workspaces" / "agents" / "agent_x"
    # 重试幂等。
    assert ensure_default_workspace("agent_x") == path


def test_g04_workspace_failure_prevents_agent_persistence(data_root, monkeypatch):
    """目录创建失败 → Agent 不落库：ensure 在 repo.create 前抛错。"""
    import agent_workbench.application.workspace_service as ws

    monkeypatch.setattr(Path, "mkdir", lambda self, *a, **k: (_ for _ in ()).throw(
        OSError("只读目录"),
    ))
    with pytest.raises(OSError):
        ws.ensure_default_workspace("agent_should_not_exist")
    assert not (data_root / "workspaces" / "agents" / "agent_should_not_exist").exists()


def test_g03_invalid_workspace_rejected():
    with pytest.raises(ValueError):
        validate_workspace("Z:/definitely/not/exist", required=True)
    assert validate_workspace(None, required=False) is None
