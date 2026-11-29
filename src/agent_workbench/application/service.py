from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import Any

from agent_workbench.config import (
    DEFAULT_MAX_CONCURRENT_INFERENCE,
    conversations_db_path,
    db_path,
    ensure_dirs,
)
from agent_workbench.domain.entities import Collaboration, ModelConfig, Session
from agent_workbench.domain.enums import DEFAULT_PERMISSIONS, SessionStatus
from agent_workbench.providers.probe import ProbeResult, probe_model
from agent_workbench.runtime.conversation import ConversationManager
from agent_workbench.runtime.events import EventBus
from agent_workbench.runtime.execution_recorder import ExecutionEventRecorder
from agent_workbench.runtime.manager import RuntimeManager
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
    ):
        self.repo = repo
        self.credentials = credentials
        self.conversations = conversations
        self.event_bus = event_bus
        self.runtime = runtime
        self.execution_recorder = execution_recorder or ExecutionEventRecorder(repo, event_bus)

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
        runtime = RuntimeManager(
            repo=repo,
            credentials=credentials,
            event_bus=event_bus,
            conversations=conversations,
            max_concurrent_inference=max_concurrent,
        )
        return cls(
            repo=repo,
            credentials=credentials,
            conversations=conversations,
            event_bus=event_bus,
            runtime=runtime,
        )

    async def start(self) -> None:
        await self.runtime.start()

    async def shutdown(self) -> None:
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

    # ---- settings -------------------------------------------------------
    def get_setting(self, key: str, default: str | None = None) -> str | None:
        return self.repo.settings.get(key, default)

    def set_setting(self, key: str, value: str) -> None:
        self.repo.settings.set(key, value)
