"""H1.1 Execution Control Plane：步数上限软拦截 + 检查点暂停 + 恢复。

- step_limit 不再判轮次失败：GuardDecision.fatal=False（软拦截）。
- pause_for_control：Task → paused + progress.control_status=paused_budget，
  检查点与 execution.checkpoint.created / execution.paused_budget 事件落库。
- resume_task：清控制状态 + execution.resumed；原 Task ID 不变。
"""
from __future__ import annotations

import json

import pytest

from agent_workbench.application.service import AppService
from agent_workbench.domain.entities import ModelConfig, Session, Task
from agent_workbench.runtime.events import EventBus
from agent_workbench.runtime.manager import RuntimeManager
from agent_workbench.runtime.guard import ExecutionGuard, GuardConfig
from agent_workbench.security.credentials import CredentialStore
from agent_workbench.storage.database import Database
from agent_workbench.storage.migrations import apply_migrations
from agent_workbench.storage.repositories import Repository


@pytest.fixture()
def repo(tmp_path):
    db = Database(tmp_path / "t.db")
    apply_migrations(db)
    return Repository(db)


def _guard(repo, **kw):
    return ExecutionGuard(repo.db, config=GuardConfig(**kw), session_id="s1", turn_id="turn1")


def test_step_limit_is_soft_not_fatal(repo):
    guard = _guard(repo, max_steps=2, repeat_tool_threshold=100, no_progress_turns=100)
    d1 = guard.before_tool("read_file", {"path": "a.txt"})
    d2 = guard.before_tool("read_file", {"path": "b.txt"})
    d3 = guard.before_tool("read_file", {"path": "c.txt"})
    assert d1.allowed and d2.allowed
    assert not d3.allowed and d3.kind == "step_limit"
    assert d3.fatal is False, "步数上限必须是软拦截（检查点暂停），不得直接判失败"


def test_loop_blocked_stays_hard(repo):
    guard = _guard(repo, max_steps=100, repeat_tool_threshold=100, no_progress_turns=2)
    fp = ExecutionGuard.tool_fingerprint("read_file", {"path": "a"})
    guard.before_tool("read_file", {"path": "a"})
    guard.note_tool_result(fp, progressed=False)
    guard.before_tool("read_file", {"path": "a"})
    guard.note_tool_result(fp, progressed=False)
    d = guard.before_tool("read_file", {"path": "a"})
    assert not d.allowed and d.kind == "loop_blocked" and d.fatal is True


def _stack(tmp_path):
    db = Database(tmp_path / "t.db")
    apply_migrations(db)
    repository = Repository(db)
    bus = EventBus()
    bus.set_journal(repository.events)
    runtime = RuntimeManager(
        repo=repository,
        credentials=CredentialStore(repository.secrets),
        event_bus=bus,
        conversations=None,
        memory=None,
    )
    service = AppService(
        repo=repository,
        credentials=CredentialStore(repository.secrets),
        conversations=None,
        event_bus=bus,
        runtime=runtime,
    )
    repository.models.create(ModelConfig(
        id="m1", display_name="m", provider="openai",
        base_url="http://127.0.0.1:1/v1", model_id="local-model",
    ))
    session = repository.sessions.create(
        Session(
            id="sess_owner", name="owner", model_config_id="m1",
            workspace_path=str(tmp_path / "ws"), system_prompt="", permissions={},
            model_snapshot={},
        ),
    )
    task = repository.tasks.create(Task(id="task_h11", title="H11", owner_session_id="sess_owner"))
    return service, runtime, repository, bus, task


def test_pause_for_control_persists_and_emits(tmp_path):
    service, runtime, repo, bus, task = _stack(tmp_path)
    events = []
    bus.subscribe(lambda ev: events.append(ev))

    updated = runtime.pause_for_control(
        task.id, "步数上限 40 已到", checkpoint_id="hcp_test",
    )
    assert updated.status == "paused"
    assert updated.progress.get("control_status") == "paused_budget"
    assert updated.progress.get("control_checkpoint") == "hcp_test"

    kinds = [ev.kind for ev in events]
    assert "execution.checkpoint.created" in kinds
    assert "execution.paused_budget" in kinds


def test_finalization_lane_allowlisted_cleanup(tmp_path):
    """Finalization Lane：只允许工作区内 delete_paths；越界路径被拒并审计。"""
    import tempfile

    from agent_workbench.application.services.task import TaskService

    service, runtime, repo, bus, task = _stack(tmp_path)
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "tmp_a.txt").write_text("x", encoding="utf-8")
    repo.sessions.db.execute(
        "UPDATE sessions SET workspace_path=? WHERE id='sess_owner'",
        (str(workspace),),
    )
    result = service.finalize_task(task.id, [
        {"action": "delete_paths", "paths": [str(workspace / "tmp_a.txt")]},
        {"action": "delete_paths", "paths": ["C:/outside.txt"]},
        {"action": "run_command", "paths": []},
    ])
    assert result["results"][0]["ok"] is True
    assert result["results"][1]["ok"] is False, "工作区外路径必须拒绝"
    assert result["results"][2]["ok"] is False, "任意 run_command 不在白名单"
    assert not (workspace / "tmp_a.txt").exists()
    row = repo.db.query_one(
        "SELECT * FROM harness_guard_events WHERE kind='finalization' ORDER BY rowid DESC LIMIT 1",
    )
    assert row is not None, "每条清理 op 必须审计"


def test_resume_clears_control_status(tmp_path):
    service, runtime, repo, bus, task = _stack(tmp_path)
    runtime.pause_for_control(task.id, "步数上限", checkpoint_id="hcp_x")
    events = []
    bus.subscribe(lambda ev: events.append(ev))

    import asyncio

    updated = asyncio.run(service.resume_task(task.id))
    assert updated.status == "running"
    assert "control_status" not in updated.progress
    assert "execution.resumed" in [ev.kind for ev in events]
    # 原 Task ID 不变，未新建业务任务。
    again = repo.tasks.get(task.id)
    assert again.id == task.id
