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
from agent_workbench.runtime.conversation import ConversationManager
from agent_workbench.runtime.events import EventBus
from agent_workbench.runtime.side_effects import SIDE_EFFECT_TOOLS, SideEffectManager
from agent_workbench.security.credentials import CredentialStore
from agent_workbench.storage.repositories import Repository
from agent_workbench.tools.context import ActiveCollaboration, SessionDeps
from agent_workbench.utils.ids import new_id
from agent_workbench.utils.redact import redact


@dataclass
class TurnRequest:
    text: str
    trigger: str  # user | delivery
    collaboration_id: str | None = None
    delivery_id: str | None = None
    source_turn_id: str | None = None
    causation_id: str | None = None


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
        self._queue: asyncio.Queue[TurnRequest] = asyncio.Queue()
        self._loop_task: asyncio.Task | None = None
        self._turn_task: asyncio.Task | None = None
        self._current_turn_id: str | None = None
        self._closed = False
        self._tool_started: dict[str, float] = {}
        self._tool_effects: dict[str, str] = {}
        self._side_effects: SideEffectManager | None = None
        self._adapter: Any | None = None
        self._current_request: TurnRequest | None = None
        self._turn_tool_calls = 0
        self._budget_stop = False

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

    def _refresh_queued_status(self) -> None:
        session = self.repo.sessions.get(self.session_id)
        if session and session.status in (SessionStatus.IDLE.value, SessionStatus.PAUSED.value):
            self._set_status(SessionStatus.QUEUED.value)

    def stop_current(self) -> bool:
        task = self._turn_task
        if task is not None and not task.done():
            adapter = self._adapter
            if adapter is not None:
                asyncio.create_task(adapter.cancel())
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

    async def _process(self, request: TurnRequest) -> None:
        session = self.repo.sessions.get(self.session_id)
        if session is None:
            return
        if session.archived:
            return
        model_config = self.repo.models.get(session.model_config_id)
        if model_config is None:
            self._append_note("模型配置不存在，无法执行。")
            self._set_status(SessionStatus.FAILED.value)
            return
        api_key = self.credentials.load(model_config.credential_ref)
        if not api_key:
            self._append_note("模型缺少可用的 API Key，请在模型管理中重新配置。")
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

        turn = self.repo.turns.create(
            turn_id=new_id("turn"),
            session_id=self.session_id,
            trigger=request.trigger,
            collaboration_id=request.collaboration_id,
            source_delivery_id=request.delivery_id,
            task_id=task_id,
            status=TurnStatus.RUNNING.value,
        )
        self._current_turn_id = turn.id
        self._tool_effects.clear()
        self._current_request = request
        self._turn_tool_calls = 0
        self._budget_stop = False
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
        self.event_bus.emit("turn_started", self.session_id, turn_id=turn.id, trigger=request.trigger)

        # Persist the incoming prompt before any network call.
        if request.trigger == "user":
            msg = self.repo.messages.add(
                message_id=new_id("msg"), session_id=self.session_id, turn_id=turn.id,
                role=MessageRole.USER.value, kind=MessageKind.TEXT.value, content=request.text,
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
            self._finalize_cancelled(turn, request)
            raise
        except Exception as exc:  # noqa: BLE001
            self._finalize_failed(turn, request, exc)
        else:
            self._clear_effects()

    async def _run_agent(self, session: Session, model_config, api_key: str, turn: Turn, request: TurnRequest) -> None:
        workspace = Path(session.workspace_path).expanduser() if session.workspace_path else Path.cwd()
        collaboration = self._build_collaboration(request.collaboration_id, turn.id)
        memory_context = ""
        if self.memory is not None:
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
            memory_context=memory_context,
            side_effects=self._side_effects,
        )
        conversation = await self.conversations.load(session.id)
        adapter = create_adapter(
            session.adapter_type,
            session=session,
            model_config=model_config,
            api_key=api_key,
            deps=deps,
            conversation=conversation,
            inference_semaphore=self.semaphore,
        )
        self._adapter = adapter
        assistant_text: list[str] = []

        def on_adapter_event(event: AdapterEvent) -> None:
            if event.kind == "text_delta":
                delta = str(event.data.get("text") or "")
                if delta:
                    assistant_text.append(delta)
                    self.event_bus.emit("assistant_delta", self.session_id, turn_id=turn.id, text=delta)
            elif event.kind == "tool_call":
                self._on_tool_call(turn, event.data)
            elif event.kind == "tool_result":
                self._on_tool_result(turn, event.data)

        adapter.set_event_handler(on_adapter_event)
        try:
            await adapter.send_message(request.text)
            await adapter.wait_for_completion()
        finally:
            self._adapter = None

        output = await adapter.get_output()
        if not output.strip():
            output = "".join(assistant_text)
        if not output.strip():
            raise RuntimeError("模型运行结束但没有返回最终结果")
        usage = adapter.usage_dict()
        final_result = adapter.result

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
        self.event_bus.emit("message_added", self.session_id, message=dataclasses.asdict(msg))
        self.event_bus.emit("assistant_done", self.session_id, turn_id=turn.id, text=output)
        self.event_bus.emit("turn_finished", self.session_id, turn_id=turn.id, status=TurnStatus.COMPLETED.value, usage=usage)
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

    def _on_tool_call(self, turn: Turn, data: dict[str, Any]) -> None:
        if self._check_mid_turn_budget(turn, phase="tool_call"):
            return
        call_id = str(data.get("call_id") or new_id("call"))
        args = data.get("args") if isinstance(data.get("args"), dict) else {"raw": str(data.get("args"))}
        self._tool_started[call_id] = time.perf_counter()
        self._turn_tool_calls += 1
        tool_name = str(data.get("tool_name") or "unknown")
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

    def _on_tool_result(self, turn: Turn, data: dict[str, Any]) -> None:
        call_id = str(data.get("call_id") or "")
        content = data.get("content")
        text = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False, default=str)
        payload = _parse_payload(text)
        status = str(payload.get("status") or ("denied" if data.get("outcome") == "denied" else "success"))
        if status not in {s.value for s in ToolCallStatus}:
            status = ToolCallStatus.SUCCESS.value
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
        # The next event in a Pydantic AI run is another model request. Check
        # here, not only after the whole Turn, so a tool loop cannot continue
        # indefinitely past the Task budget.
        self._check_mid_turn_budget(turn, phase="tool_result")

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
            )
            if request.delivery_id:
                self.bus.requeue(request.delivery_id, "任务预算暂停，等待恢复")
            return
        self.repo.turns.finish(turn.id, TurnStatus.CANCELLED.value, error="用户停止")
        self._append_note("本轮已由用户停止；已保存的工具调用记录保留。", turn_id=turn.id)
        self._set_status(SessionStatus.IDLE.value)
        self.event_bus.emit("turn_finished", self.session_id, turn_id=turn.id, status=TurnStatus.CANCELLED.value)
        if request.delivery_id:
            self.bus.mark_failed(request.delivery_id, "用户停止，投递未完成")

    def _finalize_failed(self, turn: Turn, request: TurnRequest, exc: BaseException) -> None:
        message = _exception_chain(exc)
        self.repo.tool_calls.mark_running_as_cancelled(self.session_id)
        self.repo.external_effects.mark_turn_uncertain(turn.id, f"轮次失败，外部操作结果未知：{message}")
        self._clear_effects()
        self.repo.turns.finish(turn.id, TurnStatus.FAILED.value, error=message)
        self._append_note(f"本轮执行失败：{message}", turn_id=turn.id)
        self._set_status(SessionStatus.FAILED.value)
        self.event_bus.emit("turn_finished", self.session_id, turn_id=turn.id, status=TurnStatus.FAILED.value, error=message)
        if request.delivery_id:
            # If any tool ran, an external side effect may have happened; mark uncertain.
            tool_rows = self.repo.tool_calls.list_by_turn(turn.id)
            if tool_rows:
                self.bus.mark_uncertain(request.delivery_id, message)
            else:
                self.bus.mark_failed(request.delivery_id, message)

    def _clear_effects(self) -> None:
        self._tool_effects.clear()
        if self._side_effects is not None:
            self._side_effects.clear()
        self._side_effects = None

    def _append_note(self, text: str, turn_id: str | None = None) -> None:
        try:
            msg = self.repo.messages.add(
                message_id=new_id("msg"), session_id=self.session_id, turn_id=turn_id,
                role=MessageRole.SYSTEM.value, kind=MessageKind.NOTE.value, content=text,
            )
            self.event_bus.emit("message_added", self.session_id, message=dataclasses.asdict(msg))
        except Exception:
            pass

    def _set_status(self, status: str) -> None:
        self.repo.sessions.set_status(self.session_id, status)
        self.event_bus.emit("session_status", self.session_id, status=status)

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
