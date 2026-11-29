from __future__ import annotations

import pytest

from agent_workbench.domain.entities import ModelConfig, Session, Task
from agent_workbench.runtime.events import EventBus
from agent_workbench.runtime.supervisor import SupervisorService
from agent_workbench.storage.database import Database
from agent_workbench.storage.migrations import apply_migrations
from agent_workbench.storage.repositories import Repository


@pytest.fixture()
def repo(tmp_path):
    db = Database(tmp_path / "supervisor.db")
    apply_migrations(db)
    return Repository(db)


def model() -> ModelConfig:
    return ModelConfig(
        id="m1", display_name="Test", provider="deepseek",
        base_url="https://api.deepseek.com", model_id="deepseek-v4-pro",
    )


class FakeService:
    def __init__(self, repo, event_bus):
        self.repo = repo
        self.event_bus = event_bus
        self.sent: list[tuple[str, str]] = []
        self.paused: list[str] = []
        self.stopped: list[str] = []
        self._next = 0

    def create_session(self, *, name, model_config_id, **kwargs):
        self._next += 1
        config = self.repo.models.get(model_config_id)
        session = Session(
            id=f"sup_sess_{self._next}", name=name, model_config_id=model_config_id,
            model_snapshot=config.snapshot() if config else {},
            permissions={}, system_prompt=kwargs.get("system_prompt", ""),
        )
        self.repo.sessions.create(session)
        return session

    def update_session(self, session):
        return self.repo.sessions.update(session)

    def send_message(self, session_id, text):
        self.sent.append((session_id, text))

    def pause_task(self, task_id, reason=""):
        self.paused.append(task_id)
        task = self.repo.tasks.get(task_id)
        if task:
            self.repo.tasks.set_status(task_id, "paused", progress={
                **task.progress, "pause_reason": reason,
            })

    def stop_session(self, session_id):
        self.stopped.append(session_id)
        return True


def _setup(repo, *, auto_pause=False):
    repo.models.create(model())
    target = repo.sessions.create(Session(
        id="target", name="Target", model_config_id="m1", model_snapshot=model().snapshot(),
    ))
    bus = EventBus()
    service = FakeService(repo, bus)
    supervisor = SupervisorService(service)
    config = supervisor.create_supervisor(
        name="质量监督", model_config_id="m1", target_session_ids=[target.id],
        mode="auto" if auto_pause else "remind", auto_pause=auto_pause,
    )
    return supervisor, service, config, target


def test_supervisor_records_alerts_without_recursive_wakeup(repo):
    supervisor, service, config, target = _setup(repo)
    try:
        for i in range(3):
            service.event_bus.emit(
                "tool_result", target.id,
                tool_call={"tool_name": "run_command", "status": "failed", "error": f"boom {i}"},
            )
        alerts = service_supervisor_alerts(supervisor)
        assert len(alerts) == 1
        assert alerts[0]["kind"] == "repeated_failure"

        # A supervisor's own session event must not create another alert.
        before = len(service_supervisor_alerts(supervisor))
        service.event_bus.emit(
            "tool_result", config["session_id"],
            tool_call={"tool_name": "run_command", "status": "failed", "error": "self"},
        )
        assert len(service_supervisor_alerts(supervisor)) == before
        digest = supervisor.digest(config["id"])
        assert "Target" in digest and "连续" in digest
    finally:
        import asyncio
        asyncio.run(supervisor.stop())


def test_supervisor_auto_pause_uses_runtime_facade(repo):
    supervisor, service, config, target = _setup(repo, auto_pause=True)
    task = repo.tasks.create(Task(
        id="task1", title="交付", goal="test", status="running",
        owner_session_id=target.id, budget={},
    ), [target.id])
    try:
        service.event_bus.emit("delivery", target.id, status="uncertain", note="crash")
        alerts = service_supervisor_alerts(supervisor)
        assert alerts and alerts[0]["status"] == "auto_paused"
        assert "task1" in service.paused
        assert target.id in service.stopped
    finally:
        import asyncio
        asyncio.run(supervisor.stop())


def service_supervisor_alerts(supervisor):
    return supervisor.alerts()
