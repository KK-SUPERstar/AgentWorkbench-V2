"""执行管线（ExecutionPipeline）。

R2.5 目的：把 ``SessionWorker`` 里「adapter 装配 → 模型调用 → 工具循环 → 事件桥接」
搬到独立类，让 worker 只负责队列与轮次编排。

严格约束：

* **不写 Turn / Session 状态**：需要改状态时调用 ``TurnLifecycle``；
* 只搬运原有语句与顺序，不新增重试、不改事件字段、不改错误文本；
* 工具回调在本阶段仍由 worker 持有（Step 1），管线通过 ``host`` 调用，
  下一阶段再迁入本类。
"""

from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import Any

from agent_workbench.adapters.base import AdapterEvent
from agent_workbench.adapters.registry import create_adapter
from agent_workbench.config import (
    DEFAULT_COMMAND_TIMEOUT,
    DEFAULT_MAX_TOOL_OUTPUT_CHARS,
    attachments_dir,
)
from agent_workbench.domain.entities import Session, Turn
from agent_workbench.domain.enums import MessageKind, MessageRole, SessionStatus
from agent_workbench.runtime.guard import ExecutionGuard, GuardConfig
from agent_workbench.runtime.turn_errors import GuardBlockedError
from agent_workbench.runtime.turn_lifecycle import TurnLifecycle
from agent_workbench.tools.context import ActiveCollaboration, SessionDeps
from agent_workbench.utils.ids import new_id
from agent_workbench.utils.redact import redact


class ExecutionPipeline:
    """Adapter assembly and the model/tool loop for one turn."""

    def __init__(self, host: Any, lifecycle: TurnLifecycle):
        self.host = host
        self.lifecycle = lifecycle

    # ---- host shims（只读访问 worker 的既有属性） -------------------------
    @property
    def repo(self):
        return self.host.repo

    @property
    def event_bus(self):
        return self.host.event_bus

    @property
    def bus(self):
        return self.host.bus

    @property
    def session_id(self) -> str:
        return self.host.session_id

    @property
    def manager(self):
        return self.host.manager

    @property
    def memory(self):
        return self.host.memory

    @property
    def conversations(self):
        return self.host.conversations

    @property
    def semaphore(self):
        return self.host.semaphore

    @property
    def memory_context_provider(self):
        return self.host.memory_context_provider

    @property
    def memory_authorized_provider(self):
        return self.host.memory_authorized_provider

    @property
    def memory_record_provider(self):
        return self.host.memory_record_provider

    @property
    def usage_record_provider(self):
        return self.host.usage_record_provider

    # ---- guard -----------------------------------------------------------
    def build_guard(self, turn: Turn) -> ExecutionGuard:
        settings: dict[str, Any] = {}
        if self.host.guard_settings_provider is not None:
            try:
                settings = dict(self.host.guard_settings_provider() or {})
            except Exception:  # noqa: BLE001
                settings = {}
        return ExecutionGuard(
            self.repo.db,
            config=GuardConfig.from_settings(settings),
            session_id=self.session_id,
            turn_id=turn.id,
        )

    def read_side_effect_state(self):
        from agent_workbench.providers.retry import SideEffectState

        state = SideEffectState()
        manager = self.host._side_effects
        if manager is not None:
            state.has_uncertain = manager.pending_count() > 0
        return state

    # ---- collaboration ---------------------------------------------------
    def build_collaboration(self, collaboration_id: str | None, turn_id: str) -> ActiveCollaboration | None:
        from agent_workbench.domain.enums import CollaborationMode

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

    def build_group_context(self, collaboration_id: str | None) -> tuple[Any | None, bool]:
        """按协作反查群组并判定当前会话是否末位发言者。

        与 ``build_collaboration`` 解耦：群组载体是 relay 协作，后者对 relay
        返回 None 以便隐藏 send_message，但 report_verdict 仍须对群组轮次开放。
        """
        if not collaboration_id:
            return None, False
        group = self.manager._group_for_collaboration(collaboration_id)
        if group is None:
            return None, False
        speakers = [
            member.session_id for member in self.repo.groups.members(group.id)
            if member.role != "user"
        ]
        return group, bool(speakers) and speakers[-1] == self.session_id

    async def notify_manager_completed(self, turn: Turn, output: str, result) -> None:
        try:
            await self.manager.on_turn_completed(self.host, turn, output, result)
        except Exception as exc:  # noqa: BLE001
            self.event_bus.emit("error", self.session_id, message=f"协作调度失败：{redact(str(exc))}")

    # ---- read advice -----------------------------------------------------
    def on_read_advice(self, advice: dict) -> None:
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
        seen = getattr(self.host, "_read_advice_seen", None)
        if seen is None:
            self.host._read_advice_seen = seen = set()
        if key in seen:
            return
        seen.add(key)
        hint = str(advice.get("hint") or "").strip()
        if hint:
            self.host._append_note(
                f"读取提示（仅提示，不影响本次读取）：{hint}",
                turn_id=advice.get("turn_id"),
            )

    # ---- adapter + loop --------------------------------------------------
    async def run_agent(
        self, session: Session, model_config, api_key: str, turn: Turn, request: Any,
    ) -> None:
        host = self.host
        workspace = Path(session.workspace_path).expanduser() if session.workspace_path else None
        collaboration = self.build_collaboration(request.collaboration_id, turn.id)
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
        # G2：群组会话注入验收回调；单聊/普通协作保持 None，report_verdict 不暴露。
        # 群组载体是 relay 协作，build_collaboration 会故意返回 None（避免暴露
        # send_message），所以这里必须按 collaboration_id 直接反查群组。
        group, group_is_last_speaker = self.build_group_context(request.collaboration_id)
        group_verdict = None
        if group is not None:
            async def _report(accepted: bool, reason: str) -> dict[str, Any]:
                return self.manager.record_group_verdict(group.id, session.id, accepted, reason)

            group_verdict = _report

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
            side_effects=host._side_effects,
            turn_id=turn.id,
            agent_id=session.agent_id or "",
            read_advice=self.on_read_advice,
            group_id=group.id if group is not None else None,
            group_verdict=group_verdict,
            group_is_last_speaker=group_is_last_speaker,
        )
        host._read_advice_seen = set()
        conversation = (
            None
            if session.adapter_type in ("codex", "web_playwright")
            else await self.conversations.load(session.id)
        )
        host._guard = self.build_guard(turn)
        adapter = create_adapter(
            session.adapter_type,
            session=session,
            model_config=model_config,
            api_key=api_key,
            deps=deps,
            conversation=conversation,
            inference_semaphore=self.semaphore,
            turn_id=turn.id,
            side_effect_state_provider=self.read_side_effect_state,
        )
        host._adapter = adapter
        assistant_text: list[str] = []

        def on_adapter_event(event: AdapterEvent) -> None:
            if event.kind == "text_delta":
                delta = str(event.data.get("text") or "")
                if delta:
                    assistant_text.append(delta)
                    host._partial_text.append(delta)
                    self.event_bus.emit("assistant_delta", self.session_id, turn_id=turn.id, text=delta)
            elif event.kind == "tool_call":
                host._on_tool_call(turn, event.data)
            elif event.kind == "tool_result":
                host._on_tool_result(turn, event.data)
            elif event.kind == "approval":
                host._on_codex_approval(turn, event.data)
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
                self.lifecycle.set_connection(str(adapter_state))
            raise
        finally:
            host._adapter = None
        if getattr(host, "_control_paused", False):
            # 控制面暂停：轮次以取消语义收尾（投递回队列、消息退回 delivered），
            # Task 已 paused_budget；恢复时创建新轮次/新 Worker。
            host._control_paused = False
            request = host._current_request
            self.lifecycle.finalize_cancelled(turn, request)
            return
        if host._guard_fatal is not None:
            raise GuardBlockedError(host._guard_fatal)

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
        if host._guard is not None:
            host._guard.note_turn_progress(True)

        msg = self.repo.messages.add(
            message_id=new_id("msg"), session_id=self.session_id, turn_id=turn.id,
            role=MessageRole.ASSISTANT.value, kind=MessageKind.TEXT.value, content=output,
            metadata={"usage": usage},
        )
        self.lifecycle.finish_completed(turn, usage, output_message_id=msg.id)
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
                    tool_names=host._turn_tool_names,
                )
            except Exception as exc:  # noqa: BLE001
                self.event_bus.emit("error", self.session_id, message=f"自动记录失败：{redact(str(exc))}")
        self.event_bus.emit("message_added", self.session_id, message=dataclasses.asdict(msg))
        self.event_bus.emit("assistant_done", self.session_id, turn_id=turn.id, text=output)
        from agent_workbench.domain.enums import TurnStatus

        self.event_bus.emit(
            "turn_finished", self.session_id, turn_id=turn.id,
            status=TurnStatus.COMPLETED.value, usage=usage,
            collaboration_id=request.collaboration_id,
            chain_depth=turn.chain_depth, trace_id=turn.trace_id,
            correlation_id=turn.correlation_id, causation_id=turn.causation_id,
            root_turn_id=turn.root_turn_id,
        )
        self.lifecycle.set_connection("connected")
        self.lifecycle.set_status(SessionStatus.IDLE.value)

        if request.delivery_id:
            self.bus.mark_completed(request.delivery_id)
        await self.notify_manager_completed(turn, output, final_result)

    # ---- tool loop -------------------------------------------------------
    def guard_side_effect(self, tool_name: str) -> str:
        if tool_name in {"git_status", "read_file", "list_files", "search_files"}:
            return "read"
        if tool_name == "run_command":
            return "command"
        if tool_name in {"write_file", "apply_patch"}:
            return "write"
        return "unknown"

    def on_tool_call(self, turn: Turn, data: dict[str, Any]) -> None:
        import time

        from agent_workbench.domain.enums import SessionStatus, ToolCallStatus
        from agent_workbench.runtime.guard import ExecutionGuard
        from agent_workbench.runtime.side_effects import SIDE_EFFECT_TOOLS

        host = self.host
        if self.check_mid_turn_budget(turn, phase="tool_call"):
            return
        call_id = str(data.get("call_id") or new_id("call"))
        args = data.get("args") if isinstance(data.get("args"), dict) else {"raw": str(data.get("args"))}
        host._tool_started[call_id] = time.perf_counter()
        host._turn_tool_calls += 1
        tool_name = str(data.get("tool_name") or "unknown")
        host._turn_tool_names.append(tool_name)

        guard = host._guard
        fingerprint: str | None = None
        if guard is not None:
            decision = guard.before_tool(
                tool_name, args, side_effect=self.guard_side_effect(tool_name),
            )
            fingerprint = ExecutionGuard.tool_fingerprint(tool_name, args)
            host._tool_fingerprints[call_id] = fingerprint
            if not decision.allowed:
                self.handle_guard_denied(turn, call_id, tool_name, args, decision, fingerprint)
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
                assert host._side_effects is not None
                effect = host._side_effects.reserve(tool_name, args, call_id)
                if effect is not None:
                    if effect.status == "succeeded":
                        self.event_bus.emit(
                            "tool_effect", self.session_id, turn_id=turn.id,
                            status="duplicate_detected", tool_name=tool_name,
                            idempotency_key=effect.idempotency_key,
                            policy=effect.policy,
                        )
                    host._tool_effects[call_id] = effect.idempotency_key
            except Exception as exc:  # noqa: BLE001
                self.event_bus.emit(
                    "error", self.session_id,
                    message=f"外部副作用审计写入失败：{redact(str(exc))}",
                )
        self.lifecycle.set_status(SessionStatus.TOOL.value)
        self.event_bus.emit("tool_call", self.session_id, turn_id=turn.id, tool_call=dataclasses.asdict(call))

    def handle_guard_denied(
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
        import asyncio

        from agent_workbench.domain.enums import ToolCallStatus
        from agent_workbench.providers.errors import build_catalog_error

        host = self.host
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
        host._tool_started.pop(call_id, None)
        if host._guard is not None:
            host._guard.note_tool_result(fingerprint, progressed=False)

        self.event_bus.emit(
            "tool_result", self.session_id, turn_id=turn.id,
            tool_call=dataclasses.asdict(call),
            content={"status": "denied", "reason": decision.reason, "message_zh": decision.message_zh},
            outcome="denied",
        )

        # H1.1：软拦截（步数上限）→ 保存检查点 + 暂停 Task（paused_budget），
        # 审批后新 Worker 续跑；不再把整个 Task 判失败。
        if not getattr(decision, "fatal", True):
            host._control_paused = True
            host._guard_repeat_streak = 0
            checkpoint_state = {
                "step": decision.count,
                "tool": tool_name,
                "partial_text": "".join(host._partial_text),
                "tool_calls": list(host._turn_tool_names),
            }
            checkpoint_id = ""
            if host._guard is not None:
                checkpoint_id = host._guard.write_checkpoint(
                    self.session_id, turn.id, decision.count, checkpoint_state,
                )
            if turn.task_id:
                self.manager.pause_for_control(
                    turn.task_id, decision.message_zh, checkpoint_id=checkpoint_id,
                )
            adapter = host._adapter
            if adapter is not None:
                asyncio.create_task(adapter.cancel())
            return

        fatal = decision.kind == "loop_blocked"
        if decision.kind == "repeat_blocked":
            host._guard_repeat_streak += 1
            if host._guard_repeat_streak >= 2:
                fatal = True
        else:
            host._guard_repeat_streak = 0

        if fatal:
            model_config = host._current_model_config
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
            host._guard_fatal = error
            adapter = host._adapter
            if adapter is not None:
                asyncio.create_task(adapter.cancel())

    def on_tool_result(self, turn: Turn, data: dict[str, Any]) -> None:
        import json
        import time

        from agent_workbench.domain.enums import ToolCallStatus
        from agent_workbench.tools.workspace_tools import is_no_workspace_reason

        host = self.host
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
        started = host._tool_started.pop(call_id, None)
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
        effect_key = host._tool_effects.pop(call_id, None)
        if effect_key:
            effect_status = "succeeded" if status == ToolCallStatus.SUCCESS.value else (
                "denied" if status == ToolCallStatus.DENIED.value else "failed"
            )
            if host._side_effects is not None:
                host._side_effects.finish(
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
        if host._guard is not None:
            fingerprint = host._tool_fingerprints.pop(call_id, None)
            if fingerprint is not None:
                progressed = status == ToolCallStatus.SUCCESS.value and bool(text.strip())
                host._guard.note_tool_result(fingerprint, progressed=progressed)
        # The next event in a Pydantic AI run is another model request. Check
        # here, not only after the whole Turn, so a tool loop cannot continue
        # indefinitely past the Task budget.
        self.check_mid_turn_budget(turn, phase="tool_result")

    def on_codex_approval(self, turn: Turn, data: dict[str, Any]) -> None:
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
        self.host._append_note(text, turn_id=turn.id)
        self.event_bus.emit(
            "codex_approval", self.session_id, turn_id=turn.id,
            kind=kind, decision=decision, summary=summary,
        )

    def check_mid_turn_budget(self, turn: Turn, *, phase: str) -> bool:
        import asyncio

        host = self.host
        if not turn.task_id or host._budget_stop:
            return False
        provisional: dict[str, int] = {}
        if phase == "tool_result":
            # All completed tool calls are already persisted, but the current
            # Turn's model-request count is not. At least one request produced
            # each completed tool call, and one more request is about to run.
            # This is a conservative lower bound, not exact token usage.
            provisional["model_calls"] = host._turn_tool_calls + 1
        report = self.manager.check_task_budget(
            turn.task_id, pause=True, stop_workers=False, provisional=provisional,
        )
        if report is None or not report.blocked:
            return False
        host._budget_stop = True
        host._append_note(
            f"任务预算在轮次内达到上限，已暂停：{report.reason()}",
            turn_id=turn.id,
        )
        request = host._current_request
        if request is not None and request.delivery_id:
            self.bus.requeue(request.delivery_id, f"预算暂停：{report.reason()}")
        adapter = host._adapter
        if adapter is not None:
            asyncio.create_task(adapter.cancel())
        return True


def _parse_payload(text: str) -> dict[str, Any]:
    import json

    try:
        value = json.loads(text)
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}
