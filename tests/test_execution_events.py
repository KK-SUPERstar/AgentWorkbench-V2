import pytest

from agent_workbench.runtime.events import EventBus
from agent_workbench.runtime.execution_recorder import ExecutionEventRecorder
from agent_workbench.storage.database import Database
from agent_workbench.storage.migrations import apply_migrations
from agent_workbench.storage.repositories import Repository


@pytest.fixture()
def repo(tmp_path):
    db = Database(tmp_path / "test.db")
    apply_migrations(db)
    return Repository(db)


def test_execution_recorder_maps_final_output(repo):
    bus = EventBus()
    recorder = ExecutionEventRecorder(repo, bus)
    bus.emit("assistant_done", "s1", turn_id="t1", text="FINAL")
    # A10：审计写入是后台批量的，读之前先同步落盘。
    recorder.flush_sync()
    event = repo.execution_events.list(session_id="s1", kind="model_output")[0]
    assert event.payload["text"] == "FINAL"
    # A06：没有真实 Task 关联时 task_id 必须留空，不能拿 turn_id 冒充。
    assert event.task_id is None
    assert event.turn_id == "t1"
    assert event.payload["envelope"]["task_id"] is None
    assert event.payload["envelope"]["turn_id"] == "t1"
    recorder.close()


def test_execution_recorder_resolves_real_task_from_turn(repo):
    """A06：turn 上有关联 Task 时，事件按真实 task_id 汇总。"""
    from agent_workbench.domain.entities import ModelConfig, Session, Task

    model = repo.models.create(ModelConfig(
        id="m1", display_name="T", provider="openai",
        base_url="http://127.0.0.1:1/v1", model_id="local",
    ))
    repo.sessions.create(Session(
        id="s1", name="s1", model_config_id=model.id, model_snapshot=model.snapshot(),
    ))
    repo.tasks.create(Task(id="task1", title="T", status="running"))
    repo.turns.create(
        turn_id="t9", session_id="s1", trigger="user", task_id="task1",
        chain_depth=0, trace_id="tr", correlation_id="tr", root_turn_id="t9",
        status="running",
    )
    bus = EventBus()
    recorder = ExecutionEventRecorder(repo, bus)
    bus.emit("assistant_done", "s1", turn_id="t9", text="OUT")
    recorder.flush_sync()
    event = repo.execution_events.list(session_id="s1", kind="model_output")[0]
    assert event.task_id == "task1"
    assert event.payload["envelope"]["task_id"] == "task1"
    recorder.close()


def test_execution_recorder_counts_audit_failures(repo, monkeypatch):
    """A06：审计写失败必须有健康计数，不能静默吞掉。"""
    bus = EventBus()
    recorder = ExecutionEventRecorder(repo, bus)

    def _boom(*_args, **_kwargs):
        raise RuntimeError("db down")

    # A10：审计经 run_transaction 批量落库。
    monkeypatch.setattr(repo.db, "run_transaction", _boom)
    bus.emit("assistant_done", "s1", turn_id="t1", text="X")
    recorder.flush_sync()
    assert recorder.audit_failures == 1
    recorder.close()


def test_execution_recorder_derives_command_file_and_test_events(repo):
    bus = EventBus()
    recorder = ExecutionEventRecorder(repo, bus)
    bus.emit(
        "tool_call", "s1", turn_id="t1",
        tool_call={"call_id": "c1", "tool_name": "run_command", "args": {"command": "pytest -q"}},
    )
    bus.emit(
        "tool_result", "s1", turn_id="t1",
        tool_call={
            "call_id": "c1", "tool_name": "run_command", "status": "success",
            "exit_code": 0, "result_text": '{"status":"success","exit_code":0,"stdout":"ok","stderr":""}',
        },
        stdout="ok", stderr="",
    )
    bus.emit(
        "tool_call", "s1", turn_id="t1",
        tool_call={"call_id": "c2", "tool_name": "apply_patch", "args": {"path": "code.py"}},
    )
    bus.emit(
        "tool_result", "s1", turn_id="t1",
        tool_call={
            "call_id": "c2", "tool_name": "apply_patch", "status": "success",
            "result_text": '{"status":"success","path":"code.py","added":1,"removed":1}',
        },
    )
    recorder.flush_sync()
    kinds = {e.kind for e in repo.execution_events.list(session_id="s1")}
    assert {"tool_call", "tool_result", "command", "test_result", "file_change"} <= kinds
    file_event = next(e for e in repo.execution_events.list(session_id="s1", kind="file_change"))
    assert file_event.payload["path"] == "code.py"
    recorder.close()
