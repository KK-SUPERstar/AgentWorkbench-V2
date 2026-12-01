from __future__ import annotations

import dataclasses
import hashlib
import json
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
    utc_now,
)
from agent_workbench.domain.enums import DEFAULT_PERMISSIONS, SessionStatus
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
from agent_workbench.tools.registry import default_registry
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

    # ---- models ---------------------------------------------------------
    def list_models(self, *, enabled_only: bool = False) -> list[ModelConfig]:
        return self.repo.models.list(enabled_only=enabled_only)

    # Codex/Web sessions store a bookkeeping row in `models` because
    # sessions.model_config_id is NOT NULL. Those rows are route placeholders,
    # not API models: offering them to an API Agent is exactly the route
    # cross-wiring that let a session claim one adapter and run another.
    ROUTE_PLACEHOLDER_PROVIDERS = frozenset({"codex", "web"})

    def is_route_placeholder(self, model: ModelConfig | None) -> bool:
        if model is None:
            return False
        if model.provider in self.ROUTE_PLACEHOLDER_PROVIDERS:
            return True
        if str(model.id) in (self.CODEX_MODEL_ID, self.WEB_MODEL_ID):
            return True
        return str((model.capabilities or {}).get("route") or "") in {"native", "web"}

    def list_api_models(self, *, enabled_only: bool = True) -> list[ModelConfig]:
        """Only the rows a pydantic_ai session can actually run."""
        return [
            model
            for model in self.list_models(enabled_only=enabled_only)
            if not self.is_route_placeholder(model)
        ]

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
            if self.is_route_placeholder(model):
                # Guards the UI too: an API route must never bind the Codex/Web
                # placeholder row, or the session would claim one adapter and
                # be handed another at run time.
                raise ValueError("该模型行属于 Codex / Web 路线占位，不能用于 API Agent")
            model_config_id = model.id

        workspace = self._resolve_workspace(
            workspace_path if workspace_path is not None else (agent.default_workspace if agent else None)
        )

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
        if not workspace and resolved_adapter in ("codex", "web_playwright"):
            # 允许创建但显式降级：文件/命令任务在执行时明确失败，不静默落到进程 cwd。
            overrides.setdefault("workspace_required", True)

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
            if session.adapter_type == "pydantic_ai" and self.is_route_placeholder(model):
                raise ValueError("该模型行属于 Codex / Web 路线占位，不能用于 API Agent")
            session.model_snapshot = model.snapshot()
        workspace_changed = (session.workspace_path or None) != (current.workspace_path or None)
        if workspace_changed:
            if current.status not in (SessionStatus.IDLE.value, SessionStatus.FAILED.value):
                raise ValueError("会话繁忙，请等待当前任务结束后再切换工作目录")
        if session.workspace_path:
            path = Path(session.workspace_path).expanduser().resolve()
            path.mkdir(parents=True, exist_ok=True)
            session.workspace_path = str(path)
        else:
            session.workspace_path = None
        if workspace_changed:
            # 换根 / 清空都要撤销写与终端授权，不能残留「无目录 + 提权」组合。
            self._revoke_workspace_scoped_permissions(session)
        if not session.workspace_path and (session.permissions.get("write") or session.permissions.get("terminal")):
            raise ValueError("开启写入或终端权限前必须选择工作目录")
        updated = self.repo.sessions.update(session)
        self.event_bus.emit("session_updated", session.id, session=dataclasses.asdict(updated))
        return updated

    # ---- workspace binding & permissions -------------------------------
    _BUSY_STATUSES = (SessionStatus.RUNNING.value, SessionStatus.QUEUED.value, SessionStatus.TOOL.value)
    _WORKSPACE_SCOPED_PERMISSIONS = ("write", "terminal")

    def _revoke_workspace_scoped_permissions(self, session: Session) -> list[str]:
        """Revoke write/terminal grants and reset those flags to Agent defaults.

        Shared by workspace switch, workspace removal and session update so the
        revoke logic exists in exactly one place.
        """
        revoked: list[str] = []
        agent = self.repo.agents.get(session.agent_id) if session.agent_id else None
        defaults = dict(agent.permissions) if agent else dict(DEFAULT_PERMISSIONS)
        for perm in self._WORKSPACE_SCOPED_PERMISSIONS:
            if session.permissions.get(perm, False):
                self.repo.sessions.revoke_permission(session.id, perm)
                revoked.append(perm)
            session.permissions[perm] = bool(defaults.get(perm, False))
        return revoked

    def set_session_workspace(
        self,
        session_id: str,
        workspace_path: str | None,
        *,
        reason: str | None = None,
    ) -> Session:
        current = self.repo.sessions.get(session_id)
        if current is None:
            raise KeyError("会话不存在")
        if current.status in self._BUSY_STATUSES:
            raise ValueError("会话繁忙，请等待当前任务结束后再切换工作目录")
        previous = current.workspace_path
        target = self._resolve_workspace(workspace_path)
        revoked: list[str] = []
        if previous != target:
            revoked = self._revoke_workspace_scoped_permissions(current)
        current.workspace_path = target
        updated = self.repo.sessions.update(current)
        self.event_bus.emit(
            "session_workspace_changed", session_id,
            workspace_path=target, previous=previous, revoked=revoked, reason=reason,
        )
        return updated

    def session_permission_grants(self, session_id: str) -> list[dict[str, Any]]:
        return self.repo.sessions.list_permissions(session_id)

    def authorize_session_permission(
        self,
        session_id: str,
        permission: str,
        *,
        reason: str | None = None,
    ) -> Session:
        current = self.repo.sessions.get(session_id)
        if current is None:
            raise KeyError("会话不存在")
        if permission not in DEFAULT_PERMISSIONS:
            raise ValueError(f"未知权限：{permission}")
        if permission in self._WORKSPACE_SCOPED_PERMISSIONS and not current.workspace_path:
            raise ValueError("请先选择项目工作区")
        self.repo.sessions.grant_permission(session_id, permission, granted_by="user", reason=reason)
        perms = dict(current.permissions)
        perms[permission] = True
        current.permissions = perms
        updated = self.repo.sessions.update(current)
        self.event_bus.emit(
            "session_permission_granted", session_id, permission=permission, reason=reason,
        )
        return updated

    def revoke_session_permission(self, session_id: str, permission: str) -> Session:
        current = self.repo.sessions.get(session_id)
        if current is None:
            raise KeyError("会话不存在")
        self.repo.sessions.revoke_permission(session_id, permission)
        perms = dict(current.permissions)
        perms[permission] = False
        current.permissions = perms
        updated = self.repo.sessions.update(current)
        self.event_bus.emit("session_permission_revoked", session_id, permission=permission)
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

    def _check_memory_editable(self, scope: str) -> None:
        if scope.startswith("session-") and self.repo.db.scalar(
            "SELECT 1 FROM session_deletions WHERE session_id=?", (scope.removeprefix("session-"),)
        ):
            raise ValueError("会话正在删除或已删除")

    async def write_memory(self, scope: str, content: str, name: str = "MEMORY.md"):
        async with self.deletions.lock:
            self._check_memory_editable(scope)
            return await self.memory.write(scope, content, name)

    async def delete_memory(self, scope: str, name: str = "MEMORY.md") -> bool:
        async with self.deletions.lock:
            self._check_memory_editable(scope)
            return await self.memory.delete(scope, name)

    async def memory_context(self, *, session_id: str, task_id: str | None = None) -> str:
        """Policy-gated memory block injected into a run.

        Only spaces holding a valid read grant for the session are included,
        ordered workgroup > project > session. Every candidate space is
        decided through ``MemoryAccessPolicy``; denials are audited.
        """
        spaces = self._candidate_memory_spaces(session_id)
        labels = {"workgroup": "工作组记忆", "project": "项目记忆", "session": "会话记忆"}
        sections: list[str] = []
        for space in spaces:
            decision = self.memory_policy.decide(
                session_id, space["id"], READ,
                audit_action="inject", source="inject",
            )
            if not decision.allowed:
                continue
            entries = self.repo.memory.entries.list_active(space["id"])
            if not entries:
                continue
            body = self._render_memory_entries(entries)
            if body.strip():
                sections.append(f"## {labels[space['kind']]}\n{body}")
        return "\n\n".join(sections)

    def memory_authorized(self, session_id: str) -> bool:
        """Whether the session holds any unexpired read grant (capability gate)."""
        return self.memory_policy.any_read_grant(session_id)

    def memory_scope_choices(self) -> list[tuple[str, str]]:
        choices = [(self.memory.project_scope, "项目记忆")]
        for session in self.repo.sessions.list(include_archived=True):
            choices.append((self.memory.session_scope(session.id), f"会话：{session.name}"))
        for task in self.repo.tasks.list(limit=100):
            choices.append((self.memory.task_scope(task.id), f"共享任务：{task.title[:40]}"))
        return choices

    # ---- long-term memory M0: spaces / entries / grants / audit ---------
    #
    # NOTE: these service methods are the only sanctioned memory control
    # surface. They are deliberately NOT registered as Agent tools: the Agent
    # cannot grant, revoke, migrate, inherit, export or delete its own memory.

    @staticmethod
    def memory_space_scope(space: dict[str, Any]) -> str:
        return f"{space['kind']}-{space['id']}"

    @staticmethod
    def _content_hash(content: str) -> str:
        return hashlib.sha1(content.strip().encode("utf-8")).hexdigest()

    def _render_memory_entries(self, entries: list[dict[str, Any]]) -> str:
        blocks: list[str] = []
        for entry in entries:
            title = (entry.get("title") or "").strip()
            body = (entry.get("content") or "").strip()
            if not body:
                continue
            blocks.append(f"### {title}\n{body}" if title else body)
        return "\n\n".join(blocks)[:MAX_INJECT_CHARS]

    def _candidate_memory_spaces(self, session_id: str) -> list[dict[str, Any]]:
        """Active spaces eligible for injection, ordered workgroup > project > session."""
        spaces: list[dict[str, Any]] = []
        project = self.ensure_memory_space("project")
        spaces.append(project)
        session_space = self.ensure_memory_space("session", owner_id=session_id)
        spaces.append(session_space)
        for workgroup_id in self.repo.memory.workgroups.active_workgroups_for_session(session_id):
            space = self.repo.memory.spaces.get(workgroup_id)
            if space is not None and space["status"] == "active":
                spaces.append(space)
        order = {"workgroup": 0, "project": 1, "session": 2}
        spaces.sort(key=lambda s: order.get(s["kind"], 9))
        # De-duplicate by id, preserving order.
        seen: set[str] = set()
        unique: list[dict[str, Any]] = []
        for space in spaces:
            if space["id"] not in seen:
                seen.add(space["id"])
                unique.append(space)
        return unique

    # -- spaces -----------------------------------------------------------

    def ensure_memory_space(
        self,
        kind: str,
        owner_id: str | None = None,
        name: str | None = None,
        workgroup_id: str | None = None,
    ) -> dict[str, Any]:
        if kind not in SPACE_KINDS:
            raise ValueError("记忆空间类型必须是 session / project / workgroup")
        if kind == "session":
            if not owner_id:
                raise ValueError("会话空间需要 owner_id")
            space_id = owner_id
        elif kind == "project":
            space_id = owner_id or self.repo.settings.get("project_id", "default") or "default"
        else:
            space_id = owner_id or workgroup_id
            if not space_id:
                raise ValueError("工作组空间需要标识")
        return self.repo.memory.spaces.upsert(
            space_id, kind,
            owner_id=owner_id or space_id,
            name=name,
            workgroup_id=workgroup_id or (space_id if kind == "workgroup" else None),
        )

    def list_memory_spaces(self, kind: str | None = None) -> list[dict[str, Any]]:
        return self.repo.memory.spaces.list(kind=kind)

    def get_memory_space(self, space_id: str) -> dict[str, Any] | None:
        return self.repo.memory.spaces.get(space_id)

    def archive_memory_space(self, space_id: str) -> None:
        space = self.repo.memory.spaces.get(space_id)
        if space is None:
            raise KeyError("记忆空间不存在")
        self.repo.memory.spaces.archive(space_id)
        # Archiving revokes every grant on the space; history entries stay.
        revoked = self.repo.memory.grants.revoke(space_id=space_id)
        self.repo.memory.access_log.add(
            session_id=None, space_id=space_id, action="revoke",
            reason=f"空间归档，撤销 {revoked} 条授权", source="policy",
        )

    # -- entries ----------------------------------------------------------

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
        return self.repo.memory.entries.list(
            space_id, query=query, kind=kind, include_deleted=include_deleted,
            limit=limit, offset=offset,
        )

    def read_memory_entry(self, entry_id: str) -> dict[str, Any] | None:
        entry = self.repo.memory.entries.get(entry_id)
        if entry is not None:
            self.repo.memory.access_log.add(
                session_id=None, space_id=entry["space_id"], action="read",
                entry_id=entry_id, reason="人工读取条目", source="user",
            )
        return entry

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
        space = self.repo.memory.spaces.get(space_id)
        if space is None:
            raise KeyError("记忆空间不存在")
        actor = actor_session_id or contributed_session_id
        decision = self.memory_policy.decide(
            actor, space_id, WRITE, reason="写入记忆条目", source=source,
        )
        if not decision.allowed:
            raise PermissionError(decision.reason)

        content = content.strip()
        if not content:
            raise ValueError("记忆内容不能为空")
        digest = self._content_hash(content)
        now_entry: dict[str, Any] | None = None
        if entry_id:
            now_entry = self.repo.memory.entries.get(entry_id)
            if now_entry is not None and now_entry["space_id"] != space_id:
                raise ValueError("条目不属于该空间")

        if now_entry is not None:
            self.repo.memory.entries.update(
                now_entry["id"], title=title.strip() or None,
                content=content, content_hash=digest,
            )
            entry = self.repo.memory.entries.get(now_entry["id"])
        else:
            entry = self.repo.memory.entries.create({
                "id": new_id("ment"),
                "space_id": space_id,
                "kind": kind,
                "title": title.strip() or None,
                "content": content,
                "source": source,
                "contributed_session_id": contributed_session_id,
                "content_hash": digest,
                "lineage_id": None,
            })
        self.repo.memory.access_log.add(
            session_id=actor, space_id=space_id, action="write",
            entry_id=entry["id"], reason=f"source={source}", source=source,
        )
        await self._rebuild_projection(space)
        return entry  # type: ignore[return-value]

    async def delete_memory_entry(self, entry_id: str, *, hard: bool = False) -> None:
        entry = self.repo.memory.entries.get(entry_id)
        if entry is None:
            return
        if hard:
            self.repo.memory.entries.hard_delete(entry_id)
            action = "delete"
            reason = "永久删除条目"
        else:
            self.repo.memory.entries.soft_delete(entry_id)
            action = "delete"
            reason = "软删除条目"
        self.repo.memory.access_log.add(
            session_id=None, space_id=entry["space_id"], action=action,
            entry_id=entry_id, reason=reason, source="user",
        )
        space = self.repo.memory.spaces.get(entry["space_id"])
        if space is not None:
            await self._rebuild_projection(space)

    async def restore_memory_entry(self, entry_id: str) -> dict[str, Any]:
        entry = self.repo.memory.entries.get(entry_id)
        if entry is None:
            raise KeyError("条目不存在")
        self.repo.memory.entries.restore(entry_id)
        self.repo.memory.access_log.add(
            session_id=None, space_id=entry["space_id"], action="read",
            entry_id=entry_id, reason="恢复已删除条目", source="user",
        )
        space = self.repo.memory.spaces.get(entry["space_id"])
        if space is not None:
            await self._rebuild_projection(space)
        return self.repo.memory.entries.get(entry_id)  # type: ignore[return-value]

    def search_memory(self, query: str, *, space_kind: str | None = None) -> list[dict[str, Any]]:
        if not query or not query.strip():
            return []
        return self.repo.memory.entries.search(query, space_kind=space_kind)

    # -- grants -----------------------------------------------------------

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
        if self.repo.sessions.get(session_id) is None:
            raise KeyError("会话不存在")
        if self.repo.memory.spaces.get(space_id) is None:
            raise KeyError("记忆空间不存在")
        if permission not in PERMISSIONS:
            raise ValueError("授权权限必须是 read / write")
        if mode not in MODES:
            raise ValueError("授权模式必须是 once / timed / persistent")
        expires_at: str | None = None
        if mode == MODE_TIMED:
            if ttl_seconds is None or int(ttl_seconds) <= 0:
                raise ValueError("限时授权必须提供正的 ttl_seconds")
            from datetime import datetime, timezone

            expires_at = (
                datetime.now(timezone.utc).timestamp() + int(ttl_seconds)
            )
            expires_at = datetime.fromtimestamp(
                expires_at, tz=timezone.utc
            ).isoformat(timespec="milliseconds")
        grant = self.repo.memory.grants.upsert(
            grant_id=new_id("mgrant"), session_id=session_id, space_id=space_id,
            permission=permission, mode=mode, expires_at=expires_at,
            granted_by=granted_by, reason=reason,
        )
        self.repo.memory.access_log.add(
            session_id=session_id, space_id=space_id, action="grant",
            reason=reason or f"{permission}/{mode}", source=granted_by,
        )
        return grant

    def revoke_memory_access(
        self,
        *,
        grant_id: str | None = None,
        session_id: str | None = None,
        space_id: str | None = None,
        permission: str | None = None,
    ) -> int:
        affected = self.repo.memory.grants.list(
            session_id=session_id, space_id=space_id, permission=permission,
            include_revoked=False,
        )
        if grant_id:
            affected = [g for g in affected if g["id"] == grant_id]
        count = self.repo.memory.grants.revoke(
            grant_id=grant_id, session_id=session_id,
            space_id=space_id, permission=permission,
        )
        for grant in affected:
            self.repo.memory.access_log.add(
                session_id=grant["session_id"], space_id=grant["space_id"],
                action="revoke", reason="人工撤销授权", source="user",
            )
        return count

    def list_memory_grants(
        self,
        *,
        session_id: str | None = None,
        space_id: str | None = None,
        include_revoked: bool = False,
    ) -> list[dict[str, Any]]:
        return self.repo.memory.grants.list(
            session_id=session_id, space_id=space_id, include_revoked=include_revoked,
        )

    def _effective_grant(self, session_id: str, space_id: str, permission: str) -> dict[str, Any] | None:
        return self.memory_policy.effective_grant(session_id, space_id, permission)

    def prune_expired_memory_grants(self) -> int:
        """Revoke grants past their expiry (service maintenance, not an Agent tool)."""
        return self.repo.memory.grants.prune_expired(now_iso=utc_now())

    # -- audit ------------------------------------------------------------

    def list_memory_access_log(
        self,
        *,
        session_id: str | None = None,
        space_id: str | None = None,
        action: str | None = None,
        limit: int = 200,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        return self.repo.memory.access_log.list(
            session_id=session_id, space_id=space_id, action=action,
            limit=limit, offset=offset,
        )

    # -- inheritance / migration ------------------------------------------

    async def inherit_memory_entries(
        self,
        from_space: str,
        to_space: str,
        *,
        entry_ids: list[str] | None = None,
        mode: str = "inherit",
        actor_session: str | None = None,
    ) -> dict[str, Any]:
        if mode not in ("inherit", "transfer", "merge"):
            raise ValueError("继承模式必须是 inherit / transfer / merge")
        src = self.repo.memory.spaces.get(from_space)
        dst = self.repo.memory.spaces.get(to_space)
        if src is None or dst is None:
            raise KeyError("源或目标记忆空间不存在")
        candidates = self.repo.memory.entries.list(from_space, include_deleted=False)
        if entry_ids:
            wanted = set(entry_ids)
            candidates = [e for e in candidates if e["id"] in wanted]

        result: dict[str, Any] = {"copied": 0, "skipped": 0, "transferred": 0, "entries": []}
        for src_entry in candidates:
            digest = src_entry["content_hash"] or self._content_hash(src_entry["content"])
            if mode == "merge" and self.repo.memory.entries.content_hash_exists(to_space, digest):
                result["skipped"] += 1
                continue
            new_entry = self.repo.memory.entries.create({
                "id": new_id("ment"),
                "space_id": to_space,
                "kind": src_entry["kind"],
                "title": src_entry["title"],
                "content": src_entry["content"],
                "source": "inherit" if mode == "inherit" else "migrate",
                "contributed_session_id": src_entry["contributed_session_id"],
                "content_hash": digest,
                "lineage_id": src_entry["id"],
            })
            self.repo.memory.access_log.add(
                session_id=actor_session, space_id=to_space,
                action="inherit" if mode == "inherit" else "migrate",
                entry_id=new_entry["id"], reason=f"mode={mode}", source="inherit",
            )
            result["copied"] += 1
            result["entries"].append(new_entry["id"])
            if mode == "transfer":
                self.repo.memory.entries.soft_delete(src_entry["id"])
                self.repo.memory.access_log.add(
                    session_id=actor_session, space_id=from_space, action="delete",
                    entry_id=src_entry["id"], reason="transfer 后源条目软删", source="inherit",
                )
                result["transferred"] += 1
        await self._rebuild_projection(dst)
        if mode == "transfer":
            await self._rebuild_projection(src)
        return result

    # -- workgroups -------------------------------------------------------

    def add_workgroup_member(self, workgroup_id: str, session_id: str, role: str = "member") -> None:
        if self.repo.sessions.get(session_id) is None:
            raise KeyError("会话不存在")
        self.ensure_memory_space("workgroup", owner_id=workgroup_id)
        self.repo.memory.workgroups.add_member(workgroup_id, session_id, role)

    def remove_workgroup_member(self, workgroup_id: str, session_id: str) -> None:
        self.repo.memory.workgroups.remove_member(workgroup_id, session_id)
        # Leaving revokes the member's grants on that workgroup space; history
        # entries and the membership row (left_at) are preserved.
        self.repo.memory.grants.revoke(space_id=workgroup_id, session_id=session_id)
        self.repo.memory.access_log.add(
            session_id=session_id, space_id=workgroup_id, action="revoke",
            reason="退出工作组，撤销记忆授权", source="policy",
        )

    def list_workgroup_members(
        self, workgroup_id: str, *, active_only: bool = True
    ) -> list[dict[str, Any]]:
        return self.repo.memory.workgroups.list_members(workgroup_id, active_only=active_only)

    # -- settings (service-only; never registered as Agent tools) -------

    def memory_settings(self) -> dict[str, Any]:
        settings = {"auto_record": True}
        settings.update(self.repo.memory.settings.all())
        return settings

    def update_memory_settings(self, *, auto_record: bool | None = None, **changes: Any) -> None:
        if auto_record is not None:
            self.repo.memory.settings.set("auto_record", bool(auto_record))
        for key, value in changes.items():
            self.repo.memory.settings.set(key, value)

    # -- automatic turn recording (Runtime-owned, deterministic) ----------

    async def record_turn_memory(
        self,
        *,
        session_id: str,
        turn_id: str,
        user_text: str,
        assistant_text: str,
        tool_names: list[str] | None = None,
    ) -> dict[str, Any] | None:
        """Persist one deterministic turn summary into the session's own space.

        Owned by the Runtime: the session space is decided here, the Agent
        cannot pick a target space, and no grant is created (the entry stays
        invisible to injection until a human grants read access). No upstream
        model is called; the digest is a fixed structured summary.

        Returns the created entry, or ``None`` when auto-record is disabled.
        Callers catch failures and only surface an error event; a write failure
        must not block turn finalization.
        """
        if not self.memory_settings().get("auto_record", True):
            return None
        space = self.ensure_memory_space("session", owner_id=session_id)

        user_lines = (user_text or "").strip().splitlines()
        title_line = user_lines[0].strip() if user_lines else ""
        title = title_line[:60] or "本轮对话"
        user_first = (user_lines[0].strip() if user_lines else "")[:300]
        assistant = (assistant_text or "").strip()
        assistant_part = assistant[:500] if assistant else "（本轮无文本输出）"
        tools = ", ".join(dict.fromkeys(str(t) for t in (tool_names or []))) or "无"
        content = (
            f"turn_id: {turn_id}\n"
            f"用户诉求：{user_first}\n"
            f"助手回复：{assistant_part}\n"
            f"本轮工具：{tools}"
        )[:1200]

        return await self.upsert_memory_entry(
            space["id"], title, content,
            kind="turn_summary", source="auto",
            contributed_session_id=session_id, actor_session_id=session_id,
        )

    # -- legacy projection sync -------------------------------------------

    async def _rebuild_projection(self, space: dict[str, Any]) -> None:
        """Render entries into the legacy official-store projection (best effort)."""
        entries = self.repo.memory.entries.list_active(space["id"])
        body = self._render_memory_entries(entries)
        scope = self.memory_space_scope(space)
        try:
            if body.strip():
                await self.memory.write(scope, body)
            else:
                await self.memory.delete(scope)
        except Exception:  # noqa: BLE001 - projection is a cache, never block the write
            pass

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
        sql = "SELECT * FROM harness_guard_events WHERE 1=1"
        params: list[Any] = []
        if session_id:
            sql += " AND session_id=?"
            params.append(session_id)
        if turn_id:
            sql += " AND turn_id=?"
            params.append(turn_id)
        sql += " ORDER BY at DESC, rowid DESC LIMIT ?"
        params.append(max(1, int(limit)))
        rows = self.repo.db.query(sql, params)
        events: list[dict[str, Any]] = []
        for row in rows:
            try:
                detail = json.loads(row["detail_json"]) if row["detail_json"] else {}
            except (TypeError, ValueError):
                detail = {}
            events.append({
                "id": row["id"],
                "session_id": row["session_id"],
                "turn_id": row["turn_id"],
                "kind": row["kind"],
                "tool_name": row["tool_name"],
                "fingerprint": row["fingerprint"],
                "count": int(row["count"] or 1),
                "detail": detail,
                "at": row["at"],
            })
        return events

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
        rows = self.repo.db.query(
            "SELECT key, value_json, updated_at FROM harness_settings WHERE engine=?",
            (engine,),
        )
        result: dict[str, Any] = {}
        for row in rows:
            try:
                result[row["key"]] = json.loads(row["value_json"])
            except (TypeError, ValueError):
                result[row["key"]] = None
        return result

    def harness_settings_set(self, engine: str, key: str, value: Any) -> None:
        self.repo.db.execute(
            """
            INSERT INTO harness_settings(engine, key, value_json, updated_at)
            VALUES (?,?,?,?)
            ON CONFLICT(engine, key) DO UPDATE SET
                value_json=excluded.value_json, updated_at=excluded.updated_at
            """,
            (engine, key, json.dumps(value, ensure_ascii=False, separators=(",", ":")), utc_now()),
        )

    # ---- H2 tool capability surface --------------------------------------

    def harness_tool_capabilities(self) -> dict[str, Any]:
        """Registered tools and sources, with executability kept explicit.

        The UI must never present a registered-but-unavailable source as a
        working switch, so counts are computed separately and every row keeps
        its own ``executable`` flag and ``boundary`` text.
        """
        registry = default_registry()
        tools = registry.describe()
        sources = [dataclasses.asdict(source) for source in registry.sources()]
        executable = [tool for tool in tools if tool["executable"]]
        return {
            "items": tools,
            "sources": sources,
            "counts": {
                "registered": len(tools),
                "executable": len(executable),
                "local_executable": sum(1 for tool in executable if tool["source"] == "local"),
                "sources": len(sources),
                "unavailable_sources": sum(1 for source in sources if not source["executable"]),
            },
        }

    def harness_index_status(self, session_id: str) -> dict[str, Any]:
        """Index coverage plus live build state for one session's workspace."""
        from agent_workbench.tools.file_index import index_for

        session = self.repo.sessions.get(session_id)
        if session is None:
            raise KeyError(f"session not found: {session_id}")
        workspace = session.workspace_path
        if not workspace:
            return {
                "available": False,
                "reason": "workspace_not_set",
                "session_id": session_id,
                "index": None,
                "build": None,
            }
        index = index_for(workspace)
        status = index.status()
        return {
            "available": True,
            "session_id": session_id,
            "workspace": workspace,
            "index": status,
            "build": self.runtime.index_builder.state_for(workspace),
        }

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
            rows = self.repo.db.query(
                "SELECT * FROM turn_errors WHERE session_id=? "
                "ORDER BY created_at DESC, rowid DESC LIMIT ?",
                (session_id, limit),
            )
        else:
            rows = self.repo.db.query(
                "SELECT * FROM turn_errors ORDER BY created_at DESC, rowid DESC LIMIT ?",
                (limit,),
            )
        return [self.repo.turn_errors._row(r) for r in rows]

    def latest_turn_error(self, session_id: str) -> dict[str, Any] | None:
        return self.repo.turn_errors.latest_for_session(session_id)
