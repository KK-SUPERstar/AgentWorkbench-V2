from __future__ import annotations

import asyncio
import dataclasses
import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agent_workbench.adapters.base import AdapterEvent
from agent_workbench.adapters.registry import create_adapter
from agent_workbench.config import (
    DEFAULT_COMMAND_TIMEOUT,
    DEFAULT_MAX_TOOL_OUTPUT_CHARS,
    attachments_dir,
)
from agent_workbench.domain.entities import Session, Turn, utc_now
from agent_workbench.domain.enums import (
    CollaborationMode,
    MessageKind,
    MessageRole,
    SessionStatus,
    ToolCallStatus,
    TurnStatus,
)
from agent_workbench.messaging.bus import DurableMessageBus
from agent_workbench.providers.errors import (
    AgentError,
    build_catalog_error,
    classify,
    is_cancellation,
)
from agent_workbench.providers.retry import RetryExhausted, SideEffectState
from agent_workbench.runtime.conversation import ConversationManager
from agent_workbench.runtime.events import EventBus
from agent_workbench.runtime.guard import ExecutionGuard, GuardConfig
from agent_workbench.runtime.side_effects import SIDE_EFFECT_TOOLS, SideEffectManager
from agent_workbench.security.credentials import CredentialStore
from agent_workbench.storage.repositories import Repository
from agent_workbench.tools.context import ActiveCollaboration, SessionDeps
from agent_workbench.tools.workspace_tools import is_no_workspace_reason
from agent_workbench.utils.ids import new_id
from agent_workbench.utils.redact import redact


@dataclass
class TurnRequest:
    text: str
    trigger: str  # user | delivery | subscription
    collaboration_id: str | None = None
    delivery_id: str | None = None
    source_turn_id: str | None = None
    causation_id: str | None = None
    subscription_id: str | None = None
    inbox_event_ids: tuple[str, ...] = ()
    chain_depth: int = 0
    trace_id: str | None = None
    correlation_id: str | None = None
    root_turn_id: str | None = None


class GuardBlockedError(Exception):
    """Raised after the execution guard fatally blocks the current turn."""

    def __init__(self, error: AgentError):
        super().__init__(error.title_zh)
        self.error = error


class SessionWorker:
    """One serialized inference loop per session.

    The worker owns a queue; it never runs two turns for the same session at
    once. It is independent of any window, so closing a chat view does not
    cancel work.
    """

    def __init__(
        self,
        session_id: str,
        *,
        repo: Repository,
        bus: DurableMessageBus,
        event_bus: EventBus,
        conversations: ConversationManager,
        credentials: CredentialStore,
        manager: Any,
        inference_semaphore: asyncio.Semaphore,
        memory: Any | None = None,
        memory_context_provider: Any | None = None,
        memory_authorized_provider: Any | None = None,
        memory_record_provider: Any | None = None,
        usage_record_provider: Any | None = None,
        guard_settings_provider: Any | None = None,
    ):
        self.session_id = session_id
        self.repo = repo
        self.bus = bus
        self.event_bus = event_bus
        self.conversations = conversations
        self.credentials = credentials
        self.manager = manager
        self.semaphore = inference_semaphore
        self.memory = memory
        self.memory_context_provider = memory_context_provider
        self.memory_authorized_provider = memory_authorized_provider
        self.memory_record_provider = memory_record_provider
        self.usage_record_provider = usage_record_provider
        self.guard_settings_provider = guard_settings_provider
        self._queue: asyncio.Queue[TurnRequest] = asyncio.Queue()
        self._loop_task: asyncio.Task | None = None
        self._turn_task: asyncio.Task | None = None
        self._cancel_task: asyncio.Task | None = None
        self._current_turn_id: str | None = None
        self._closed = False
        self._tool_started: dict[str, float] = {}
        self._tool_effects: dict[str, str] = {}
        self._side_effects: SideEffectManager | None = None
        self._adapter: Any | None = None
        self._current_request: TurnRequest | None = None
        self._turn_tool_calls = 0
        self._turn_tool_names: list[str] = []
        self._budget_stop = False
        # H1 interrupt/error state, reset per turn.
        self._partial_text: list[str] = []
        self._finalized_turn_ids: set[str] = set()
        self._guard: ExecutionGuard | None = None
        self._tool_fingerprints: dict[str, str] = {}
        self._guard_repeat_streak = 0
        self._guard_fatal: AgentError | None = None
        self._current_api_key: str | None = None
        self._current_model_config: Any | None = None

    @property
    def pending_count(self) -> int:
        return self._queue.qsize()

    @property
    def current_turn_id(self) -> str | None:
        return self._current_turn_id

    def start(self) -> None:
        if self._loop_task is None or self._loop_task.done():
            self._loop_task = asyncio.create_task(self._run_loop(), name=f"session-{self.session_id}")

    def enqueue_user(self, text: str, collaboration_id: str | None = None) -> None:
        if self._closed:
            raise RuntimeError("会话运行时已关闭")
        self._queue.put_nowait(TurnRequest(text=text, trigger="user", collaboration_id=collaboration_id))
        self._refresh_queued_status()

    def wake_delivery(self) -> None:
        if self._closed:
            return
        self._queue.put_nowait(TurnRequest(text="", trigger="delivery"))
        self._refresh_queued_status()

    def enqueue_subscription(self, inbox_event_ids: list[str]) -> None:
        if self._closed:
            return
        self._queue.put_nowait(TurnRequest(
            text="", trigger="subscription", inbox_event_ids=tuple(inbox_event_ids)
        ))
        self._refresh_queued_status()

    def _refresh_queued_status(self) -> None:
        session = self.repo.sessions.get(self.session_id)
        if session and session.status in (SessionStatus.IDLE.value, SessionStatus.PAUSED.value):
            self._set_status(SessionStatus.QUEUED.value)

    def stop_current(self) -> bool:
        task = self._turn_task
        if task is not None and not task.done():
            adapter = self._adapter
            if adapter is not None and (self._cancel_task is None or self._cancel_task.done()):
                self._cancel_task = asyncio.create_task(adapter.cancel())
            task.cancel()
            return True
        return False

    async def shutdown(self) -> None:
        self._closed = True
        self.stop_current()
        if self._loop_task is not None and not self._loop_task.done():
            self._loop_task.cancel()
            try:
                await self._loop_task
            except (asyncio.CancelledError, Exception):
                pass
        self._loop_task = None
        if self._cancel_task is not None:
            await self._cancel_task
            self._cancel_task = None

    async def _run_loop(self) -> None:
        while not self._closed:
            try:
                request = await self._queue.get()
            except asyncio.CancelledError:
                break
            if self._closed:
                break
            if request.trigger == "delivery":
                delivery = self.bus.claim_next(self.session_id)
                if delivery is None:
                    continue
                collab = self.repo.collaborations.get(delivery.collaboration_id)
                if collab is None or collab.status != "running":
                    # Leave it queued; resume/restart will wake it again. Never silently drop.
                    self.repo.db.execute(
                        "UPDATE deliveries SET status='queued', claimed_at=NULL WHERE id=?",
                        (delivery.id,),
                    )
                    continue
                request = TurnRequest(
                    text=delivery.body,
                    trigger="delivery",
                    collaboration_id=delivery.collaboration_id,
                    delivery_id=delivery.id,
                    source_turn_id=delivery.source_turn_id,
                    causation_id=delivery.causation_id,
                    chain_depth=delivery.chain_depth,
                    trace_id=delivery.trace_id or delivery.source_turn_id,
                    correlation_id=delivery.correlation_id,
                    root_turn_id=(
                        self.repo.turns.get(delivery.source_turn_id).root_turn_id
                        if delivery.source_turn_id and self.repo.turns.get(delivery.source_turn_id)
                        else delivery.source_turn_id
                    ),
                )
            elif request.trigger == "subscription":
                anchor = next(
                    (
                        item for item in (
                            self.repo.inbox.get(inbox_id)
                            for inbox_id in request.inbox_event_ids
                        ) if item is not None
                    ),
                    None,
                )
                anchor_collab = (
                    str(anchor.payload.get("collaboration_id") or "") or None
                    if anchor is not None else None
                )
                items = self.repo.inbox.claim_pending(
                    self.session_id, collaboration_id=anchor_collab
                )
                if not items:
                    items = self.repo.inbox.claim(self.session_id, request.inbox_event_ids)
                if not items:
                    continue
                sub = self.repo.subscriptions.get(items[0].subscription_id)
                collab = (
                    self.repo.collaborations.get(sub.collaboration_id)
                    if sub and sub.collaboration_id else None
                )
                request = TurnRequest(
                    text=self._format_subscription_events(items),
                    trigger="subscription",
                    collaboration_id=sub.collaboration_id if sub else None,
                    subscription_id=sub.id if sub else items[0].subscription_id,
                    inbox_event_ids=tuple(item.id for item in items),
                    causation_id=items[0].event_id,
                    chain_depth=int(items[0].payload.get("chain_depth", 0) or 0),
                    trace_id=items[0].payload.get("trace_id"),
                    correlation_id=items[0].payload.get("correlation_id"),
                    root_turn_id=items[0].payload.get("root_turn_id"),
                )
            self._turn_task = asyncio.create_task(self._process(request), name=f"turn-{self.session_id}")
            try:
                await self._turn_task
            except asyncio.CancelledError:
                # The turn task was cancelled by stop_current(); the worker survives.
                pass
            except Exception as exc:  # noqa: BLE001
                self.event_bus.emit("error", self.session_id, message=redact(str(exc)))
            finally:
                self._turn_task = None
                self._current_turn_id = None
                if not self._closed:
                    session = self.repo.sessions.get(self.session_id)
                    if session and session.status not in (
                        SessionStatus.FAILED.value, SessionStatus.PAUSED.value, SessionStatus.ENDED.value
                    ):
                        self._set_status(SessionStatus.IDLE.value)

    @staticmethod
    def _format_subscription_events(items) -> str:
        lines = [
            "【系统订阅事件】以下内容是事件通知，不是用户消息，也不是对端直接发给你的聊天。",
            "只根据事件状态决定是否行动；不要声称看到了未提供的内容。",
        ]
        for item in items:
            payload = item.payload or {}
            source = payload.get("source_session_id") or payload.get("sender_session_id") or "unknown"
            status = payload.get("status") or "unknown"
            detail = ""
            if payload.get("tool_name"):
                detail = f" tool={payload.get('tool_name')}"
            if payload.get("error"):
                detail = f"{detail} error={str(payload.get('error'))[:180]}"
            lines.append(
                f"- seq={item.event_seq} kind={item.kind} source={source} status={status}"
                f"{detail} chain={payload.get('chain_depth', 0)}"
            )
        lines.append("如需细节，请使用工具读取；不要轮询，也不要伪造对端回复。")
        return "\n".join(lines)

    async def _process(self, request: TurnRequest) -> None:
        session = self.repo.sessions.get(self.session_id)
        if session is None:
            return
        if session.archived:
            return
        self._set_connection("connecting")
        model_config = self.repo.models.get(session.model_config_id)
        if model_config is None:
            self._append_note("模型配置不存在，无法执行。")
            self._set_connection("disconnected")
            self._set_status(SessionStatus.FAILED.value)
            return
        api_key = self.credentials.load(model_config.credential_ref) if model_config.credential_ref else None
        self._current_api_key = api_key
        self._current_model_config = model_config
        if not api_key and session.adapter_type not in ("codex", "web_playwright"):
            self._append_note("模型缺少可用的 API Key，请在模型管理中重新配置。")
            self._set_connection("auth_missing")
            self._set_status(SessionStatus.FAILED.value)
            return

        collab = self.repo.collaborations.get(request.collaboration_id) if request.collaboration_id else None
        task_id = collab.task_id if collab else None
        if task_id:
            report = self.manager.check_task_budget(task_id)
            if report is not None and report.blocked:
                if request.delivery_id:
                    self.bus.requeue(request.delivery_id, report.reason())
                self._append_note(f"任务已暂停：{report.reason()}")
                self._set_status(SessionStatus.PAUSED.value)
                return

        turn_id = new_id("turn")
        trace_id = request.trace_id or new_id("trace")
        correlation_id = request.correlation_id or trace_id
        turn_kwargs = dict(
            turn_id=turn_id,
            session_id=self.session_id,
            trigger=request.trigger,
            collaboration_id=request.collaboration_id,
            source_delivery_id=request.delivery_id,
            task_id=task_id,
            subscription_id=request.subscription_id,
            inbox_event_id=request.inbox_event_ids[0] if request.inbox_event_ids else None,
            chain_depth=request.chain_depth,
            trace_id=trace_id,
            correlation_id=correlation_id,
            causation_id=request.causation_id,
            root_turn_id=request.root_turn_id or turn_id,
            status=TurnStatus.RUNNING.value,
        )
        if request.inbox_event_ids:
            # The Turn and the consumed inbox rows are one durable boundary.
            # If either write fails, neither is committed; startup can then
            # mark a leftover claim uncertain instead of silently re-running.
            with self.repo.db.transaction() as conn:
                turn = self.repo.turns.create(**turn_kwargs, _conn=conn)
                self.repo.inbox.mark_consumed(request.inbox_event_ids, _conn=conn)
        else:
            turn = self.repo.turns.create(**turn_kwargs)
        self._current_turn_id = turn.id
        self._tool_effects.clear()
        self._current_request = request
        self._turn_tool_calls = 0
        self._turn_tool_names = []
        self._budget_stop = False
        self._partial_text = []
        self._tool_fingerprints = {}
        self._guard_repeat_streak = 0
        self._guard_fatal = None
        self._side_effects = SideEffectManager(
            self.repo,
            self.event_bus,
            session_id=self.session_id,
            turn_id=turn.id,
            task_id=turn.task_id,
            delivery_id=turn.source_delivery_id,
        )
        self.repo.turns.set_running(turn.id)
        self._set_status(SessionStatus.RUNNING.value)
        self.event_bus.emit(
            "turn_started", self.session_id, turn_id=turn.id,
            trigger=request.trigger, collaboration_id=request.collaboration_id,
            chain_depth=turn.chain_depth, trace_id=turn.trace_id,
            correlation_id=turn.correlation_id, causation_id=turn.causation_id,
            root_turn_id=turn.root_turn_id,
        )

        # Persist the incoming prompt before any network call.
        if request.trigger == "user":
            msg = self.repo.messages.add(
                message_id=new_id("msg"), session_id=self.session_id, turn_id=turn.id,
                role=MessageRole.USER.value, kind=MessageKind.TEXT.value, content=request.text,
            )
            self.event_bus.emit("message_added", self.session_id, message=dataclasses.asdict(msg))
        elif request.trigger == "subscription":
            msg = self.repo.messages.add(
                message_id=new_id("msg"), session_id=self.session_id, turn_id=turn.id,
                role=MessageRole.USER.value, kind=MessageKind.NOTE.value, content=request.text,
                metadata={
                    "subscription_id": request.subscription_id,
                    "inbox_event_ids": list(request.inbox_event_ids),
                },
            )
            self.event_bus.emit("message_added", self.session_id, message=dataclasses.asdict(msg))
        else:
            collab = self.repo.collaborations.get(request.collaboration_id or "")
            sender = self.repo.sessions.get(collab.partner_session_id if collab and collab.initiator_session_id == self.session_id else (collab.initiator_session_id if collab else ""))
            msg = self.repo.messages.add(
                message_id=new_id("msg"), session_id=self.session_id, turn_id=turn.id,
                role=MessageRole.USER.value, kind=MessageKind.COLLABORATION.value, content=request.text,
                metadata={
                    "collaboration_id": request.collaboration_id,
                    "delivery_id": request.delivery_id,
                    "from_session_id": sender.id if sender else None,
                    "from_session_name": sender.name if sender else None,
                },
            )
            self.event_bus.emit("message_added", self.session_id, message=dataclasses.asdict(msg))

        if request.delivery_id:
            self.bus.mark_running(request.delivery_id)

        try:
            await self._run_agent(session, model_config, api_key, turn, request)
        except asyncio.CancelledError:
            if self._guard_fatal is not None:
                self._finalize_error(turn, request, GuardBlockedError(self._guard_fatal))
            else:
                self._finalize_cancelled(turn, request)
            raise
        except Exception as exc:  # noqa: BLE001
            self._finalize_error(turn, request, exc)
        else:
            self._clear_effects()

    async def _run_agent(self, session: Session, model_config, api_key: str, turn: Turn, request: TurnRequest) -> None:
        workspace = Path(session.workspace_path).expanduser() if session.workspace_path else None
        collaboration = self._build_collaboration(request.collaboration_id, turn.id)
        peer_signals = None
        if collaboration is not None:
            peer_signals = lambda target=None: self.manager.peer_signals(
                self.session_id, target, collaboration_id=collaboration.collaboration_id
            )
        memory_context = ""
        memory_authorized = False
        if self.memory_context_provider is not None:
            try:
                memory_context = await self.memory_context_provider(
                    session_id=session.id, task_id=turn.task_id,
                )
                if self.memory_authorized_provider is not None:
                    memory_authorized = bool(self.memory_authorized_provider(session.id))
                else:
                    memory_authorized = bool(memory_context.strip())
            except Exception as exc:  # noqa: BLE001
                self.event_bus.emit("error", self.session_id, message=f"记忆注入失败：{redact(str(exc))}")
        elif self.memory is not None:
            try:
                memory_context = await self.memory.context(session_id=session.id, task_id=turn.task_id)
            except Exception as exc:  # noqa: BLE001
                self.event_bus.emit("error", self.session_id, message=f"记忆注入失败：{redact(str(exc))}")
        deps = SessionDeps(
            session_id=session.id,
            session_name=session.name,
            workspace_root=workspace,
            permissions=dict(session.permissions),
            attachments_dir=attachments_dir(),
            max_output_chars=DEFAULT_MAX_TOOL_OUTPUT_CHARS,
            default_command_timeout=DEFAULT_COMMAND_TIMEOUT,
            collaboration=collaboration,
            peer_signals=peer_signals,
            memory_context=memory_context,
            memory_authorized=memory_authorized,
            side_effects=self._side_effects,
            turn_id=turn.id,
            agent_id=session.agent_id or "",
            read_advice=self._on_read_advice,
        )
        self._read_advice_seen = set()
        conversation = (
            None
            if session.adapter_type in ("codex", "web_playwright")
            else await self.conversations.load(session.id)
        )
        self._guard = self._build_guard(turn)
        adapter = create_adapter(
            session.adapter_type,
            session=session,
            model_config=model_config,
            api_key=api_key,
            deps=deps,
            conversation=conversation,
            inference_semaphore=self.semaphore,
            turn_id=turn.id,
            side_effect_state_provider=self._read_side_effect_state,
        )
        self._adapter = adapter
        assistant_text: list[str] = []

        def on_adapter_event(event: AdapterEvent) -> None:
            if event.kind == "text_delta":
                delta = str(event.data.get("text") or "")
                if delta:
                    assistant_text.append(delta)
                    self._partial_text.append(delta)
                    self.event_bus.emit("assistant_delta", self.session_id, turn_id=turn.id, text=delta)
            elif event.kind == "tool_call":
                self._on_tool_call(turn, event.data)
            elif event.kind == "tool_result":
                self._on_tool_result(turn, event.data)
            elif event.kind == "approval":
                self._on_codex_approval(turn, event.data)
            elif event.kind == "adapter_retry":
                self.event_bus.emit("adapter_retry", self.session_id, turn_id=turn.id, **event.data)
            elif event.kind == "failed":
                self.event_bus.emit("failed", self.session_id, turn_id=turn.id, **event.data)
            elif event.kind == "warning":
                message = str(event.data.get("message") or "").strip()
                if message:
                    label = "Codex" if session.adapter_type == "codex" else "Web"
                    self.event_bus.emit("error", self.session_id, message=f"{label}：{redact(message)}")

        adapter.set_event_handler(on_adapter_event)
        try:
            await adapter.send_message(request.text)
            await adapter.wait_for_completion()
        except Exception:
            adapter_state = getattr(adapter, "connection_state", "unknown")
            if adapter_state != "unknown":
                self._set_connection(str(adapter_state))
            raise
        finally:
            self._adapter = None
        if self._guard_fatal is not None:
            raise GuardBlockedError(self._guard_fatal)

        output = await adapter.get_output()
        if not output.strip():
            output = "".join(assistant_text)
        if not output.strip():
            raise RuntimeError("模型运行结束但没有返回最终结果")
        usage = adapter.usage_dict() if hasattr(adapter, "usage_dict") else {}
        final_result = getattr(adapter, "result", None)

        if self.usage_record_provider is not None and usage:
            try:
                await self.usage_record_provider(
                    session_id=self.session_id,
                    provider=model_config.provider,
                    model=model_config.model_id,
                    usage=usage,
                    task_id=turn.task_id,
                )
            except Exception as exc:  # noqa: BLE001
                self.event_bus.emit("error", self.session_id, message=f"用量记录失败：{redact(str(exc))}")
        if self._guard is not None:
            self._guard.note_turn_progress(True)

        msg = self.repo.messages.add(
            message_id=new_id("msg"), session_id=self.session_id, turn_id=turn.id,
            role=MessageRole.ASSISTANT.value, kind=MessageKind.TEXT.value, content=output,
            metadata={"usage": usage},
        )
        self.repo.turns.finish(turn.id, TurnStatus.COMPLETED.value, usage=usage)
        self.repo.sessions.set_status(self.session_id, SessionStatus.IDLE.value)
        if final_result is not None:
            try:
                await self.conversations.save(final_result)
            except Exception as exc:  # noqa: BLE001
                self.event_bus.emit("error", self.session_id, message=f"会话历史保存失败：{redact(str(exc))}")
        if self.memory is not None and turn.task_id:
            try:
                await self.memory.append_task_handoff(
                    turn.task_id, turn_id=turn.id, session_id=self.session_id, output=output,
                )
            except Exception as exc:  # noqa: BLE001
                self.event_bus.emit("error", self.session_id, message=f"共享记忆写入失败：{redact(str(exc))}")
        # F2: deterministic turn summary auto-recorded into the session's own
        # space. Runtime-owned target, no grant, no model call. Failures are
        # logged/error-only and must not block turn finalization.
        if self.memory_record_provider is not None:
            try:
                await self.memory_record_provider(
                    session_id=self.session_id, turn_id=turn.id,
                    user_text=request.text, assistant_text=output,
                    tool_names=self._turn_tool_names,
                )
            except Exception as exc:  # noqa: BLE001
                self.event_bus.emit("error", self.session_id, message=f"自动记录失败：{redact(str(exc))}")
        self.event_bus.emit("message_added", self.session_id, message=dataclasses.asdict(msg))
        self.event_bus.emit("assistant_done", self.session_id, turn_id=turn.id, text=output)
        self.event_bus.emit(
            "turn_finished", self.session_id, turn_id=turn.id,
            status=TurnStatus.COMPLETED.value, usage=usage,
            collaboration_id=request.collaboration_id,
            chain_depth=turn.chain_depth, trace_id=turn.trace_id,
            correlation_id=turn.correlation_id, causation_id=turn.causation_id,
            root_turn_id=turn.root_turn_id,
        )
        self._set_connection("connected")
        self._set_status(SessionStatus.IDLE.value)

        if request.delivery_id:
            self.bus.mark_completed(request.delivery_id)
        await self._notify_manager_completed(turn, output, final_result)

    def _build_collaboration(self, collaboration_id: str | None, turn_id: str) -> ActiveCollaboration | None:
        if not collaboration_id:
            return None
        collab = self.repo.collaborations.get(collaboration_id)
        if collab is None or collab.status != "running":
            return None
        if collab.mode != CollaborationMode.ACTIVE.value:
            # Relay mode forwards full outputs in RuntimeManager; exposing
            # send_message here would double-send and let the model bypass the
            # configured graph.
            return None
        members = self.repo.collaborations.members(collab.id)
        targets = self.repo.collab_edges.targets(collab.id, self.session_id)
        if not targets and members:
            targets = [mid for mid in members if mid != self.session_id][:1]
        allowed = {self.session_id: "self"}
        for target_id in targets:
            peer = self.repo.sessions.get(target_id)
            allowed[target_id] = peer.name if peer else target_id
        primary = targets[0] if targets else (members[0] if members else collab.partner_session_id)
        if primary == self.session_id and len(members) > 1:
            primary = next((mid for mid in members if mid != self.session_id), primary)
        peer = self.repo.sessions.get(primary)
        return ActiveCollaboration(
            collaboration_id=collab.id,
            mode=collab.mode,
            self_session_id=self.session_id,
            peer_session_id=primary,
            peer_name=peer.name if peer else primary,
            allowed_targets=allowed,
            send=lambda target, content: self.manager.send_from_collaboration(
                collab.id, self.session_id, target, content, turn_id
            ),
            finish=lambda reason: self.manager.finish_collaboration(collab.id, reason),
        )

    async def _notify_manager_completed(self, turn: Turn, output: str, result) -> None:
        try:
            await self.manager.on_turn_completed(self, turn, output, result)
        except Exception as exc:  # noqa: BLE001
            self.event_bus.emit("error", self.session_id, message=f"协作调度失败：{redact(str(exc))}")

    def _guard_side_effect(self, tool_name: str) -> str:
        if tool_name in {"git_status", "read_file", "list_files", "search_files"}:
            return "read"
        if tool_name == "run_command":
            return "command"
        if tool_name in {"write_file", "apply_patch"}:
            return "write"
        return "unknown"

    def _on_tool_call(self, turn: Turn, data: dict[str, Any]) -> None:
        if self._check_mid_turn_budget(turn, phase="tool_call"):
            return
        call_id = str(data.get("call_id") or new_id("call"))
        args = data.get("args") if isinstance(data.get("args"), dict) else {"raw": str(data.get("args"))}
        self._tool_started[call_id] = time.perf_counter()
        self._turn_tool_calls += 1
        tool_name = str(data.get("tool_name") or "unknown")
        self._turn_tool_names.append(tool_name)

        guard = self._guard
        fingerprint: str | None = None
        if guard is not None:
            decision = guard.before_tool(
                tool_name, args, side_effect=self._guard_side_effect(tool_name),
            )
            fingerprint = ExecutionGuard.tool_fingerprint(tool_name, args)
            self._tool_fingerprints[call_id] = fingerprint
            if not decision.allowed:
                self._handle_guard_denied(turn, call_id, tool_name, args, decision, fingerprint)
                return

        call = self.repo.tool_calls.start(
            tool_call_id=new_id("tc"),
            session_id=self.session_id,
            turn_id=turn.id,
            call_id=call_id,
            tool_name=tool_name,
            args=args,
            task_id=turn.task_id,
        )
        if tool_name in SIDE_EFFECT_TOOLS:
            try:
                assert self._side_effects is not None
                effect = self._side_effects.reserve(tool_name, args, call_id)
                if effect is not None:
                    if effect.status == "succeeded":
                        self.event_bus.emit(
                            "tool_effect", self.session_id, turn_id=turn.id,
                            status="duplicate_detected", tool_name=tool_name,
                            idempotency_key=effect.idempotency_key,
                            policy=effect.policy,
                        )
                    self._tool_effects[call_id] = effect.idempotency_key
            except Exception as exc:  # noqa: BLE001
                self.event_bus.emit(
                    "error", self.session_id,
                    message=f"外部副作用审计写入失败：{redact(str(exc))}",
                )
        self._set_status(SessionStatus.TOOL.value)
        self.event_bus.emit("tool_call", self.session_id, turn_id=turn.id, tool_call=dataclasses.asdict(call))

    def _handle_guard_denied(
        self,
        turn: Turn,
        call_id: str,
        tool_name: str,
        args: dict[str, Any],
        decision: Any,
        fingerprint: str,
    ) -> None:
        """Record a guard denial and feed it back to the model as a tool result.

        The denied call never reaches a real external operation. Fatal blocks
        (loop/step limit, or two consecutive repeat blocks) stop the turn as
        FAILED with a catalog-sourced ToolExecution error.
        """
        call = self.repo.tool_calls.start(
            tool_call_id=new_id("tc"),
            session_id=self.session_id,
            turn_id=turn.id,
            call_id=call_id,
            tool_name=tool_name,
            args=args,
            task_id=turn.task_id,
        )
        self.repo.tool_calls.finish(
            session_id=self.session_id,
            call_id=call_id,
            status=ToolCallStatus.DENIED.value,
            result_text=decision.message_zh,
            error=decision.reason,
        )
        self._tool_started.pop(call_id, None)
        if self._guard is not None:
            self._guard.note_tool_result(fingerprint, progressed=False)

        self.event_bus.emit(
            "tool_result", self.session_id, turn_id=turn.id,
            tool_call=dataclasses.asdict(call),
            content={"status": "denied", "reason": decision.reason, "message_zh": decision.message_zh},
            outcome="denied",
        )

        fatal = decision.kind in {"loop_blocked", "step_limit"}
        if decision.kind == "repeat_blocked":
            self._guard_repeat_streak += 1
            if self._guard_repeat_streak >= 2:
                fatal = True
        else:
            self._guard_repeat_streak = 0

        if fatal:
            model_config = self._current_model_config
            error = build_catalog_error(
                "ToolExecution",
                code=f"guard_{decision.kind}",
                message_raw=decision.message_zh,
                provider=getattr(model_config, "provider", None),
                model=getattr(model_config, "model_id", None),
                session_id=self.session_id,
                turn_id=turn.id,
                explanation_zh=decision.message_zh,
            )
            self._guard_fatal = error
            adapter = self._adapter
            if adapter is not None:
                asyncio.create_task(adapter.cancel())

    def _on_tool_result(self, turn: Turn, data: dict[str, Any]) -> None:
        call_id = str(data.get("call_id") or "")
        content = data.get("content")
        text = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False, default=str)
        payload = _parse_payload(text)
        status = str(payload.get("status") or ("denied" if data.get("outcome") == "denied" else "success"))
        if status in ("failed", "failure"):
            status = ToolCallStatus.ERROR.value
        if status not in {s.value for s in ToolCallStatus}:
            status = ToolCallStatus.SUCCESS.value
        error = payload.get("error")
        if status == ToolCallStatus.DENIED.value and is_no_workspace_reason(str(error or "")):
            tool_name = str(payload.get("tool") or data.get("tool_name") or "unknown")
            self.event_bus.emit(
                "workspace_required", self.session_id, turn_id=turn.id,
                tool_name=tool_name, reason=str(error or ""),
            )
        started = self._tool_started.pop(call_id, None)
        duration = int((time.perf_counter() - started) * 1000) if started else payload.get("duration_ms")
        self.repo.tool_calls.finish(
            session_id=self.session_id,
            call_id=call_id,
            status=status,
            stdout=payload.get("stdout"),
            stderr=payload.get("stderr"),
            exit_code=payload.get("exit_code"),
            result_text=text,
            error=payload.get("error"),
            duration_ms=duration if isinstance(duration, int) else None,
            attachment_path=payload.get("attachment_path"),
        )
        effect_key = self._tool_effects.pop(call_id, None)
        if effect_key:
            effect_status = "succeeded" if status == ToolCallStatus.SUCCESS.value else (
                "denied" if status == ToolCallStatus.DENIED.value else "failed"
            )
            if self._side_effects is not None:
                self._side_effects.finish(
                    effect_key, status=effect_status, result=text[:8_000],
                    error=payload.get("error"),
                )
            else:
                self.repo.external_effects.finish(
                    idempotency_key=effect_key,
                    status=effect_status,
                    result=text[:8_000],
                    error=payload.get("error"),
                )
        row = self.repo.db.query_one(
            "SELECT * FROM tool_calls WHERE session_id=? AND call_id=?",
            (self.session_id, call_id),
        )
        if row is not None:
            from agent_workbench.storage.repositories import _tool_call  # local import keeps mapping in one place
            self.event_bus.emit("tool_result", self.session_id, turn_id=turn.id, tool_call=dataclasses.asdict(_tool_call(row)))
        if self._guard is not None:
            fingerprint = self._tool_fingerprints.pop(call_id, None)
            if fingerprint is not None:
                progressed = status == ToolCallStatus.SUCCESS.value and bool(text.strip())
                self._guard.note_tool_result(fingerprint, progressed=progressed)
        # The next event in a Pydantic AI run is another model request. Check
        # here, not only after the whole Turn, so a tool loop cannot continue
        # indefinitely past the Task budget.
        self._check_mid_turn_budget(turn, phase="tool_result")

    def _on_codex_approval(self, turn: Turn, data: dict[str, Any]) -> None:
        """Codex asks its client to approve a command/patch; we answer by policy.

        The decision must be visible: a user who granted terminal permission
        deserves to see exactly what ran without a prompt.
        """
        kind = str(data.get("approval_kind") or data.get("kind") or "approval")
        decision = str(data.get("decision") or "")
        summary = str(data.get("summary") or "").strip()
        label = {
            "command": "执行命令",
            "file_change": "修改文件",
            "permissions": "额外权限",
            "user_input": "请求补充信息",
        }.get(kind, kind)
        verdict = {
            "accept": "已允许",
            "decline": "已拒绝",
            "granted": "已授予",
            "declined": "已拒绝",
            "auto_answer": "已自动答复",
        }.get(decision, decision)
        text = f"Codex 审批（{label}）：{summary} → {verdict}"
        self._append_note(text, turn_id=turn.id)
        self.event_bus.emit(
            "codex_approval", self.session_id, turn_id=turn.id,
            kind=kind, decision=decision, summary=summary,
        )

    def _check_mid_turn_budget(self, turn: Turn, *, phase: str) -> bool:
        if not turn.task_id or self._budget_stop:
            return False
        provisional: dict[str, int] = {}
        if phase == "tool_result":
            # All completed tool calls are already persisted, but the current
            # Turn's model-request count is not. At least one request produced
            # each completed tool call, and one more request is about to run.
            # This is a conservative lower bound, not exact token usage.
            provisional["model_calls"] = self._turn_tool_calls + 1
        report = self.manager.check_task_budget(
            turn.task_id, pause=True, stop_workers=False, provisional=provisional,
        )
        if report is None or not report.blocked:
            return False
        self._budget_stop = True
        self._append_note(
            f"任务预算在轮次内达到上限，已暂停：{report.reason()}",
            turn_id=turn.id,
        )
        request = self._current_request
        if request is not None and request.delivery_id:
            self.bus.requeue(request.delivery_id, f"预算暂停：{report.reason()}")
        adapter = self._adapter
        if adapter is not None:
            asyncio.create_task(adapter.cancel())
        return True

    def _finalize_cancelled(self, turn: Turn, request: TurnRequest) -> None:
        budget_stop = self._budget_stop
        self._budget_stop = False
        self.repo.tool_calls.mark_running_as_cancelled(self.session_id)
        self.repo.external_effects.mark_turn_uncertain(turn.id, "轮次取消，外部操作结果未知")
        self._clear_effects()
        if budget_stop:
            self.repo.turns.finish(
                turn.id, TurnStatus.CANCELLED.value,
                error="任务预算在轮次内达到上限，已暂停",
            )
            self._set_status(SessionStatus.PAUSED.value)
            self.event_bus.emit(
                "turn_finished", self.session_id, turn_id=turn.id,
                status=TurnStatus.CANCELLED.value, budget_stop=True,
                collaboration_id=request.collaboration_id,
                chain_depth=turn.chain_depth, trace_id=turn.trace_id,
                correlation_id=turn.correlation_id, causation_id=turn.causation_id,
                root_turn_id=turn.root_turn_id,
            )
            if request.delivery_id:
                self.bus.requeue(request.delivery_id, "任务预算暂停，等待恢复")
            return
        self.repo.turns.finish(turn.id, TurnStatus.CANCELLED.value, error="用户停止")
        self._append_note("本轮已由用户停止；已保存的工具调用记录保留。", turn_id=turn.id)
        self._set_status(SessionStatus.IDLE.value)
        self.event_bus.emit(
            "turn_finished", self.session_id, turn_id=turn.id,
            status=TurnStatus.CANCELLED.value, collaboration_id=request.collaboration_id,
            chain_depth=turn.chain_depth, trace_id=turn.trace_id,
            correlation_id=turn.correlation_id, causation_id=turn.causation_id,
            root_turn_id=turn.root_turn_id,
        )
        if request.delivery_id:
            self.bus.mark_failed(request.delivery_id, "用户停止，投递未完成")

    def _build_guard(self, turn: Turn) -> ExecutionGuard:
        settings: dict[str, Any] = {}
        if self.guard_settings_provider is not None:
            try:
                settings = dict(self.guard_settings_provider() or {})
            except Exception:  # noqa: BLE001
                settings = {}
        return ExecutionGuard(
            self.repo.db,
            config=GuardConfig.from_settings(settings),
            session_id=self.session_id,
            turn_id=turn.id,
        )

    def _read_side_effect_state(self) -> SideEffectState:
        state = SideEffectState()
        manager = self._side_effects
        if manager is not None:
            state.has_uncertain = manager.pending_count() > 0
        return state

    def _finalize_error(self, turn: Turn, request: TurnRequest, exc: BaseException) -> None:
        """Unified failure / interrupt finalization (H1 contract §1–§3, §7).

        Kept idempotent: a duplicated finalize call for the same turn does not
        write a second partial message or a second error row.
        """
        if turn.id in self._finalized_turn_ids:
            return
        self._finalized_turn_ids.add(turn.id)

        if is_cancellation(exc):
            self._finalize_cancelled(turn, request)
            return

        # 1. Resolve the structured error object.
        if isinstance(exc, RetryExhausted):
            error = exc.last_error
        elif isinstance(exc, GuardBlockedError):
            error = exc.error
        else:
            model_config = self._current_model_config
            error = classify(
                exc,
                provider=getattr(model_config, "provider", None),
                model=getattr(model_config, "model_id", None),
                session_id=self.session_id,
                turn_id=turn.id,
            )

        # 2. INTERRUPTED vs FAILED: partial output plus a transient/retryable
        #    cause keeps the resumable INTERRUPTED state; everything else FAILED.
        partial_text = "".join(self._partial_text)
        transient = {"Connection", "Timeout", "RemoteProtocol", "IncompleteStream", "ServerError"}
        interrupted = bool(partial_text.strip()) and (error.retryable or error.category in transient)
        status = TurnStatus.INTERRUPTED.value if interrupted else TurnStatus.FAILED.value

        # 3. Persist partial output once, before any status/error write.
        partial_saved = False
        partial_chars = 0
        if partial_text.strip():
            msg = self.repo.messages.add(
                message_id=new_id("msg"), session_id=self.session_id, turn_id=turn.id,
                role=MessageRole.ASSISTANT.value, kind=MessageKind.TEXT.value, content=partial_text,
                metadata={
                    "interrupted": True,
                    "partial": True,
                    "turn_status": status,
                    "finish_reason": error.category,
                    "turn_id": turn.id,
                },
            )
            self.event_bus.emit("message_added", self.session_id, message=dataclasses.asdict(msg))
            self.event_bus.emit(
                "assistant_interrupted", self.session_id, turn_id=turn.id,
                text=partial_text, saved=True,
            )
            partial_saved = True
            partial_chars = len(partial_text)

        # 4. Finish the turn with a Chinese summary; raw stack stays in payload.
        suggestion = error.suggestions_zh[0] if error.suggestions_zh else ""
        summary = f"{error.title_zh}。{suggestion}".strip("。 ") if suggestion else error.title_zh
        self.repo.tool_calls.mark_running_as_cancelled(self.session_id)
        self.repo.turns.finish(turn.id, status, error=summary)

        # 5. Persist the structured error and broadcast it.
        payload = error.to_dict()
        payload.update({
            "turn_status": status,
            "partial_text_saved": partial_saved,
            "partial_chars": partial_chars,
            "provider": error.provider,
            "model": error.model,
            "session_id": self.session_id,
            "turn_id": turn.id,
        })
        self.repo.turn_errors.add(self.session_id, turn.id, payload)
        self.event_bus.emit("turn_error", self.session_id, turn_id=turn.id, payload=payload)

        # 6. Connection state by category (no message substring guessing).
        if error.category in ("Authentication", "Authorization"):
            self._set_connection("auth_expired" if self._current_api_key else "auth_missing")
        else:
            self._set_connection("disconnected")

        # 7. Session status: INTERRUPTED stays IDLE (user may continue with a
        #    fresh request); FAILED marks the session failed.
        self._set_status(SessionStatus.IDLE.value if interrupted else SessionStatus.FAILED.value)

        # 8. Note carries Chinese guidance only; the English chain/traceback
        #    lives in the turn_errors payload and the error card.
        verb = "中断" if interrupted else "执行失败"
        self._append_note(f"本轮{verb}：{error.title_zh}。{suggestion}", turn_id=turn.id)

        # 9. External effects are uncertain only when a tool actually ran.
        tool_rows = self.repo.tool_calls.list_by_turn(turn.id)
        if tool_rows:
            self.repo.external_effects.mark_turn_uncertain(
                turn.id, f"轮次{verb}，外部操作结果未知",
            )
        self._clear_effects()

        # 10. turn_finished with the new optional diagnostic fields.
        self.event_bus.emit(
            "turn_finished", self.session_id, turn_id=turn.id,
            status=status, error=summary,
            error_category=error.category, request_id=error.request_id,
            retryable=error.retryable,
            collaboration_id=request.collaboration_id,
            chain_depth=turn.chain_depth, trace_id=turn.trace_id,
            correlation_id=turn.correlation_id, causation_id=turn.causation_id,
            root_turn_id=turn.root_turn_id,
        )

        if request.delivery_id:
            if tool_rows:
                self.bus.mark_uncertain(request.delivery_id, summary)
            else:
                self.bus.mark_failed(request.delivery_id, summary)

    def _finalize_failed(self, turn: Turn, request: TurnRequest, exc: BaseException) -> None:
        """Backward-compatible wrapper over :meth:`_finalize_error`."""
        self._finalize_error(turn, request, exc)

    def _clear_effects(self) -> None:
        self._tool_effects.clear()
        if self._side_effects is not None:
            self._side_effects.clear()
        self._side_effects = None

    def _on_read_advice(self, advice: dict) -> None:
        """Surface a duplicate/stale read hint without changing the read.

        The tool middleware calls this after the official ``read_file`` has
        already returned. Everything here is best-effort: a failure cannot
        fail the turn, and nothing is injected into the tool result.
        """
        payload = {key: value for key, value in advice.items() if key != "turn_id"}
        try:
            self.event_bus.emit(
                "harness_file_read_advice", self.session_id,
                turn_id=advice.get("turn_id"), **payload,
            )
        except Exception:  # noqa: BLE001
            pass
        if not (advice.get("repeat") or advice.get("changed")):
            return
        key = (
            f"{advice.get('path')}:{advice.get('first_line')}-{advice.get('last_line')}:"
            f"{advice.get('version')}"
        )
        seen = getattr(self, "_read_advice_seen", None)
        if seen is None:
            self._read_advice_seen = seen = set()
        if key in seen:
            return
        seen.add(key)
        hint = str(advice.get("hint") or "").strip()
        if hint:
            self._append_note(
                f"读取提示（仅提示，不影响本次读取）：{hint}",
                turn_id=advice.get("turn_id"),
            )

    def _append_note(self, text: str, turn_id: str | None = None) -> None:
        try:
            msg = self.repo.messages.add(
                message_id=new_id("msg"), session_id=self.session_id, turn_id=turn_id,
                role=MessageRole.SYSTEM.value, kind=MessageKind.NOTE.value, content=text,
            )
            self.event_bus.emit("message_added", self.session_id, message=dataclasses.asdict(msg))
        except Exception:
            pass

    def _set_connection(self, state: str) -> None:
        self.repo.sessions.set_connection_state(self.session_id, state)
        self.event_bus.emit(
            "session_connection", self.session_id, state=state,
        )

    def _set_status(self, status: str) -> None:
        self.repo.sessions.set_status(self.session_id, status)
        request = getattr(self, "_current_request", None)
        collaboration_id = getattr(request, "collaboration_id", None) if request else None
        self.event_bus.emit(
            "session_status", self.session_id, status=status,
            collaboration_id=collaboration_id,
        )

    @staticmethod
    def _usage_dict(result) -> dict[str, Any]:
        usage = result.usage
        return {
            "input_tokens": usage.input_tokens,
            "output_tokens": usage.output_tokens,
            "requests": usage.requests,
            "tool_calls": usage.tool_calls,
            "cost": str(usage.cost) if usage.cost is not None else None,
            "details": usage.details,
        }


def _exception_chain(exc: BaseException, limit: int = 5) -> str:
    """Keep the root cause visible without leaking credentials.

    Pydantic AI wraps transport failures in ModelConnectionError; the wrapper
    message alone cannot distinguish DNS, TLS and a dropped response.
    """
    parts: list[str] = []
    current: BaseException | None = exc
    seen: set[int] = set()
    while current is not None and len(parts) < limit and id(current) not in seen:
        seen.add(id(current))
        parts.append(f"{type(current).__name__}: {current}")
        current = current.__cause__ or current.__context__
    return redact(" <- ".join(parts))


def _parse_payload(text: str) -> dict[str, Any]:
    stripped = text.strip()
    if stripped.startswith("{") and stripped.endswith("}"):
        try:
            value = json.loads(stripped)
            if isinstance(value, dict):
                return value
        except Exception:
            pass
    return {"status": "success", "stdout": text}
