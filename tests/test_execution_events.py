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
    event = repo.execution_events.list(session_id="s1", kind="model_output")[0]
    assert event.payload["text"] == "FINAL"
    assert event.task_id == "t1"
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
    kinds = {e.kind for e in repo.execution_events.list(session_id="s1")}
    assert {"tool_call", "tool_result", "command", "test_result", "file_change"} <= kinds
    file_event = next(e for e in repo.execution_events.list(session_id="s1", kind="file_change"))
    assert file_event.payload["path"] == "code.py"
    recorder.close()
