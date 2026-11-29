from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import Any

from agent_workbench.config import (
    DEFAULT_MAX_CONCURRENT_INFERENCE,
    conversations_db_path,
    db_path,
    ensure_dirs,
    memory_dir,
)
from agent_workbench.domain.entities import Collaboration, ExternalEffect, ModelConfig, Session, Task
from agent_workbench.domain.enums import DEFAULT_PERMISSIONS, SessionStatus
from agent_workbench.providers.probe import ProbeResult, probe_model
from agent_workbench.runtime.conversation import ConversationManager
from agent_workbench.runtime.events import EventBus
from agent_workbench.runtime.execution_recorder import ExecutionEventRecorder
from agent_workbench.runtime.manager import RuntimeManager
from agent_workbench.runtime.memory import MemoryService
from agent_workbench.runtime.supervisor import SupervisorService
from agent_workbench.security.credentials import CredentialStore
from agent_workbench.storage.database import Database
from agent_workbench.storage.migrations import apply_migrations
from agent_workbench.storage.repositories import Repository
from agent_workbench.utils.ids import new_id


class AppService:
    """Use-case facade. UI code calls this; it never touches Pydantic AI directly."""

    def __init__(
        self,
        *,
        repo: Repository,
        credentials: CredentialStore,
        conversations: ConversationManager,
        event_bus: EventBus,
        runtime: RuntimeManager,
        execution_recorder: ExecutionEventRecorder | None = None,
        memory: MemoryService | None = None,
    ):
        self.repo = repo
        self.credentials = credentials
        self.conversations = conversations
        self.event_bus = event_bus
        self.runtime = runtime
        self.execution_recorder = execution_recorder or ExecutionEventRecorder(repo, event_bus)
        self.memory = memory or runtime.memory
        self.supervisor = SupervisorService(self)

    @classmethod
    def create(cls) -> "AppService":
        ensure_dirs()
        db = Database(db_path())
        apply_migrations(db)
        repo = Repository(db)
        credentials = CredentialStore(repo.secrets)
        conversations = ConversationManager(conversations_db_path())
        event_bus = EventBus()
        max_concurrent = int(
            repo.settings.get("max_concurrent_inference", str(DEFAULT_MAX_CONCURRENT_INFERENCE))
            or DEFAULT_MAX_CONCURRENT_INFERENCE
        )
        memory = MemoryService(
            memory_dir() / "memory.db",
            project_id=repo.settings.get("project_id", "default") or "default",
        )
        runtime = RuntimeManager(
            repo=repo,
            credentials=credentials,
            event_bus=event_bus,
            conversations=conversations,
            max_concurrent_inference=max_concurrent,
            memory=memory,
        )
        return cls(
            repo=repo,
            credentials=credentials,
            conversations=conversations,
            event_bus=event_bus,
            runtime=runtime,
            memory=memory,
        )

    async def start(self) -> None:
        await self.supervisor.start()
        await self.runtime.start()

    async def shutdown(self) -> None:
        await self.supervisor.stop()
        await self.runtime.shutdown()

    # ---- models ---------------------------------------------------------
    def list_models(self, *, enabled_only: bool = False) -> list[ModelConfig]:
        return self.repo.models.list(enabled_only=enabled_only)

    def get_model(self, model_id: str) -> ModelConfig | None:
        return self.repo.models.get(model_id)

    def save_model(self, config: ModelConfig, api_key: str | None = None) -> ModelConfig:
        if config.id is None or not config.id:
            config.id = new_id("model")
        if api_key:
            secret_id = config.credential_ref or new_id("cred")
            self.credentials.save(secret_id, api_key)
            config.credential_ref = secret_id
        existing = self.repo.models.get(config.id)
        if existing is None:
            return self.repo.models.create(config)
        return self.repo.models.update(config)

    def delete_model(self, model_id: str) -> None:
        config = self.repo.models.get(model_id)
        if config is None:
            return
        self.repo.models.delete(model_id)
        self.credentials.delete(config.credential_ref)

    async def probe_model(self, config: ModelConfig, api_key: str | None = None) -> ProbeResult:
        key = api_key or self.credentials.load(config.credential_ref)
        result = await probe_model(config, key)
        if result.ok:
            merged = dict(config.capabilities or {})
            merged.update(result.capabilities)
            config.capabilities = merged
            if self.repo.models.get(config.id):
                self.repo.models.update(config)
        return result

    # ---- sessions -------------------------------------------------------
    def list_sessions(self, *, include_archived: bool = False, search: str = "") -> list[Session]:
        return self.repo.sessions.list(include_archived=include_archived, search=search)

    def get_session(self, session_id: str) -> Session | None:
        return self.repo.sessions.get(session_id)

    def create_session(
        self,
        *,
        name: str,
        model_config_id: str,
        workspace_path: str | None = None,
        system_prompt: str = "",
        permissions: dict[str, bool] | None = None,
        memory_enabled: bool = False,
        adapter_type: str = "pydantic_ai",
    ) -> Session:
        if adapter_type != "pydantic_ai":
            raise ValueError("V1.0 仅支持 API Agent（pydantic_ai）；Web Agent 需通过独立 P0 后再开放")
        model = self.repo.models.get(model_config_id)
        if model is None:
            raise KeyError("模型配置不存在")
        workspace: str | None = None
        if workspace_path:
            path = Path(workspace_path).expanduser().resolve()
            path.mkdir(parents=True, exist_ok=True)
            if not path.is_dir():
                raise ValueError("工作目录不是目录")
            workspace = str(path)
        perms = dict(DEFAULT_PERMISSIONS)
        if permissions:
            perms.update({k: bool(v) for k, v in permissions.items()})
        if not workspace and (perms.get("write") or perms.get("terminal")):
            raise ValueError("开启写入或终端权限前必须选择工作目录")
        session = Session(
            id=new_id("sess"),
            name=name.strip() or "未命名会话",
            model_config_id=model.id,
            model_snapshot=model.snapshot(),
            workspace_path=workspace,
            system_prompt=system_prompt,
            permissions=perms,
            memory_enabled=memory_enabled,
            status=SessionStatus.IDLE.value,
            adapter_type=adapter_type,
        )
        self.repo.sessions.create(session)
        self.runtime.ensure_worker(session.id)
        self.event_bus.emit("session_created", session.id, session=dataclasses.asdict(session))
        return session

    def update_session(self, session: Session) -> Session:
        current = self.repo.sessions.get(session.id)
        if current is None:
            raise KeyError("会话不存在")
        if session.model_config_id != current.model_config_id:
            if current.status not in (SessionStatus.IDLE.value, SessionStatus.FAILED.value):
                raise ValueError("会话繁忙，切换模型需在空闲时进行")
            model = self.repo.models.get(session.model_config_id)
            if model is None:
                raise KeyError("模型配置不存在")
            session.model_snapshot = model.snapshot()
        if session.workspace_path:
            path = Path(session.workspace_path).expanduser().resolve()
            path.mkdir(parents=True, exist_ok=True)
            session.workspace_path = str(path)
        if not session.workspace_path and (session.permissions.get("write") or session.permissions.get("terminal")):
            raise ValueError("开启写入或终端权限前必须选择工作目录")
        updated = self.repo.sessions.update(session)
        self.event_bus.emit("session_updated", session.id, session=dataclasses.asdict(updated))
        return updated

    def archive_session(self, session_id: str) -> None:
        self.repo.sessions.set_archived(session_id, True)
        self.event_bus.emit("session_archived", session_id)

    def unarchive_session(self, session_id: str) -> None:
        self.repo.sessions.set_archived(session_id, False)
        self.event_bus.emit("session_updated", session_id)

    def delete_session(self, session_id: str) -> None:
        self.repo.sessions.delete(session_id)
        self.event_bus.emit("session_deleted", session_id)

    # ---- chat -----------------------------------------------------------
    def send_message(self, session_id: str, text: str) -> None:
        self.runtime.submit_user_message(session_id, text)

    def stop_session(self, session_id: str) -> bool:
        return self.runtime.stop_session(session_id)

    def messages(self, session_id: str):
        return self.repo.messages.list(session_id)

    def tool_calls(self, session_id: str):
        return self.repo.tool_calls.list_by_session(session_id)

    def execution_events(self, session_id: str | None = None, *, kind: str | None = None, limit: int = 200):
        return self.repo.execution_events.list(session_id=session_id, kind=kind, limit=limit)

    def pending_count(self, session_id: str) -> int:
        return self.runtime.pending_count(session_id)

    def active_collaboration(self, session_id: str) -> Collaboration | None:
        return self.runtime.active_collaboration(session_id)

    # ---- collaboration --------------------------------------------------
    async def start_collaboration(
        self,
        *,
        initiator_session_id: str,
        partner_session_id: str,
        mode: str,
        direction: str,
        initial_task: str,
        max_deliveries: int = 20,
        stop_condition: str | None = None,
        member_session_ids: list[str] | None = None,
        edges: list[tuple[str, str]] | None = None,
        budget: dict[str, Any] | None = None,
    ) -> Collaboration:
        return await self.runtime.start_collaboration(
            initiator_session_id=initiator_session_id,
            partner_session_id=partner_session_id,
            mode=mode,
            direction=direction,
            initial_task=initial_task,
            max_deliveries=max_deliveries,
            stop_condition=stop_condition,
            member_session_ids=member_session_ids,
            edges=edges,
            budget=budget,
        )

    def pause_collaboration(self, collaboration_id: str) -> None:
        self.runtime.pause_collaboration(collaboration_id)

    async def resume_collaboration(self, collaboration_id: str) -> None:
        await self.runtime.resume_collaboration(collaboration_id)

    def stop_collaboration(self, collaboration_id: str, reason: str = "用户结束协作") -> None:
        self.runtime.stop_collaboration(collaboration_id, reason)

    async def finish_collaboration(self, collaboration_id: str, reason: str = "") -> dict[str, Any]:
        return await self.runtime.finish_collaboration(collaboration_id, reason)

    def list_collaborations(self, session_id: str | None = None) -> list[Collaboration]:
        return self.repo.collaborations.list(session_id=session_id)

    # ---- tasks ----------------------------------------------------------
    def create_task(
        self,
        *,
        title: str,
        goal: str = "",
        owner_session_id: str | None = None,
        session_ids: list[str] | None = None,
        constraints: dict[str, Any] | None = None,
        budget: dict[str, Any] | None = None,
        acceptance: dict[str, Any] | None = None,
        status: str = "draft",
    ) -> Task:
        if not title.strip():
            raise ValueError("任务标题不能为空")
        task = Task(
            id=new_id("task"), title=title.strip()[:200], goal=goal,
            status=status, owner_session_id=owner_session_id,
            constraints=constraints or {}, budget=budget or {},
            acceptance=acceptance or {},
        )
        participants = list(session_ids or [])
        if owner_session_id:
            participants.insert(0, owner_session_id)
        return self.repo.tasks.create(task, participants)

    def get_task(self, task_id: str) -> Task | None:
        return self.repo.tasks.get(task_id)

    def list_tasks(self, *, status: str | None = None, session_id: str | None = None) -> list[Task]:
        return self.repo.tasks.list(status=status, session_id=session_id)

    def task_sessions(self, task_id: str) -> list[str]:
        return self.repo.tasks.sessions(task_id)

    def task_usage(self, task_id: str) -> dict[str, int]:
        return self.repo.tasks.usage(task_id)

    def task_turns(self, task_id: str):
        return self.repo.tasks.turns(task_id)

    def task_deliveries(self, task_id: str):
        return self.repo.deliveries.list_by_task(task_id)

    def task_budget(self, task_id: str):
        return self.runtime.budget.evaluate(task_id)

    def task_budget_events(self, task_id: str):
        return self.repo.budget.list(task_id)

    def tasks_needing_recovery(self):
        return [
            task for task in self.repo.tasks.list(limit=200)
            if task.progress.get("recovery_required")
            and task.status not in ("completed", "cancelled")
        ]

    def pause_task(self, task_id: str, reason: str = "用户暂停任务") -> Task:
        task = self.repo.tasks.get(task_id)
        if task is None:
            raise KeyError("任务不存在")
        for collab in self.repo.collaborations.by_task(task_id):
            if collab.status == "running":
                self.runtime.pause_collaboration(collab.id)
        return self.repo.tasks.set_status(task_id, "paused", progress={
            **task.progress, "last_pause_reason": reason,
        }) or task

    async def resume_task(self, task_id: str, *, force_budget: bool = False) -> Task:
        task = self.repo.tasks.get(task_id)
        if task is None:
            raise KeyError("任务不存在")
        if task.progress.get("budget_blocked") and not force_budget:
            report = self.runtime.budget.evaluate(task_id)
            if report is not None and report.blocked:
                raise ValueError(report.reason() + "；需人工确认后才能继续")
        if force_budget:
            return await self.runtime.resume_task_budget_override(task_id)
        for collab in self.repo.collaborations.by_task(task_id):
            if collab.status == "paused":
                await self.runtime.resume_collaboration(collab.id)
        return self.repo.tasks.set_status(task_id, "running") or task

    def cancel_task(self, task_id: str, reason: str = "用户取消任务") -> Task:
        task = self.repo.tasks.get(task_id)
        if task is None:
            raise KeyError("任务不存在")
        for collab in self.repo.collaborations.by_task(task_id):
            if collab.status in ("running", "paused"):
                self.runtime.stop_collaboration(collab.id, reason)
        return self.repo.tasks.set_status(task_id, "cancelled", finished=True,
                                          progress={**task.progress, "cancel_reason": reason}) or task

    # ---- recovery -------------------------------------------------------
    def uncertain_deliveries(self):
        return self.repo.recovery.list_uncertain()

    def recovery_actions(self, delivery_id: str):
        return self.repo.recovery.actions(delivery_id)

    def external_effects(self, delivery_id: str) -> list[ExternalEffect]:
        return self.repo.external_effects.list_by_delivery(delivery_id)

    async def resolve_uncertain_delivery(
        self,
        delivery_id: str,
        action: str,
        *,
        note: str | None = None,
        force: bool = False,
    ) -> dict[str, Any]:
        delivery, reason = self.repo.recovery.resolve(
            delivery_id, action, note=note, force=force,
        )
        if delivery is None:
            return {"status": "error", "error": reason}
        if action == "requeue":
            await self.runtime.bus.notify_pending(delivery.recipient_session_id)
        return {
            "status": "ok", "delivery_id": delivery.id,
            "delivery_status": delivery.status, "action": action,
        }

    # ---- supervisor ------------------------------------------------------
    def list_supervisors(self) -> list[dict[str, Any]]:
        return self.supervisor.list_supervisors()

    def create_supervisor(self, **kwargs) -> dict[str, Any]:
        return self.supervisor.create_supervisor(**kwargs)

    def update_supervisor(self, supervisor_id: str, **changes) -> dict[str, Any]:
        return self.supervisor.update_supervisor(supervisor_id, **changes)

    def delete_supervisor(self, supervisor_id: str) -> None:
        self.supervisor.delete_supervisor(supervisor_id)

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
            self.send_message(session_id, question)
            return
        self.supervisor.ask(config["id"], question, target_session_id)

    # ---- memory ---------------------------------------------------------
    async def list_memory_records(self, scope_prefix: str | None = None):
        return await self.memory.list_records(scope_prefix)

    async def read_memory(self, scope: str, name: str = "MEMORY.md"):
        return await self.memory.read(scope, name)

    async def write_memory(self, scope: str, content: str, name: str = "MEMORY.md"):
        return await self.memory.write(scope, content, name)

    async def delete_memory(self, scope: str, name: str = "MEMORY.md") -> bool:
        return await self.memory.delete(scope, name)

    async def memory_context(self, *, session_id: str, task_id: str | None = None) -> str:
        return await self.memory.context(session_id=session_id, task_id=task_id)

    def memory_scope_choices(self) -> list[tuple[str, str]]:
        choices = [(self.memory.project_scope, "项目记忆")]
        for session in self.repo.sessions.list(include_archived=True):
            choices.append((self.memory.session_scope(session.id), f"会话：{session.name}"))
        for task in self.repo.tasks.list(limit=100):
            choices.append((self.memory.task_scope(task.id), f"共享任务：{task.title[:40]}"))
        return choices

    # ---- settings -------------------------------------------------------
    def get_setting(self, key: str, default: str | None = None) -> str | None:
        return self.repo.settings.get(key, default)

    def set_setting(self, key: str, value: str) -> None:
        self.repo.settings.set(key, value)
