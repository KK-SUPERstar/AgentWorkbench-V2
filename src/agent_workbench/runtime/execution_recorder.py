from __future__ import annotations

import json
import logging
from typing import Any

from agent_workbench.domain.entities import ExecutionEvent, utc_now
from agent_workbench.runtime.events import EventBus, RuntimeEvent
from agent_workbench.storage.repositories import Repository
from agent_workbench.utils.ids import new_id
from agent_workbench.utils.redact import redact

logger = logging.getLogger(__name__)

_MAX_TEXT = 4000
_WRITE_TOOLS = {"write_file", "apply_patch", "edit_file"}
_TEST_MARKERS = ("pytest", "npm test", "pnpm test", "cargo test", "go test", "dotnet test")


def _sanitize(value: Any, depth: int = 0) -> Any:
    if depth > 4:
        return "<max-depth>"
    if isinstance(value, str):
        return redact(value[:_MAX_TEXT])
    if isinstance(value, dict):
        return {str(k): _sanitize(v, depth + 1) for k, v in list(value.items())[:60]}
    if isinstance(value, (list, tuple)):
        return [_sanitize(v, depth + 1) for v in list(value)[:60]]
    if value is None or isinstance(value, (int, float, bool)):
        return value
    return _sanitize(str(value), depth + 1)


class ExecutionEventRecorder:
    """Persists every runtime event that matters for supervision.

    This is intentionally independent of any model: it subscribes to the
    runtime EventBus and writes a durable, redacted audit trail. A future
    Supervisor Agent reads these rows instead of polling model output.
    """

    def __init__(self, repo: Repository, event_bus: EventBus):
        self.repo = repo
        self.event_bus = event_bus
        self._tool_args: dict[tuple[str | None, str], dict[str, Any]] = {}
        # A06：审计写失败必须可观察（脱敏日志 + 健康计数），不能静默吞掉。
        self.audit_failures = 0
        self.event_bus.subscribe(self._on_event)

    def close(self) -> None:
        self.event_bus.unsubscribe(self._on_event)

    def _on_event(self, event: RuntimeEvent) -> None:
        try:
            self._record(event)
        except Exception as exc:  # noqa: BLE001
            # Audit failure must never break a running turn, but it must be visible.
            self.audit_failures += 1
            try:
                logger.warning("执行审计写入失败: %s", redact(f"{type(exc).__name__}: {exc}"))
            except Exception:  # noqa: BLE001
                pass

    def _resolve_task_id(
        self, data: dict[str, Any], turn_id: str | None, collaboration_id: str | None,
    ) -> str | None:
        """A06：Task 身份只能来自真实关联，禁止用 turn/collab 冒充 task。"""
        task_id = data.get("task_id")
        if task_id:
            return str(task_id)
        if turn_id:
            row = self.repo.db.query_one("SELECT task_id FROM turns WHERE id=?", (turn_id,))
            if row is not None and row["task_id"]:
                return str(row["task_id"])
        if collaboration_id:
            row = self.repo.db.query_one(
                "SELECT task_id FROM collaborations WHERE id=?", (collaboration_id,)
            )
            if row is not None and row["task_id"]:
                return str(row["task_id"])
        return None

    def _record(self, event: RuntimeEvent) -> None:
        if event.kind == "session_deleted":
            self._tool_args = {key: args for key, args in self._tool_args.items() if key[0] != event.session_id}
            return  # The deletion journal already records the completed operation.
        data = event.data or {}
        turn_id = data.get("turn_id")
        collaboration_id = data.get("collaboration_id") or data.get("collaboration", {}).get("id")
        group_id = data.get("group_id")
        causation_id = data.get("causation_id")
        revision = data.get("revision")
        task_id = self._resolve_task_id(data, turn_id, collaboration_id)
        tool_name = None
        status = data.get("status")
        payload: dict[str, Any] = {}
        kind = event.kind

        if event.kind == "tool_call":
            call = data.get("tool_call") or {}
            call_id = call.get("call_id")
            tool_name = call.get("tool_name")
            args = call.get("args") if isinstance(call.get("args"), dict) else {}
            if call_id:
                self._tool_args[(event.session_id, str(call_id))] = args
            payload = {"call_id": call_id, "args": args}
        elif event.kind == "tool_result":
            call = data.get("tool_call") or {}
            call_id = str(call.get("call_id") or "")
            tool_name = call.get("tool_name")
            payload = {
                "call_id": call_id,
                "exit_code": call.get("exit_code"),
                "duration_ms": call.get("duration_ms"),
                "result_text": call.get("result_text"),
                "stdout": data.get("stdout") or _result_field(call.get("result_text"), "stdout"),
                "stderr": data.get("stderr") or _result_field(call.get("result_text"), "stderr"),
                "error": call.get("error"),
            }
            args = self._tool_args.pop((event.session_id, call_id), {})
            if tool_name == "run_command":
                self._record_derived(
                    "command", event, turn_id, task_id, collaboration_id, tool_name, status,
                    {
                        "command": args.get("command"),
                        "cwd": args.get("cwd"),
                        "exit_code": call.get("exit_code"),
                        "stdout": data.get("stdout") or _result_field(call.get("result_text"), "stdout"),
                        "stderr": data.get("stderr") or _result_field(call.get("result_text"), "stderr"),
                    },
                )
                command_text = " ".join(
                    str(args.get(k) or "") for k in ("command",)
                ) + " " + str(call.get("result_text") or "")
                if any(marker in command_text.lower() for marker in _TEST_MARKERS):
                    self._record_derived(
                        "test_result", event, turn_id, task_id, collaboration_id, tool_name, status,
                        {"command": args.get("command"), "exit_code": call.get("exit_code")},
                    )
            if tool_name in _WRITE_TOOLS:
                self._record_derived(
                    "file_change", event, turn_id, task_id, collaboration_id, tool_name, status,
                    {
                        "path": args.get("path") or args.get("file_path"),
                        "added": _result_field(call.get("result_text"), "added"),
                        "removed": _result_field(call.get("result_text"), "removed"),
                        "result": call.get("result_text"),
                    },
                )
        elif event.kind == "assistant_delta":
            # Final model output is captured from assistant_done; storing every
            # token delta would bloat the audit table without adding evidence.
            return
        elif event.kind == "assistant_done":
            kind = "model_output"
            payload = {"text": data.get("text")}
        elif event.kind == "turn_finished":
            payload = {"usage": data.get("usage"), "status": data.get("status"), "error": data.get("error")}
        elif event.kind == "turn_started":
            payload = {"trigger": data.get("trigger")}
        elif event.kind == "delivery":
            payload = {k: v for k, v in data.items() if k != "body"}
        elif event.kind == "collaboration":
            payload = {k: v for k, v in data.items() if k not in ("collaboration",)}
            if isinstance(data.get("collaboration"), dict):
                collab = data["collaboration"]
                collaboration_id = collab.get("id") or collaboration_id
                # A06：协作事件不再把 collaboration_id 写进 task_id；
                # Task 由 _resolve_task_id 从真实关联查出。
                payload["collaboration"] = {
                    "id": collab.get("id"), "mode": collab.get("mode"),
                    "direction": collab.get("direction"), "status": collab.get("status"),
                    "member_ids": collab.get("member_ids"), "edges": collab.get("edges"),
                }
        elif event.kind == "error":
            payload = {"message": data.get("message")}
        elif event.kind == "message_added":
            # Final message is already recorded via assistant_done; notes are not duplicated.
            return
        else:
            payload = {k: v for k, v in data.items() if k not in ("text", "tool_call")}

        self._write(
            event, turn_id, task_id, collaboration_id, kind, tool_name, status, payload,
            group_id=group_id, causation_id=causation_id, revision=revision,
        )

    def _record_derived(
        self, kind: str, event: RuntimeEvent, turn_id: str | None, task_id: str | None,
        collaboration_id: str | None, tool_name: str | None, status: str | None,
        payload: dict[str, Any],
    ) -> None:
        data = event.data or {}
        self._write(
            event, turn_id, task_id, collaboration_id, kind, tool_name, status, payload,
            group_id=data.get("group_id"), causation_id=data.get("causation_id"),
            revision=data.get("revision"),
        )

    def _write(
        self, event: RuntimeEvent, turn_id: str | None, task_id: str | None,
        collaboration_id: str | None, kind: str, tool_name: str | None,
        status: str | None, payload: dict[str, Any],
        *,
        group_id: str | None = None, causation_id: str | None = None,
        revision: Any = None,
    ) -> None:
        # A06：类型化事件信封。身份字段各自独立，缺失就留空，不互相冒充。
        envelope = {
            "event_id": event.event_id,
            "kind": event.kind,
            "session_id": event.session_id,
            "task_id": task_id,
            "turn_id": turn_id,
            "collaboration_id": collaboration_id,
            "group_id": group_id,
            "causation_id": causation_id,
            "revision": revision,
        }
        self.repo.execution_events.add(ExecutionEvent(
            id=new_id("evt"),
            session_id=event.session_id,
            turn_id=turn_id,
            task_id=task_id,
            collaboration_id=collaboration_id,
            kind=kind,
            tool_name=tool_name,
            status=status,
            payload=_sanitize({**payload, "envelope": envelope}),
            created_at=utc_now(),
        ))


def _result_field(result_text: Any, field: str) -> Any:
    if not isinstance(result_text, str):
        return None
    text = result_text.strip()
    if not text.startswith("{") or not text.endswith("}"):
        return None
    try:
        value = json.loads(text)
        return value.get(field) if isinstance(value, dict) else None
    except Exception:
        return None
