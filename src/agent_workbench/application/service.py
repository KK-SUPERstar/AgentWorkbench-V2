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
from agent_workbench.domain.entities import (
    AgentProfile,
    Collaboration,
    ExternalEffect,
    ModelConfig,
    Session,
    SessionSubscription,
    Task,
)
from agent_workbench.domain.enums import DEFAULT_PERMISSIONS, SessionStatus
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
        # Probing is an explicit user action; keep the provider SDK out of the
        # GUI startup import path.
        from agent_workbench.providers.probe import probe_model

        key = api_key or self.credentials.load(config.credential_ref)
        result = await probe_model(config, key)
        if result.ok:
            merged = dict(config.capabilities or {})
            merged.update(result.capabilities)
            config.capabilities = merged
            if self.repo.models.get(config.id):
                self.repo.models.update(config)
        return result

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
        model = self.repo.models.get(model_config_id)
        if model is None:
            raise KeyError("模型配置不存在")
        if adapter_type not in ("pydantic_ai", "codex", "web_playwright"):
            raise ValueError("可用路线：API Agent、Native Agent（Codex）、Web Agent")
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
        model = self.repo.models.get(agent.model_config_id)
        if model is None:
            raise KeyError("模型配置不存在")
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
        if not workspace_path:
            return None
        path = Path(workspace_path).expanduser().resolve()
        path.mkdir(parents=True, exist_ok=True)
        if not path.is_dir():
            raise ValueError("工作目录不是目录")
        return str(path)

    # ---- sessions -------------------------------------------------------
    CODEX_MODEL_ID = "codex-app-server"
    WEB_MODEL_ID = "web-browser"

    def ensure_codex_model(self) -> ModelConfig:
        """A bookkeeping row only: Codex brings its own model and auth.

        sessions.model_config_id is NOT NULL, so the native route needs a
        stable placeholder instead of loosening the schema for one adapter.
        """
        existing = self.repo.models.get(self.CODEX_MODEL_ID)
        if existing is not None:
            return existing
        config = ModelConfig(
            id=self.CODEX_MODEL_ID,
            display_name="Codex（ChatGPT 账号）",
            provider="codex",
            base_url="",
            model_id="codex",
            credential_ref=None,
            context_limit=0,
            max_output=0,
            timeout_s=3600.0,
            capabilities={"route": "native", "owned_by": "codex-app-server"},
        )
        self.repo.models.create(config)
        return config

    def ensure_web_model(self) -> ModelConfig:
        """Bookkeeping row for web sessions; the model lives inside the web page."""
        existing = self.repo.models.get(self.WEB_MODEL_ID)
        if existing is not None:
            return existing
        config = ModelConfig(
            id=self.WEB_MODEL_ID,
            display_name="Web（浏览器账号）",
            provider="web",
            base_url="",
            model_id="web-session",
            credential_ref=None,
            context_limit=0,
            max_output=0,
            timeout_s=600.0,
            capabilities={"route": "web", "owned_by": "browser-profile"},
        )
        self.repo.models.create(config)
        return config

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

    def list_sessions(self, *, include_archived: bool = False, search: str = "") -> list[Session]:
        return self.repo.sessions.list(include_archived=include_archived, search=search)

    def get_session(self, session_id: str) -> Session | None:
        return self.repo.sessions.get(session_id)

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
        agent = self.repo.agents.get(agent_id) if agent_id else None
        if agent_id and agent is None:
            raise KeyError("Agent 不存在")
        if agent is not None and agent.archived:
            raise ValueError("归档 Agent 不能创建新会话")

        # A Session cannot silently change adapter type: that is a runtime
        # boundary owned by the Agent profile. Without an Agent, the explicit
        # legacy value is still honored.
        resolved_adapter = agent.adapter_type if agent is not None else (adapter_type or "pydantic_ai")
        if resolved_adapter not in ("pydantic_ai", "codex", "web_playwright"):
            raise ValueError("可用路线：API Agent、Native Agent（Codex）、Web Agent；A2A 仅保留")

        web_account = None
        if resolved_adapter == "codex":
            model = self.ensure_codex_model()
            model_config_id = model.id
        elif resolved_adapter == "web_playwright":
            from agent_workbench.adapters.web_profiles import WebAccountStore

            if not web_account_id:
                raise ValueError("Web Agent 必须选择一个 Web 账号")
            web_account = WebAccountStore().get(web_account_id)
            if web_account is None:
                raise ValueError("所选 Web 账号不存在")
            model = self.ensure_web_model()
            model_config_id = model.id
        else:
            requested_model_id = model_config_id or (agent.model_config_id if agent else "")
            model = self.repo.models.get(requested_model_id)
            if model is None:
                raise KeyError("模型配置不存在")
            model_config_id = model.id

        workspace = self._resolve_workspace(
            workspace_path if workspace_path is not None else (agent.default_workspace if agent else None)
        )
        if resolved_adapter == "codex" and not workspace:
            raise ValueError("Native Agent 必须绑定工作目录：Codex 在该目录里读写与执行命令")
        if resolved_adapter == "web_playwright" and not workspace:
            raise ValueError("Web Agent 必须绑定工作目录：本地工具只在该目录内执行")

        base_permissions = dict(agent.permissions if agent else DEFAULT_PERMISSIONS)
        perms = dict(base_permissions)
        if permissions:
            for key, value in permissions.items():
                enabled = bool(value)
                if enabled and not bool(base_permissions.get(key, False)) and not allow_permission_elevation:
                    raise ValueError(
                        f"权限提升需要独立授权：Agent 默认未开启 {key}，Session 不能直接放宽"
                    )
                if enabled or bool(base_permissions.get(key, False)):
                    perms[key] = enabled
        if not workspace and (perms.get("write") or perms.get("terminal")):
            raise ValueError("开启写入或终端权限前必须选择工作目录")

        overrides = dict(session_overrides or {})
        if system_prompt.strip():
            overrides.setdefault("system_prompt_append", system_prompt.strip())
        if model_config_id and agent and model_config_id != agent.model_config_id:
            overrides.setdefault("model_config_id", model_config_id)
        if workspace_path:
            overrides.setdefault("workspace_path", workspace)
        if permissions:
            overrides.setdefault("permissions", dict(permissions))
        if tool_policy:
            overrides.setdefault("tool_policy", dict(tool_policy))

        effective_tool_policy = dict(agent.tool_policy if agent else {})
        if tool_policy:
            effective_tool_policy.update(tool_policy)
        effective_tool_policy.update(dict(overrides.get("tool_policy") or {}))
        effective_scope = memory_scope or (agent.memory_scope if agent else "session")
        if effective_scope not in ("session", "agent", "workspace", "collaboration"):
            raise ValueError("memory_scope 必须是 session/agent/workspace/collaboration")

        effective_prompt = agent.system_prompt if agent else ""
        append = str(overrides.get("system_prompt_append") or "").strip()
        if append:
            effective_prompt = (effective_prompt.rstrip() + "\n\n" + append).strip()

        default_name = f"Web · {web_account.label}" if web_account is not None else "未命名会话"
        session_name = name.strip() or default_name

        # Backward compatibility: old callers that know nothing about Agents
        # still get a private Legacy Agent, never a null agent_id.
        if agent is None:
            agent = AgentProfile(
                id=new_id("agent"),
                name=f"{session_name} 的配置",
                role="worker",
                model_config_id=model.id,
                adapter_type=resolved_adapter,
                system_prompt=effective_prompt,
                tool_policy=effective_tool_policy,
                permissions=perms,
                default_workspace=workspace,
                memory_scope=effective_scope,
            )
            self.repo.agents.create(agent)

        session = Session(
            id=new_id("sess"),
            name=session_name,
            model_config_id=model.id,
            model_snapshot=model.snapshot(),
            workspace_path=workspace,
            system_prompt=effective_prompt,
            permissions=perms,
            memory_enabled=memory_enabled,
            status=SessionStatus.IDLE.value,
            adapter_type=resolved_adapter,
            agent_id=agent.id,
            agent_snapshot=agent.snapshot(),
            session_overrides=overrides,
            tool_policy=effective_tool_policy,
            memory_scope=effective_scope,
        )
        self.repo.sessions.create(session)
        if permissions and allow_permission_elevation:
            for key, value in permissions.items():
                if bool(value) and not bool(base_permissions.get(key, False)):
                    self.repo.sessions.grant_permission(
                        session.id, key, granted_by="user",
                        reason="创建会话时显式允许权限提升",
                    )
        if web_account is not None:
            from agent_workbench.adapters.web_profiles import WebSessionStore

            WebSessionStore().bind(session.id, web_account.id)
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
        self.repo.subscriptions.disable_for_session(session_id)
        self.event_bus.emit("session_archived", session_id)

    def unarchive_session(self, session_id: str, *, restore_subscriptions: bool = False) -> None:
        self.repo.sessions.set_archived(session_id, False)
        if restore_subscriptions:
            self.repo.subscriptions.restore_for_session(session_id)
            self.event_bus.emit("subscription", session_id, status="watching")
        self.event_bus.emit("session_updated", session_id)

    def delete_session(self, session_id: str) -> None:
        self.repo.subscriptions.delete_for_session(session_id)
        self.repo.sessions.delete(session_id)
        try:
            # Keep the Codex thread map from growing forever; the thread itself
            # stays in Codex and can still be resumed from the Codex app.
            from agent_workbench.adapters.codex_native import CodexThreadStore

            CodexThreadStore().clear(session_id)
        except Exception:
            pass
        try:
            from agent_workbench.adapters.web_profiles import WebSessionStore

            WebSessionStore().clear(session_id)
        except Exception:
            pass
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

    async def resume_task(
        self,
        task_id: str,
        *,
        budget_action: str | None = None,
        budget_percent: int = 50,
    ) -> Task:
        """Resume a Task.

        A budget-blocked Task requires an explicit user action: ``extend`` to
        raise the caps, ``remove`` to clear this Task's caps, or ``cancel`` to
        end it. There is no implicit permanent bypass.
        """
        task = self.repo.tasks.get(task_id)
        if task is None:
            raise KeyError("任务不存在")
        blocked = bool(task.progress.get("budget_blocked"))
        if blocked and budget_action is None:
            report = self.runtime.budget.evaluate(task_id)
            reason = report.reason() if report is not None else "任务预算已超限"
            raise ValueError(reason + "；请选择追加预算、解除限制或结束任务")
        if budget_action == "extend":
            return await self.runtime.resume_task_with_budget(
                task_id, percent=budget_percent,
            )
        if budget_action == "remove":
            return await self.runtime.resume_task_without_budget(task_id)
        if budget_action == "cancel":
            return self.cancel_task(task_id, "用户因预算超限结束任务")
        if budget_action not in (None, ""):
            raise ValueError(f"未知预算处理动作：{budget_action}")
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
