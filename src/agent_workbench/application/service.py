from __future__ import annotations

import dataclasses
import hashlib
import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

from agent_workbench.config import (
    DEFAULT_MAX_CONCURRENT_INFERENCE,
    conversations_db_path,
    db_path,
    ensure_dirs,
    memory_dir,
)
from agent_workbench.domain.entities import (
    AgentProfile,
    Collaboration,
    ExternalEffect,
    ModelConfig,
    Session,
    SessionSubscription,
    Task,
    utc_now,
)
from agent_workbench.domain.enums import DEFAULT_PERMISSIONS, SessionStatus
from agent_workbench.application.service_base import resolve_workspace
from agent_workbench.application.services import (
    MemoryDomainService,
    SessionService,
    build_services,
)
from agent_workbench.application.memory_policy import (
    MODES,
    MODE_TIMED,
    PERMISSIONS,
    READ,
    SPACE_KINDS,
    WRITE,
    MemoryAccessPolicy,
)
from agent_workbench.runtime.conversation import ConversationManager
from agent_workbench.runtime.events import EventBus
from agent_workbench.runtime.execution_recorder import ExecutionEventRecorder
from agent_workbench.runtime.manager import RuntimeManager
from agent_workbench.runtime.memory import MAX_INJECT_CHARS, MemoryService
from agent_workbench.runtime.supervisor import SupervisorService
from agent_workbench.security.credentials import CredentialStore
from agent_workbench.storage.database import Database
from agent_workbench.storage.migrations import apply_migrations
from agent_workbench.storage.repositories import Repository

if TYPE_CHECKING:  # pragma: no cover - typing only, keeps the provider SDK lazy
    from agent_workbench.providers.probe import ProbeResult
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
        self.memory_policy = MemoryAccessPolicy(self.repo)
        from agent_workbench.application.session_deletion import SessionDeletionService

        self.deletions = SessionDeletionService(self)
        self.supervisor = SupervisorService(self)
        # R2: domain services. Each batch moves bodies out; the facade delegates.
        self.services = build_services(
            repo=repo, runtime=runtime, event_bus=event_bus, credentials=credentials,
            supervisor=self.supervisor, send_message=self.send_message,
            memory=self.memory, memory_policy=self.memory_policy, deletions=self.deletions,
        )

    @classmethod
    def create(cls) -> "AppService":
        ensure_dirs()
        db = Database(db_path())
        apply_migrations(db)
        repo = Repository(db)
        credentials = CredentialStore(repo.secrets)
        conversations = ConversationManager(conversations_db_path())
        event_bus = EventBus()
        event_bus.set_journal(repo.events)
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
        service = cls(
            repo=repo,
            credentials=credentials,
            conversations=conversations,
            event_bus=event_bus,
            runtime=runtime,
            memory=memory,
        )
        # Policy-gated injection: the service layer decides which spaces are
        # readable; the Agent never receives a memory tool. The record
        # provider persists deterministic turn summaries into the session space.
        runtime.memory_context_provider = service.memory_context
        runtime.memory_authorized_provider = service.memory_authorized
        runtime.memory_record_provider = service.record_turn_memory
        runtime.usage_record_provider = service.record_usage
        runtime.guard_settings_provider = service.harness_guard_settings
        return service

    async def start(self) -> None:
        await self.deletions.recover()
        await self.supervisor.start()
        await self.runtime.start()

    async def shutdown(self) -> None:
        await self.supervisor.stop()
        await self.runtime.shutdown()

    # ---- models (moved to ModelService in R2.2) --------------------------
    ROUTE_PLACEHOLDER_PROVIDERS = frozenset({"codex", "web"})
    CODEX_MODEL_ID = "codex-app-server"
    WEB_MODEL_ID = "web-browser"

    def list_models(self, *, enabled_only: bool = False) -> list[ModelConfig]:
        return self.services.model.list_models(enabled_only=enabled_only)

    def is_route_placeholder(self, model: ModelConfig | None) -> bool:
        return self.services.model.is_route_placeholder(model)

    def list_api_models(self, *, enabled_only: bool = True) -> list[ModelConfig]:
        return self.services.model.list_api_models(enabled_only=enabled_only)

    def get_model(self, model_id: str) -> ModelConfig | None:
        return self.services.model.get_model(model_id)

    def save_model(self, config: ModelConfig, api_key: str | None = None) -> ModelConfig:
        return self.services.model.save_model(config, api_key)

    def delete_model(self, model_id: str) -> None:
        return self.services.model.delete_model(model_id)

    async def probe_model(self, config: ModelConfig, api_key: str | None = None) -> ProbeResult:
        return await self.services.model.probe_model(config, api_key)

    # ---- agents (configuration resources, never runtime) ----------------
    def list_agents(self, *, include_archived: bool = False, search: str = "") -> list[AgentProfile]:
        return self.repo.agents.list(include_archived=include_archived, search=search)

    def get_agent(self, agent_id: str) -> AgentProfile | None:
        return self.repo.agents.get(agent_id)

    def create_agent(
        self,
        *,
        name: str,
        model_config_id: str,
        role: str = "worker",
        description: str = "",
        system_prompt: str = "",
        tool_policy: dict[str, Any] | None = None,
        permissions: dict[str, bool] | None = None,
        default_workspace: str | None = None,
        adapter_type: str = "pydantic_ai",
        memory_scope: str = "session",
    ) -> AgentProfile:
        if adapter_type not in ("pydantic_ai", "codex", "web_playwright"):
            raise ValueError("可用路线：API Agent、Native Agent（Codex）、Web Agent")
        if adapter_type == "codex":
            # Native route owns its model; the profile row must say so instead
            # of borrowing whatever API model happened to be selected in the UI.
            model = self.ensure_codex_model()
        elif adapter_type == "web_playwright":
            model = self.ensure_web_model()
        else:
            model = self.repo.models.get(model_config_id)
            if model is None:
                raise KeyError("模型配置不存在")
            if self.is_route_placeholder(model):
                raise ValueError("Codex / Web 路线占位模型不能绑定 API Agent，请选择 API 模型")
        workspace = self._resolve_workspace(default_workspace)
        perms = dict(DEFAULT_PERMISSIONS)
        if permissions:
            perms.update({k: bool(v) for k, v in permissions.items()})
        if not workspace and (perms.get("write") or perms.get("terminal")):
            raise ValueError("开启写入或终端权限前必须选择工作目录")
        if memory_scope not in ("session", "agent", "workspace", "collaboration"):
            raise ValueError("memory_scope 必须是 session/agent/workspace/collaboration")
        agent = AgentProfile(
            id=new_id("agent"),
            name=name.strip() or "未命名 Agent",
            role=role.strip() or "worker",
            description=description.strip(),
            model_config_id=model.id,
            adapter_type=adapter_type,
            system_prompt=system_prompt,
            tool_policy=dict(tool_policy or {}),
            permissions=perms,
            default_workspace=workspace,
            memory_scope=memory_scope,
        )
        self.repo.agents.create(agent)
        self.event_bus.emit("agent_created", None, agent=dataclasses.asdict(agent))
        return agent

    def update_agent(self, agent: AgentProfile) -> AgentProfile:
        if self.repo.agents.get(agent.id) is None:
            raise KeyError("Agent 不存在")
        if agent.adapter_type == "codex":
            agent.model_config_id = self.ensure_codex_model().id
        elif agent.adapter_type == "web_playwright":
            agent.model_config_id = self.ensure_web_model().id
        else:
            model = self.repo.models.get(agent.model_config_id)
            if model is None:
                raise KeyError("模型配置不存在")
            if self.is_route_placeholder(model):
                raise ValueError("Codex / Web 路线占位模型不能绑定 API Agent，请选择 API 模型")
        agent.default_workspace = self._resolve_workspace(agent.default_workspace)
        if not agent.default_workspace and (agent.permissions.get("write") or agent.permissions.get("terminal")):
            raise ValueError("开启写入或终端权限前必须选择工作目录")
        updated = self.repo.agents.update(agent)
        self.event_bus.emit("agent_updated", None, agent=dataclasses.asdict(updated))
        return updated

    def archive_agent(self, agent_id: str) -> None:
        self.repo.agents.set_archived(agent_id, True)
        self.event_bus.emit("agent_archived", None, agent_id=agent_id)

    def unarchive_agent(self, agent_id: str) -> None:
        self.repo.agents.set_archived(agent_id, False)
        self.event_bus.emit("agent_updated", None, agent_id=agent_id)

    def delete_agent(self, agent_id: str) -> None:
        self.repo.agents.delete(agent_id)
        self.event_bus.emit("agent_deleted", None, agent_id=agent_id)

    @staticmethod
    def _resolve_workspace(workspace_path: str | None) -> str | None:
        return resolve_workspace(workspace_path)

    # ---- web accounts ---------------------------------------------------
    def list_web_accounts(self):
        from agent_workbench.adapters.web_profiles import WebAccountStore

        return WebAccountStore().list()

    def create_web_account(
        self,
        *,
        label: str,
        url: str,
        platform: str = "open-webui",
        user_data_dir: str | None = None,
    ):
        from agent_workbench.adapters.web_profiles import WebAccountStore

        return WebAccountStore().create(
            label=label, url=url, platform=platform, user_data_dir=user_data_dir
        )

    def delete_web_account(self, account_id: str) -> bool:
        from agent_workbench.adapters.web_profiles import WebAccountStore

        return WebAccountStore().delete(account_id)

    def web_account_busy(self, account_id: str) -> bool:
        from agent_workbench.adapters.web_agent import POOL

        return POOL.busy(account_id)

    # ---- sessions (core lifecycle moved to SessionService in R2.2) -------
    def list_sessions(self, *, include_archived: bool = False, search: str = "") -> list[Session]:
        return self.services.session.list_sessions(include_archived=include_archived, search=search)

    def get_session(self, session_id: str) -> Session | None:
        return self.services.session.get_session(session_id)

    def create_session(
        self,
        *,
        name: str,
        model_config_id: str | None = None,
        workspace_path: str | None = None,
        system_prompt: str = "",
        permissions: dict[str, bool] | None = None,
        memory_enabled: bool = False,
        adapter_type: str | None = None,
        web_account_id: str | None = None,
        agent_id: str | None = None,
        session_overrides: dict[str, Any] | None = None,
        tool_policy: dict[str, Any] | None = None,
        memory_scope: str | None = None,
        allow_permission_elevation: bool = False,
    ) -> Session:
        return self.services.session.create_session(
            name=name, model_config_id=model_config_id, workspace_path=workspace_path,
            system_prompt=system_prompt, permissions=permissions,
            memory_enabled=memory_enabled, adapter_type=adapter_type,
            web_account_id=web_account_id, agent_id=agent_id,
            session_overrides=session_overrides, tool_policy=tool_policy,
            memory_scope=memory_scope,
            allow_permission_elevation=allow_permission_elevation,
        )

    def update_session(self, session: Session) -> Session:
        return self.services.session.update_session(session)

    # Route placeholders are model-side, but sessions still ask for them here.
    def ensure_codex_model(self) -> ModelConfig:
        return self.services.model.ensure_codex_model()

    def ensure_web_model(self) -> ModelConfig:
        return self.services.model.ensure_web_model()

    # ---- workspace binding & permissions ---------------------------------
    _BUSY_STATUSES = SessionService._BUSY_STATUSES
    _WORKSPACE_SCOPED_PERMISSIONS = SessionService._WORKSPACE_SCOPED_PERMISSIONS

    def _revoke_workspace_scoped_permissions(self, session: Session) -> list[str]:
        return self.services.session.revoke_workspace_scoped_permissions(session)

    def set_session_workspace(
        self,
        session_id: str,
        workspace_path: str | None,
        *,
        reason: str | None = None,
    ) -> Session:
        return self.services.session.set_session_workspace(
            session_id, workspace_path, reason=reason
        )

    def session_permission_grants(self, session_id: str) -> list[dict[str, Any]]:
        return self.services.session.session_permission_grants(session_id)

    def authorize_session_permission(
        self,
        session_id: str,
        permission: str,
        *,
        reason: str | None = None,
    ) -> Session:
        return self.services.session.authorize_session_permission(
            session_id, permission, reason=reason
        )

    def revoke_session_permission(self, session_id: str, permission: str) -> Session:
        return self.services.session.revoke_session_permission(session_id, permission)

    def archive_session(self, session_id: str) -> None:
        self.services.session.archive_session(session_id)

    def unarchive_session(self, session_id: str, *, restore_subscriptions: bool = False) -> None:
        self.services.session.unarchive_session(
            session_id, restore_subscriptions=restore_subscriptions
        )
    async def delete_session(
        self,
        session_id: str,
        *,
        keep_memory: bool = True,
        memory_mode: str | None = None,
    ) -> None:
        """Delete a session.

        ``memory_mode`` selects long-term memory cleanup:
        - ``keep``: keep every entry and grant (default; legacy ``keep_memory=True``).
        - ``purge_session_only``: delete the session's own space entries and its
          grants; project/workgroup shared memory is untouched (legacy
          ``keep_memory=False``).
        - ``purge_all``: additionally archive the session space; shared
          project/workgroup memory is still preserved.
        """
        mode = memory_mode or ("keep" if keep_memory else "purge_session_only")
        if mode not in ("keep", "purge_session_only", "purge_all"):
            raise ValueError("memory_mode 必须是 keep / purge_session_only / purge_all")
        await self.deletions.delete(session_id, memory_mode=mode)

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

    # ---- session subscriptions ------------------------------------------
    def create_subscription(
        self,
        *,
        subscriber_session_id: str,
        collaboration_id: str,
        source_session_ids: list[str] | None = None,
        event_kinds: list[str] | None = None,
        filters: dict[str, Any] | None = None,
        trigger_mode: str = "observe",
        wake_authorized: bool = False,
        cursor_seq: int | None = None,
        from_time: str | None = None,
        batch_window_ms: int = 1000,
        max_events_per_wake: int = 20,
        max_wakes_per_minute: int = 6,
        cooldown_s: int = 10,
        max_chain_depth: int = 8,
        max_inbox_pending: int = 500,
        priority: int = 0,
        expires_at: str | None = None,
    ) -> SessionSubscription:
        subscriber = self.repo.sessions.get(subscriber_session_id)
        if subscriber is None:
            raise KeyError("订阅会话不存在")
        if subscriber.archived:
            raise ValueError("归档会话不能创建订阅")
        collab = self.repo.collaborations.get(collaboration_id)
        if collab is None:
            raise KeyError("协作不存在")
        if collab.status not in ("running", "paused"):
            raise ValueError("只能订阅进行中或暂停的协作")
        members = set(self.repo.collaborations.members(collaboration_id))
        if subscriber_session_id not in members:
            raise ValueError("订阅会话不是该协作成员")
        if trigger_mode not in ("observe", "wake"):
            raise ValueError("trigger_mode 只能是 observe 或 wake")
        if trigger_mode == "wake" and not wake_authorized:
            raise ValueError("Wake 需要显式授权；请确认允许该订阅自动唤醒本会话")
        edges = self.repo.collab_edges.list(collaboration_id)
        sources = list(dict.fromkeys(source_session_ids or []))
        if not sources:
            sources = list(dict.fromkeys(
                edge.source_session_id for edge in edges
                if edge.target_session_id == subscriber_session_id
            ))
        if not sources:
            raise ValueError("该会话没有可订阅的入边来源")
        for source_id in sources:
            if source_id not in members or source_id == subscriber_session_id:
                raise ValueError("订阅来源必须是同一协作中的其他会话")
            if not any(
                edge.source_session_id == source_id and edge.target_session_id == subscriber_session_id
                for edge in edges
            ):
                raise ValueError(f"会话 {source_id} 没有指向订阅者的有向边")

        allowed_kinds = {
            "session_status", "turn_started", "turn_finished", "delivery",
            "collaboration", "tool_call", "tool_result", "task",
        }
        kinds = list(dict.fromkeys(event_kinds or []))
        unknown = [kind for kind in kinds if kind not in allowed_kinds]
        if unknown:
            raise ValueError(f"不支持订阅的事件类型：{', '.join(unknown)}")

        if cursor_seq is None:
            if from_time:
                cursor_seq = self.repo.events.seq_for_time(from_time)
            else:
                cursor_seq = self.repo.events.latest_seq()
        explicit_start = bool(from_time) or cursor_seq is not None and cursor_seq != self.repo.events.latest_seq()
        sub = SessionSubscription(
            id=new_id("sub"),
            subscriber_session_id=subscriber_session_id,
            collaboration_id=collaboration_id,
            source_session_ids=sources,
            event_kinds=kinds,
            filter=dict(filters or {}),
            trigger_mode=trigger_mode,
            cursor_seq=max(0, int(cursor_seq)),
            batch_window_ms=max(0, int(batch_window_ms)),
            max_events_per_wake=max(1, int(max_events_per_wake)),
            max_wakes_per_minute=max(1, int(max_wakes_per_minute)),
            cooldown_s=max(0, int(cooldown_s)),
            max_chain_depth=max(0, int(max_chain_depth)),
            max_inbox_pending=max(1, int(max_inbox_pending)),
            priority=int(priority),
            expires_at=expires_at,
        )
        self.repo.subscriptions.create(sub)
        if trigger_mode == "wake":
            self.repo.subscriptions.grant_wake(
                sub.id, granted_by="user", reason="会话订阅面板显式授权"
            )
        if explicit_start:
            self.runtime.subscriptions.backfill(sub.id)
        self.event_bus.emit(
            "subscription", subscriber_session_id,
            status="created", subscription_id=sub.id,
            collaboration_id=collaboration_id, trigger_mode=trigger_mode,
        )
        return sub

    def list_subscriptions(self, session_id: str | None = None) -> list[SessionSubscription]:
        return self.repo.subscriptions.list(subscriber_session_id=session_id)

    def set_subscription_enabled(self, subscription_id: str, enabled: bool) -> None:
        sub = self.repo.subscriptions.get(subscription_id)
        if sub is None:
            raise KeyError("订阅不存在")
        self.repo.subscriptions.set_enabled(subscription_id, enabled)
        self.event_bus.emit(
            "subscription", sub.subscriber_session_id,
            status="resumed" if enabled else "paused", subscription_id=subscription_id,
        )

    def delete_subscription(self, subscription_id: str) -> None:
        self.repo.subscriptions.delete(subscription_id)

    def subscription_status(self, session_id: str) -> dict[str, Any]:
        return self.runtime.subscriptions.status_for_session(session_id)

    def subscription_inbox(self, session_id: str, *, limit: int = 100):
        return self.repo.inbox.list_for_session(session_id, limit=limit)

    def active_collaborations(self, session_id: str) -> list[Collaboration]:
        return self.repo.collaborations.active_for_session_all(session_id)

    def peer_signals(
        self,
        session_id: str,
        target_session_id: str | None = None,
        *,
        collaboration_id: str | None = None,
    ) -> list[dict[str, Any]]:
        return self.runtime.peer_signals(
            session_id, target_session_id=target_session_id, collaboration_id=collaboration_id
        )

    def signals_for_session(
        self, session_id: str, collaboration_id: str | None = None
    ) -> list[dict[str, Any]]:
        return self.runtime.signals_for_session(
            session_id, collaboration_id=collaboration_id
        )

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

    # ---- tasks (moved to TaskService in R2.2) ----------------------------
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
        return self.services.task.create_task(
            title=title, goal=goal, owner_session_id=owner_session_id,
            session_ids=session_ids, constraints=constraints, budget=budget,
            acceptance=acceptance, status=status,
        )

    def get_task(self, task_id: str) -> Task | None:
        return self.services.task.get_task(task_id)

    def list_tasks(self, *, status: str | None = None, session_id: str | None = None) -> list[Task]:
        return self.services.task.list_tasks(status=status, session_id=session_id)

    def task_sessions(self, task_id: str) -> list[str]:
        return self.services.task.task_sessions(task_id)

    def task_usage(self, task_id: str) -> dict[str, int]:
        return self.services.task.task_usage(task_id)

    def task_turns(self, task_id: str):
        return self.services.task.task_turns(task_id)

    def task_deliveries(self, task_id: str):
        return self.services.task.task_deliveries(task_id)

    def task_budget(self, task_id: str):
        return self.services.task.task_budget(task_id)

    def task_budget_events(self, task_id: str):
        return self.services.task.task_budget_events(task_id)

    def tasks_needing_recovery(self):
        return self.services.task.tasks_needing_recovery()

    def pause_task(self, task_id: str, reason: str = "用户暂停任务") -> Task:
        return self.services.task.pause_task(task_id, reason)

    async def resume_task(
        self,
        task_id: str,
        *,
        budget_action: str | None = None,
        budget_percent: int = 50,
    ) -> Task:
        return await self.services.task.resume_task(
            task_id, budget_action=budget_action, budget_percent=budget_percent
        )

    def cancel_task(self, task_id: str, reason: str = "用户取消任务") -> Task:
        return self.services.task.cancel_task(task_id, reason)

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

    # ---- uncertain turn verification -------------------------------------
    def pending_turn_verifications(self) -> list[dict[str, Any]]:
        return self.repo.turns.list_turn_verifications("pending")

    def resolve_turn_verification(
        self, turn_id: str, status: str, *, note: str | None = None
    ) -> None:
        self.repo.turns.resolve_turn_verification(
            turn_id, status=status, resolved_by="user", note=note
        )
        self.event_bus.emit(
            "turn_verification", None, status=status, turn_id=turn_id, note=note,
        )

    # ---- supervisor (moved to SupervisionService in R2.2) -----------------
    def list_supervisors(self) -> list[dict[str, Any]]:
        return self.services.supervision.list_supervisors()

    def create_supervisor(self, **kwargs) -> dict[str, Any]:
        return self.services.supervision.create_supervisor(**kwargs)

    def update_supervisor(self, supervisor_id: str, **changes) -> dict[str, Any]:
        return self.services.supervision.update_supervisor(supervisor_id, **changes)

    def delete_supervisor(self, supervisor_id: str) -> None:
        self.services.supervision.delete_supervisor(supervisor_id)

    def supervisor_alerts(self, supervisor_id: str | None = None, limit: int = 100):
        return self.services.supervision.supervisor_alerts(
            supervisor_id=supervisor_id, limit=limit
        )

    def supervisor_digest(self, supervisor_id: str, target_session_id: str | None = None) -> str:
        return self.services.supervision.supervisor_digest(supervisor_id, target_session_id)

    def is_supervisor_session(self, session_id: str) -> bool:
        return self.services.supervision.is_supervisor_session(session_id)

    def supervisor_for_session(self, session_id: str) -> dict[str, Any] | None:
        return self.services.supervision.supervisor_for_session(session_id)

    def send_supervisor_question(
        self, session_id: str, question: str, target_session_id: str | None = None,
    ) -> None:
        self.services.supervision.send_supervisor_question(
            session_id, question, target_session_id
        )

    # ---- memory (moved to MemoryDomainService in R2.2) -------------------
    @staticmethod
    def memory_space_scope(space: dict[str, Any]) -> str:
        return MemoryDomainService.memory_space_scope(space)

    @staticmethod
    def _content_hash(content: str) -> str:
        return MemoryDomainService._content_hash(content)

    def _render_memory_entries(self, entries: list[dict[str, Any]]) -> str:
        return self.services.memory._render_memory_entries(entries)

    def _candidate_memory_spaces(self, session_id: str) -> list[dict[str, Any]]:
        return self.services.memory._candidate_memory_spaces(session_id)

    async def list_memory_records(self, scope_prefix: str | None = None):
        return await self.services.memory.list_memory_records(scope_prefix)

    async def read_memory(self, scope: str, name: str = "MEMORY.md"):
        return await self.services.memory.read_memory(scope, name)

    def _check_memory_editable(self, scope: str) -> None:
        self.services.memory._check_memory_editable(scope)

    async def write_memory(self, scope: str, content: str, name: str = "MEMORY.md"):
        return await self.services.memory.write_memory(scope, content, name)

    async def delete_memory(self, scope: str, name: str = "MEMORY.md") -> bool:
        return await self.services.memory.delete_memory(scope, name)

    async def memory_context(self, *, session_id: str, task_id: str | None = None) -> str:
        return await self.services.memory.memory_context(session_id=session_id, task_id=task_id)

    def memory_authorized(self, session_id: str) -> bool:
        return self.services.memory.memory_authorized(session_id)

    def memory_scope_choices(self) -> list[tuple[str, str]]:
        return self.services.memory.memory_scope_choices()

    def ensure_memory_space(
        self,
        kind: str,
        owner_id: str | None = None,
        name: str | None = None,
        workgroup_id: str | None = None,
    ) -> dict[str, Any]:
        return self.services.memory.ensure_memory_space(
            kind, owner_id=owner_id, name=name, workgroup_id=workgroup_id
        )

    def list_memory_spaces(self, kind: str | None = None) -> list[dict[str, Any]]:
        return self.services.memory.list_memory_spaces(kind=kind)

    def get_memory_space(self, space_id: str) -> dict[str, Any] | None:
        return self.services.memory.get_memory_space(space_id)

    def archive_memory_space(self, space_id: str) -> None:
        self.services.memory.archive_memory_space(space_id)

    def list_memory_entries(
        self,
        space_id: str,
        *,
        query: str | None = None,
        kind: str | None = None,
        include_deleted: bool = False,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        return self.services.memory.list_memory_entries(
            space_id, query=query, kind=kind,
            include_deleted=include_deleted, limit=limit, offset=offset,
        )

    def read_memory_entry(self, entry_id: str) -> dict[str, Any] | None:
        return self.services.memory.read_memory_entry(entry_id)

    async def upsert_memory_entry(
        self,
        space_id: str,
        title: str,
        content: str,
        *,
        kind: str = "note",
        source: str = "auto",
        contributed_session_id: str | None = None,
        entry_id: str | None = None,
        actor_session_id: str | None = None,
    ) -> dict[str, Any]:
        return await self.services.memory.upsert_memory_entry(
            space_id, title, content, kind=kind, source=source,
            contributed_session_id=contributed_session_id,
            entry_id=entry_id, actor_session_id=actor_session_id,
        )

    async def delete_memory_entry(self, entry_id: str, *, hard: bool = False) -> None:
        await self.services.memory.delete_memory_entry(entry_id, hard=hard)

    async def restore_memory_entry(self, entry_id: str) -> dict[str, Any]:
        return await self.services.memory.restore_memory_entry(entry_id)

    def search_memory(self, query: str, *, space_kind: str | None = None) -> list[dict[str, Any]]:
        return self.services.memory.search_memory(query, space_kind=space_kind)

    def grant_memory_access(
        self,
        session_id: str,
        space_id: str,
        permission: str,
        mode: str,
        *,
        ttl_seconds: int | None = None,
        reason: str | None = None,
        granted_by: str = "user",
    ) -> dict[str, Any]:
        return self.services.memory.grant_memory_access(
            session_id, space_id, permission, mode,
            ttl_seconds=ttl_seconds, reason=reason, granted_by=granted_by,
        )

    def revoke_memory_access(
        self,
        *,
        grant_id: str | None = None,
        session_id: str | None = None,
        space_id: str | None = None,
        permission: str | None = None,
    ) -> int:
        return self.services.memory.revoke_memory_access(
            grant_id=grant_id, session_id=session_id,
            space_id=space_id, permission=permission,
        )

    def list_memory_grants(
        self,
        *,
        session_id: str | None = None,
        space_id: str | None = None,
        include_revoked: bool = False,
    ) -> list[dict[str, Any]]:
        return self.services.memory.list_memory_grants(
            session_id=session_id, space_id=space_id, include_revoked=include_revoked
        )

    def _effective_grant(self, session_id: str, space_id: str, permission: str) -> dict[str, Any] | None:
        return self.services.memory._effective_grant(session_id, space_id, permission)

    def prune_expired_memory_grants(self) -> int:
        return self.services.memory.prune_expired_memory_grants()

    def list_memory_access_log(
        self,
        *,
        session_id: str | None = None,
        space_id: str | None = None,
        action: str | None = None,
        limit: int = 200,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        return self.services.memory.list_memory_access_log(
            session_id=session_id, space_id=space_id, action=action,
            limit=limit, offset=offset,
        )

    async def inherit_memory_entries(
        self,
        from_space: str,
        to_space: str,
        *,
        entry_ids: list[str] | None = None,
        mode: str = "inherit",
        actor_session: str | None = None,
    ) -> dict[str, Any]:
        return await self.services.memory.inherit_memory_entries(
            from_space, to_space, entry_ids=entry_ids, mode=mode, actor_session=actor_session,
        )

    def add_workgroup_member(self, workgroup_id: str, session_id: str, role: str = "member") -> None:
        self.services.memory.add_workgroup_member(workgroup_id, session_id, role)

    def remove_workgroup_member(self, workgroup_id: str, session_id: str) -> None:
        self.services.memory.remove_workgroup_member(workgroup_id, session_id)

    def list_workgroup_members(
        self, workgroup_id: str, *, active_only: bool = True
    ) -> list[dict[str, Any]]:
        return self.services.memory.list_workgroup_members(workgroup_id, active_only=active_only)

    def memory_settings(self) -> dict[str, Any]:
        return self.services.memory.memory_settings()

    def update_memory_settings(self, *, auto_record: bool | None = None, **changes: Any) -> None:
        self.services.memory.update_memory_settings(auto_record=auto_record, **changes)

    async def record_turn_memory(
        self,
        *,
        session_id: str,
        turn_id: str,
        user_text: str,
        assistant_text: str,
        tool_names: list[str] | None = None,
    ) -> dict[str, Any] | None:
        return await self.services.memory.record_turn_memory(
            session_id=session_id, turn_id=turn_id, user_text=user_text,
            assistant_text=assistant_text, tool_names=tool_names,
        )

    async def _rebuild_projection(self, space: dict[str, Any]) -> None:
        await self.services.memory._rebuild_projection(space)

    # ---- settings -------------------------------------------------------
    def get_setting(self, key: str, default: str | None = None) -> str | None:
        return self.repo.settings.get(key, default)

    def set_setting(self, key: str, value: str) -> None:
        self.repo.settings.set(key, value)

    # ---- H1 harness: budget aggregation / guard diagnostics / settings ---
    # Read-only statistics and diagnostics. These carry no memory body; any
    # tool argument embedded in detail_json was redacted before persistence.

    def harness_budget_summary(
        self, scope_kind: str, scope_id: str, *, since: str | None = None,
    ) -> dict[str, Any]:
        from agent_workbench.runtime.budget import UsageAggregationService

        return UsageAggregationService(self.repo).usage_summary(scope_kind, scope_id, since=since)

    def harness_usage_by(
        self, scope_kind: str, scope_id: str, *,
        group_by: str = "provider", since: str | None = None,
    ) -> dict[str, dict[str, Any]]:
        from agent_workbench.runtime.budget import UsageAggregationService

        return UsageAggregationService(self.repo).usage_by(
            scope_kind, scope_id, group_by=group_by, since=since,
        )

    def harness_guard_events(
        self, session_id: str | None = None, turn_id: str | None = None, limit: int = 200,
    ) -> list[dict[str, Any]]:
        return self.repo.harness.guard_events(
            session_id=session_id, turn_id=turn_id, limit=limit
        )

    def harness_guard_settings(self) -> dict[str, Any]:
        """Guard thresholds as surfaced to diagnostics; persisted under engine `guard`."""
        stored = self.harness_settings_get("guard")
        policy = stored.get("policy") if isinstance(stored, dict) else None
        if not isinstance(policy, dict):
            policy = stored or {}
        defaults = {
            "enabled": True,
            "checkpoints_enabled": True,
            "max_steps": 40,
            "repeat_tool_threshold": 3,
            "no_progress_turns": 6,
            "repeat_window": 12,
        }
        defaults.update(policy)
        return defaults

    def update_harness_guard_settings(self, **changes: Any) -> dict[str, Any]:
        current = self.harness_guard_settings()
        allowed = {
            "enabled", "checkpoints_enabled", "max_steps",
            "repeat_tool_threshold", "no_progress_turns", "repeat_window",
        }
        for key, value in changes.items():
            if key not in allowed:
                continue
            current[key] = value
        self.harness_settings_set("guard", "policy", current)
        return self.harness_guard_settings()

    def harness_settings_get(self, engine: str) -> dict[str, Any]:
        return self.repo.harness.settings(engine)

    def harness_settings_set(self, engine: str, key: str, value: Any) -> None:
        self.repo.harness.set_setting(engine, key, value)

    # ---- H2 tool capability surface (moved to HarnessService in R2.1) -----

    def harness_tool_capabilities(self) -> dict[str, Any]:
        """Delegates to :class:`HarnessService`; signature frozen."""
        return self.services.harness.harness_tool_capabilities()

    def harness_index_status(self, session_id: str) -> dict[str, Any]:
        """Delegates to :class:`HarnessService`; signature frozen."""
        return self.services.harness.harness_index_status(session_id)

    # ---- H1 turn errors (read-only facade; names/signatures are frozen) ---

    def record_usage(
        self,
        *,
        session_id: str,
        provider: str | None = None,
        model: str | None = None,
        usage: dict[str, Any] | None = None,
        task_id: str | None = None,
    ) -> None:
        """Persist one real usage record under session / provider / model scopes.

        No usage at all means no row: empty or missing usage must not produce a
        fabricated zero record. The same run is projected onto every dimension
        the entities carry; aggregation stays in the query layer.
        """
        if not usage:
            return
        from agent_workbench.runtime.budget import UsageAggregationService

        svc = UsageAggregationService(self.repo)
        svc.record_usage(
            scope_kind="session", scope_id=session_id, session_id=session_id,
            task_id=task_id, provider=provider, model=model, usage=usage,
        )
        if provider:
            svc.record_usage(
                scope_kind="provider", scope_id=provider, session_id=session_id,
                task_id=task_id, provider=provider, model=model, usage=usage,
            )
        if provider and model:
            svc.record_usage(
                scope_kind="model", scope_id=f"{provider}:{model}", session_id=session_id,
                task_id=task_id, provider=provider, model=model, usage=usage,
            )

    def list_turn_errors(self, session_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        limit = max(1, int(limit))
        if session_id:
            return self.repo.turn_errors.list_recent_for_session(session_id, limit)
        return self.repo.turn_errors.list_recent(limit)

    def latest_turn_error(self, session_id: str) -> dict[str, Any] | None:
        """Delegates to :class:`HarnessService`; signature frozen."""
        return self.services.harness.latest_turn_error(session_id)




