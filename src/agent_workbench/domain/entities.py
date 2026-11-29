from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


@dataclass(slots=True)
class ModelConfig:
    id: str
    display_name: str
    provider: str
    base_url: str
    model_id: str
    credential_ref: str | None = None
    context_limit: int = 128_000
    max_output: int = 8_192
    timeout_s: float = 180.0
    params: dict[str, Any] = field(default_factory=dict)
    capabilities: dict[str, Any] = field(default_factory=dict)
    enabled: bool = True
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)

    def snapshot(self) -> dict[str, Any]:
        return {
            "model_config_id": self.id,
            "display_name": self.display_name,
            "provider": self.provider,
            "base_url": self.base_url,
            "model_id": self.model_id,
            "context_limit": self.context_limit,
            "max_output": self.max_output,
            "timeout_s": self.timeout_s,
            "params": dict(self.params),
            "capabilities": dict(self.capabilities),
        }


@dataclass(slots=True)
class Session:
    id: str
    name: str
    model_config_id: str
    model_snapshot: dict[str, Any]
    workspace_path: str | None = None
    system_prompt: str = ""
    permissions: dict[str, bool] = field(
        default_factory=lambda: {"read": True, "write": False, "terminal": False, "dangerous": False}
    )
    memory_enabled: bool = False
    status: str = "idle"
    archived: bool = False
    adapter_type: str = "pydantic_ai"
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)

    @property
    def model_id(self) -> str:
        return str(self.model_snapshot.get("model_id", ""))

    @property
    def model_display_name(self) -> str:
        return str(self.model_snapshot.get("display_name", self.model_id))


@dataclass(slots=True)
class Turn:
    id: str
    session_id: str
    seq: int
    trigger: str
    status: str = "queued"
    collaboration_id: str | None = None
    source_delivery_id: str | None = None
    task_id: str | None = None
    error: str | None = None
    usage: dict[str, Any] | None = None
    started_at: str | None = None
    finished_at: str | None = None
    created_at: str = field(default_factory=utc_now)


@dataclass(slots=True)
class Message:
    id: str
    session_id: str
    turn_id: str | None
    seq: int
    role: str
    kind: str
    content: str
    metadata: dict[str, Any] | None = None
    created_at: str = field(default_factory=utc_now)


@dataclass(slots=True)
class ToolCall:
    id: str
    session_id: str
    turn_id: str | None
    call_id: str
    tool_name: str
    args: dict[str, Any] | None
    status: str
    task_id: str | None = None
    stdout: str | None = None
    stderr: str | None = None
    exit_code: int | None = None
    result_text: str | None = None
    error: str | None = None
    duration_ms: int | None = None
    attachment_path: str | None = None
    created_at: str = field(default_factory=utc_now)
    finished_at: str | None = None


@dataclass(slots=True)
class Collaboration:
    id: str
    mode: str
    initiator_session_id: str
    partner_session_id: str
    direction: str
    status: str
    max_deliveries: int = 20
    delivery_count: int = 0
    initial_task: str | None = None
    stop_condition: str | None = None
    ended_reason: str | None = None
    task_id: str | None = None
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)


@dataclass(slots=True)
class Delivery:
    id: str
    collaboration_id: str
    sender_session_id: str
    recipient_session_id: str
    source_turn_id: str | None
    causation_id: str | None
    body: str
    status: str = "queued"
    attempt_count: int = 0
    task_id: str | None = None
    created_at: str = field(default_factory=utc_now)
    claimed_at: str | None = None
    completed_at: str | None = None
    error: str | None = None


@dataclass(slots=True)
class Task:
    id: str
    title: str
    goal: str = ""
    status: str = "draft"
    owner_session_id: str | None = None
    constraints: dict[str, Any] = field(default_factory=dict)
    budget: dict[str, Any] = field(default_factory=dict)
    progress: dict[str, Any] = field(default_factory=dict)
    acceptance: dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)
    started_at: str | None = None
    finished_at: str | None = None


@dataclass(slots=True)
class RecoveryAction:
    id: str
    delivery_id: str
    action: str
    actor: str = "user"
    note: str | None = None
    before_status: str = "uncertain"
    after_status: str = "uncertain"
    created_at: str = field(default_factory=utc_now)


@dataclass(slots=True)
class ExternalEffect:
    id: str
    idempotency_key: str
    session_id: str
    tool_name: str
    status: str = "started"
    delivery_id: str | None = None
    turn_id: str | None = None
    task_id: str | None = None
    tool_call_id: str | None = None
    args_hash: str | None = None
    result_json: str | None = None
    error: str | None = None
    policy: str = "unknown"
    idempotency_scope: str | None = None
    attempt_count: int = 1
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)


@dataclass(slots=True)
class BudgetEvent:
    id: str
    task_id: str
    kind: str
    limit_value: str | None = None
    observed_value: str | None = None
    action: str = "paused"
    note: str | None = None
    created_at: str = field(default_factory=utc_now)


@dataclass(slots=True)
class CollaborationEdge:
    id: str
    collaboration_id: str
    source_session_id: str
    target_session_id: str
    forward_mode: str = "full"
    created_at: str = field(default_factory=utc_now)


@dataclass(slots=True)
class ExecutionEvent:
    id: str
    session_id: str | None
    turn_id: str | None
    task_id: str | None
    collaboration_id: str | None
    kind: str
    tool_name: str | None
    status: str | None
    payload: dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=utc_now)


@dataclass(slots=True)
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    requests: int = 0
    tool_calls: int = 0
    cost: Decimal | None = None
    raw: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "requests": self.requests,
            "tool_calls": self.tool_calls,
            "cost": str(self.cost) if self.cost is not None else None,
            "raw": self.raw,
        }
