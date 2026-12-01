"""Supervision domain: Supervisor configs, alerts, digests and questions (R2.2 batch 3)."""

from __future__ import annotations

from typing import Any, Callable

from agent_workbench.application.service_base import ServiceBase


class SupervisionService(ServiceBase):
    """Thin policy layer over :class:`runtime.supervisor.SupervisorService`.

    The runtime service owns the data; this one owns the facade contract and the
    one fallback that matters: a session without a Supervisor config is a normal
    chat session, so its question is sent as an ordinary message instead of
    being dropped.
    """

    domain = "supervision"

    def __init__(
        self,
        *,
        repo: Any,
        runtime: Any | None = None,
        event_bus: Any | None = None,
        supervisor: Any | None = None,
        send_message: Callable[[str, str], None] | None = None,
    ) -> None:
        super().__init__(repo=repo, runtime=runtime, event_bus=event_bus)
        self.supervisor = supervisor
        self._send_message = send_message

    def list_supervisors(self) -> list[dict[str, Any]]:
        return self.supervisor.list_supervisors()

    def create_supervisor(self, **kwargs) -> dict[str, Any]:
        return self.supervisor.create_supervisor(**kwargs)

    def update_supervisor(self, supervisor_id: str, **changes) -> dict[str, Any]:
        return self.supervisor.update_supervisor(supervisor_id, **changes)

    def delete_supervisor(self, supervisor_id: str) -> None:
        # 删除配置时把它名下的监督会话一起归档：会话仍在但不再出现在活跃列表，
        # 历史消息保留，避免"监督器没了、会话还挂着"的半状态。
        config = next(
            (item for item in self.supervisor.list_supervisors()
             if item.get("id") == supervisor_id),
            None,
        )
        self.supervisor.delete_supervisor(supervisor_id)
        session_id = (config or {}).get("session_id")
        if session_id:
            self.repo.sessions.set_archived(str(session_id), True)

    def supervisor_alerts(self, supervisor_id: str | None = None, limit: int = 100):
        return self.supervisor.alerts(supervisor_id=supervisor_id, limit=limit)

    def supervisor_digest(self, supervisor_id: str, target_session_id: str | None = None) -> str:
        return self.supervisor.digest(supervisor_id, target_session_id)

    def is_supervisor_session(self, session_id: str) -> bool:
        return self.supervisor.is_supervisor_session(session_id)

    def supervisor_for_session(self, session_id: str) -> dict[str, Any] | None:
        return self.supervisor.supervisor_for_session(session_id)

    def send_supervisor_question(
        self, session_id: str, question: str, target_session_id: str | None = None,
    ) -> None:
        config = self.supervisor.supervisor_for_session(session_id)
        if config is None:
            if self._send_message is None:
                raise RuntimeError("会话未配置监督者，且门面未注入消息通道")
            self._send_message(session_id, question)
            return
        self.supervisor.ask(config["id"], question, target_session_id)
