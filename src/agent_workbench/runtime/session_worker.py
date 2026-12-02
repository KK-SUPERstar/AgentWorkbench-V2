from __future__ import annotations

import asyncio
import dataclasses
import logging
import time
from dataclasses import dataclass
from typing import Any

from agent_workbench.domain.entities import Session, Turn, utc_now
from agent_workbench.domain.enums import (
    MessageKind,
    MessageRole,
    SessionStatus,
    TurnStatus,
)
from agent_workbench.messaging.bus import DurableMessageBus
from agent_workbench.providers.retry import SideEffectState
from agent_workbench.runtime.conversation import ConversationManager
from agent_workbench.runtime.events import EventBus
from agent_workbench.runtime.execution_pipeline import ExecutionPipeline
from agent_workbench.runtime.turn_errors import GuardBlockedError
from agent_workbench.runtime.turn_finalizer import TurnFinalizer
from agent_workbench.runtime.turn_lifecycle import TurnLifecycle
from agent_workbench.security.credentials import CredentialStore
from agent_workbench.storage.repositories import Repository
from agent_workbench.tools.context import ActiveCollaboration
from agent_workbench.utils.ids import new_id
from agent_workbench.utils.redact import redact

logger = logging.getLogger(__name__)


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
        # R2.4: Turn / Session 状态的唯一写入者。
        self._lifecycle = TurnLifecycle(self)
        # R2.5: adapter 装配 + 模型/工具循环。
        self._pipeline = ExecutionPipeline(self, self._lifecycle)
        # P1 #1: 系统消息（NOTE）写入失败计数，供观测与告警。
        self._note_write_failures = 0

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
        self._lifecycle.refresh_queued_status()

    def stop_current(self) -> bool:
        return self._lifecycle.cancel_current()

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

        turn = self._lifecycle.create_turn(request, session, task_id)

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
            self._schedule_group_failure(turn, exc)
        else:
            self._clear_effects()

    async def _run_agent(self, session: Session, model_config, api_key: str, turn: Turn, request: TurnRequest) -> None:
        await self._pipeline.run_agent(session, model_config, api_key, turn, request)

    def _build_collaboration(self, collaboration_id: str | None, turn_id: str) -> ActiveCollaboration | None:
        return self._pipeline.build_collaboration(collaboration_id, turn_id)

    async def _notify_manager_completed(self, turn: Turn, output: str, result) -> None:
        await self._pipeline.notify_manager_completed(turn, output, result)

    def _guard_side_effect(self, tool_name: str) -> str:
        return self._pipeline.guard_side_effect(tool_name)

    def _on_tool_call(self, turn: Turn, data: dict[str, Any]) -> None:
        self._pipeline.on_tool_call(turn, data)

    def _handle_guard_denied(
        self,
        turn: Turn,
        call_id: str,
        tool_name: str,
        args: dict[str, Any],
        decision: Any,
        fingerprint: str,
    ) -> None:
        self._pipeline.handle_guard_denied(
            turn, call_id, tool_name, args, decision, fingerprint,
        )

    def _on_tool_result(self, turn: Turn, data: dict[str, Any]) -> None:
        self._pipeline.on_tool_result(turn, data)

    def _on_codex_approval(self, turn: Turn, data: dict[str, Any]) -> None:
        self._pipeline.on_codex_approval(turn, data)

    def _check_mid_turn_budget(self, turn: Turn, *, phase: str) -> bool:
        return self._pipeline.check_mid_turn_budget(turn, phase=phase)

    def _finalize_cancelled(self, turn: Turn, request: TurnRequest) -> None:
        self._lifecycle.finalize_cancelled(turn, request)

    @property
    def _finalizer(self) -> TurnFinalizer:
        return self._lifecycle.finalizer

    def _build_guard(self, turn: Turn) -> ExecutionGuard:
        return self._pipeline.build_guard(turn)

    def _read_side_effect_state(self) -> SideEffectState:
        return self._pipeline.read_side_effect_state()

    def _finalize_error(self, turn: Turn, request: TurnRequest, exc: BaseException) -> None:
        """Unified failure / interrupt finalization; body lives in TurnLifecycle."""
        self._lifecycle.finalize_error(turn, request, exc)

    def _finalize_failed(self, turn: Turn, request: TurnRequest, exc: BaseException) -> None:
        """Backward-compatible wrapper over :meth:`_finalize_error`."""
        self._lifecycle.finalize_failed(turn, request, exc)

    def _schedule_group_failure(self, turn: Turn, exc: BaseException) -> None:
        """把失败轮次交给群组控制器决定"重试还是终止"。

        turn 收尾是同步路径，而重投递是 async（同一个 Session 不能重入执行），
        因此挂一个后台任务；任务异常只记录事件，不允许反向影响 turn 状态。
        """
        hook = getattr(self.manager, "on_group_turn_failed", None)
        if hook is None:
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        task = loop.create_task(hook(turn, exc))
        pending = getattr(self.manager, "_group_retry_tasks", None)
        if pending is None:
            pending = set()
            self.manager._group_retry_tasks = pending
        pending.add(task)
        task.add_done_callback(pending.discard)
        task.add_done_callback(self._log_group_retry_failure)

    def _log_group_retry_failure(self, task: asyncio.Task) -> None:
        if task.cancelled():
            return
        exc = task.exception()
        if exc is not None:
            self.event_bus.emit(
                "error", self.session_id, message=f"群组失败重试调度失败：{redact(str(exc))}"
            )

    def _clear_effects(self) -> None:
        self._tool_effects.clear()
        if self._side_effects is not None:
            self._side_effects.clear()
        self._side_effects = None

    def _on_read_advice(self, advice: dict) -> None:
        self._pipeline.on_read_advice(advice)

    def _append_note(self, text: str, turn_id: str | None = None) -> None:
        try:
            msg = self.repo.messages.add(
                message_id=new_id("msg"), session_id=self.session_id, turn_id=turn_id,
                role=MessageRole.SYSTEM.value, kind=MessageKind.NOTE.value, content=text,
            )
            self.event_bus.emit("message_added", self.session_id, message=dataclasses.asdict(msg))
        except Exception as exc:
            self._note_write_failures += 1
            logger.error("NOTE 写入失败 session=%s: %s", self.session_id, _exception_chain(exc))
            self.event_bus.emit("error", self.session_id, message=_exception_chain(exc))

    def _set_connection(self, state: str) -> None:
        self._lifecycle.set_connection(state)

    def _set_status(self, status: str) -> None:
        self._lifecycle.set_status(status)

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
