from __future__ import annotations

from enum import Enum


class SessionStatus(str, Enum):
    IDLE = "idle"
    QUEUED = "queued"
    RUNNING = "running"
    TOOL = "tool"
    PAUSED = "paused"
    FAILED = "failed"
    ENDED = "ended"


class TurnStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    INTERRUPTED = "interrupted"
    CANCELLED = "cancelled"


class MessageRole(str, Enum):
    USER = "user"
    ASSISTANT = "assistant"
    SYSTEM = "system"
    TOOL = "tool"


class MessageKind(str, Enum):
    TEXT = "text"
    TOOL_CALL = "tool_call"
    TOOL_RESULT = "tool_result"
    NOTE = "note"
    COLLABORATION = "collaboration"


class ToolCallStatus(str, Enum):
    RUNNING = "running"
    SUCCESS = "success"
    ERROR = "error"
    DENIED = "denied"
    UNCERTAIN = "uncertain"
    CANCELLED = "cancelled"


class CollaborationMode(str, Enum):
    RELAY = "relay"
    ACTIVE = "active"


class CollaborationDirection(str, Enum):
    ONE_WAY = "one_way"
    TWO_WAY = "two_way"


class CollaborationStatus(str, Enum):
    RUNNING = "running"
    PAUSED = "paused"
    ENDED = "ended"
    FAILED = "failed"


class DeliveryStatus(str, Enum):
    QUEUED = "queued"
    CLAIMED = "claimed"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    UNCERTAIN = "uncertain"


class PermissionLevel(str, Enum):
    READ = "read"
    WRITE = "write"
    TERMINAL = "terminal"
    DANGEROUS = "dangerous"


DEFAULT_PERMISSIONS: dict[str, bool] = {
    PermissionLevel.READ.value: True,
    PermissionLevel.WRITE.value: False,
    PermissionLevel.TERMINAL.value: False,
    PermissionLevel.DANGEROUS.value: False,
}
