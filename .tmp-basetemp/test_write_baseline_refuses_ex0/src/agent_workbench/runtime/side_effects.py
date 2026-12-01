from __future__ import annotations

import asyncio
import hashlib
import json
import re
from dataclasses import dataclass
from typing import Any

from agent_workbench.runtime.events import EventBus
from agent_workbench.storage.repositories import Repository
from agent_workbench.utils.ids import new_id


LOCAL_CACHE = "local_cache"
SERVER_IDEMPOTENT = "server_idempotent"
UNCERTAIN_ONLY = "uncertain_only"
READ_ONLY = "read_only"

SIDE_EFFECT_TOOLS = {"write_file", "apply_patch", "run_command"}

# Dynamic read-only commands must always observe current state. They are never
# cached and never participate in idempotency replay. Keep this list
# conservative: a false positive would only add unnecessary audit work, while a
# false negative could return stale directory/git content.
_READ_ONLY_COMMAND = re.compile(
    r"(?i)^\s*(git\s+(status|diff|log|show)|dir\b|ls\b|get-childitem\b|"
    r"get-content\b|type\b|pwd\b|whoami\b|get-location\b|test-path\b)"
)
_WRITE_TOKENS = (
    "out-file", "set-content", "add-content", "new-item", "remove-item",
    "move-item", "copy-item", "rename-item", "clear-content", "tee-object",
)


def is_read_only_command(command: str) -> bool:
    text = (command or "").strip()
    if not text or not _READ_ONLY_COMMAND.search(text):
        return False
    if re.search(r"[<>]", text):
        return False
    lower = text.lower()
    return not any(token in lower for token in _WRITE_TOKENS)


def args_hash(args: dict[str, Any] | None) -> str:
    canonical = json.dumps(args or {}, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def canonical_args(tool_name: str, args: dict[str, Any] | None) -> dict[str, Any]:
    """Remove adapter-only hints that do not change the external operation.

    Pydantic AI may materialize default arguments in the tool function while the
    streamed tool-call event omits them. `retry_safe` is an advisory hint; it
    must not create a second idempotency key for the same command.
    """
    value = dict(args or {})
    if tool_name == "run_command":
        value.pop("retry_safe", None)
    return value


def policy_for(tool_name: str, args: dict[str, Any] | None) -> str:
    """Classify the guarantee we can honestly make for a tool invocation."""
    if tool_name in {"write_file", "apply_patch"}:
        return LOCAL_CACHE
    if tool_name == "run_command":
        command = str((args or {}).get("command") or "")
        return READ_ONLY if is_read_only_command(command) else UNCERTAIN_ONLY
    if tool_name == "http_request":
        return SERVER_IDEMPOTENT if (args or {}).get("idempotency_key") else UNCERTAIN_ONLY
    return UNCERTAIN_ONLY


def scope_for(
    tool_name: str,
    policy: str,
    *,
    delivery_id: str | None,
    turn_id: str,
    task_id: str | None,
    session_id: str,
) -> str:
    # Identity is one logical delivery/turn, not a permanent property of the
    # arguments. A new user request gets a new delivery and must be allowed to
    # run the same test/build command again; only an abnormal replay of the same
    # delivery/turn shares this idempotency scope.
    if delivery_id:
        return f"delivery:{delivery_id}"
    return f"turn:{turn_id}"


def make_key(scope: str, tool_name: str, args: dict[str, Any] | None) -> str:
    return f"v2:{scope}:{tool_name}:{args_hash(args)}"


@dataclass(slots=True)
class PendingEffect:
    call_id: str
    tool_name: str
    args_digest: str
    key: str
    policy: str
    scope: str


@dataclass(slots=True)
class EffectDecision:
    action: str  # execute | reuse | block
    key: str
    policy: str
    result: str | None = None
    reason: str | None = None


class SideEffectManager:
    """Turn-scoped bridge between tool functions and external_effects.

    The manager does not pretend that every operation is idempotent. It only
    reuses a recorded result when the tool policy permits it; otherwise it
    returns a hard block and leaves the decision to human recovery.
    """

    def __init__(
        self,
        repo: Repository,
        event_bus: EventBus,
        *,
        session_id: str,
        turn_id: str,
        task_id: str | None,
        delivery_id: str | None,
    ):
        self.repo = repo
        self.event_bus = event_bus
        self.session_id = session_id
        self.turn_id = turn_id
        self.task_id = task_id
        self.delivery_id = delivery_id
        self._pending: list[PendingEffect] = []

    def _scope(self, tool_name: str, policy: str) -> str:
        return scope_for(
            tool_name, policy,
            delivery_id=self.delivery_id,
            turn_id=self.turn_id,
            task_id=self.task_id,
            session_id=self.session_id,
        )

    def reserve(self, tool_name: str, args: dict[str, Any], call_id: str):
        """Create/lookup the effect before the adapter executes the tool.

        Dynamic read-only commands return None: they must always execute and
        observe current state, and must never create a replayable cache entry.
        """
        canonical = canonical_args(tool_name, args)
        policy = policy_for(tool_name, args)
        if policy == READ_ONLY:
            return None
        digest = args_hash(canonical)
        scope = self._scope(tool_name, policy)
        key = make_key(scope, tool_name, canonical)
        effect = self.repo.external_effects.start(
            effect_id=new_id("fx"),
            idempotency_key=key,
            session_id=self.session_id,
            tool_name=tool_name,
            delivery_id=self.delivery_id,
            turn_id=self.turn_id,
            task_id=self.task_id,
            tool_call_id=call_id,
            args_hash=digest,
            policy=policy,
            idempotency_scope=scope,
        )
        self._pending.append(PendingEffect(call_id, tool_name, digest, key, policy, scope))
        return effect

    def _take_pending(self, tool_name: str, digest: str) -> PendingEffect | None:
        for index, pending in enumerate(self._pending):
            if pending.tool_name == tool_name and pending.args_digest == digest:
                return self._pending.pop(index)
        # If adapter and tool-function argument materialization still differ,
        # only a single pending call for this tool is unambiguous.
        same_tool = [p for p in self._pending if p.tool_name == tool_name]
        if len(same_tool) == 1:
            self._pending.remove(same_tool[0])
            return same_tool[0]
        return None

    async def begin(self, tool_name: str, args: dict[str, Any]) -> EffectDecision | None:
        canonical = canonical_args(tool_name, args)
        digest = args_hash(canonical)
        pending = self._take_pending(tool_name, digest)
        policy = pending.policy if pending else policy_for(tool_name, args)
        if policy == READ_ONLY:
            # Deliberately no external_effects row: current git status, diff,
            # directory listing and file reads must never be answered from a
            # historical result or blocked by a previous uncertain run.
            return None
        scope = pending.scope if pending else self._scope(tool_name, policy)
        key = pending.key if pending else make_key(scope, tool_name, canonical)
        effect = self.repo.external_effects.get_by_key(key)
        created = False
        if effect is None:
            effect = self.repo.external_effects.start(
                effect_id=new_id("fx"),
                idempotency_key=key,
                session_id=self.session_id,
                tool_name=tool_name,
                delivery_id=self.delivery_id,
                turn_id=self.turn_id,
                task_id=self.task_id,
                tool_call_id=pending.call_id if pending else None,
                args_hash=digest,
                policy=policy,
                idempotency_scope=scope,
            )
            created = True

        if effect.status == "succeeded":
            if tool_name in {"write_file", "apply_patch"}:
                # The tool re-validates the current file state before returning
                # this cached result. A changed/missing file invalidates it.
                return EffectDecision("reuse", key, policy, result=effect.result_json)
            if policy == SERVER_IDEMPOTENT:
                return EffectDecision("reuse", key, policy, result=effect.result_json)
            # Command output is a historical observation, not a reusable
            # result. A new intentional test/build must actually run again;
            # returning yesterday's exit code would be worse than a duplicate.
            self.repo.external_effects.reopen(
                key, "命令或外部操作已成功；新调用重新执行，不复用历史输出",
            )
            return EffectDecision("execute", key, policy)

        if effect.status == "accepted":
            if tool_name in {"write_file", "apply_patch"}:
                return EffectDecision("reuse", key, policy, result=effect.result_json)
            self.repo.external_effects.reopen(
                key, "人工已确认历史结果；新调用按新操作执行",
            )
            return EffectDecision("execute", key, policy)

        if effect.status == "requeued":
            self.repo.external_effects.reopen(key, "人工核验后重新投递")
            return EffectDecision("execute", key, policy)

        if effect.status in {"failed", "denied", "discarded"}:
            # A failed test/build is exactly what a developer retries after a
            # fix. Treat it as a new attempt, not a permanent block.
            self.repo.external_effects.reopen(
                key, f"上次执行状态为 {effect.status}；允许重新执行",
            )
            return EffectDecision("execute", key, policy)

        if effect.status == "started":
            own_call = created or (pending is not None and effect.tool_call_id == pending.call_id)
            if own_call:
                return EffectDecision("execute", key, policy)
            # Parallel tool calls can reserve the same key before the first
            # finishes. Wait for that first call to settle; a deliberate
            # retry of a test/build must then execute again rather than be
            # returned from cache or permanently blocked.
            for _ in range(600):
                await asyncio.sleep(0.05)
                current = self.repo.external_effects.get_by_key(key)
                if current is None or current.status != "started":
                    effect = current
                    break
            if effect is None:
                return EffectDecision("execute", key, policy)
            if effect.status == "succeeded":
                if tool_name in {"write_file", "apply_patch"} or policy == SERVER_IDEMPOTENT:
                    return EffectDecision("reuse", key, policy, result=effect.result_json)
                self.repo.external_effects.reopen(
                    key, "并行的相同命令已结束；新调用重新执行，不复用历史输出",
                )
                return EffectDecision("execute", key, policy)
            if effect.status in {"failed", "denied", "discarded", "requeued"}:
                self.repo.external_effects.reopen(
                    key, f"并行的相同调用已结束，状态为 {effect.status}；允许重新执行",
                )
                return EffectDecision("execute", key, policy)
            if effect.status == "uncertain":
                return EffectDecision(
                    "block", key, policy,
                    reason="同一幂等键的首次执行结果不确定，必须人工核验后再继续",
                )
            return EffectDecision(
                "block", key, policy,
                reason="同一幂等键仍在执行；请等待该调用结束后重新发起",
            )

        if effect.status == "uncertain":
            return EffectDecision(
                "block", key, policy,
                reason="上次执行结果不确定，必须人工核验后再继续",
            )

        return EffectDecision(
            "block", key, policy,
            reason=f"外部副作用状态为 {effect.status}，等待人工核验，不自动重放",
        )

    def prepare_retry(self, key: str, reason: str) -> None:
        """Reopen a cached file effect after the tool detects stale state."""
        self.repo.external_effects.reopen(key, reason)

    def finish(self, key: str, *, status: str, result: str | None, error: str | None) -> None:
        self.repo.external_effects.finish(
            idempotency_key=key, status=status, result=result, error=error,
        )

    def pending_count(self) -> int:
        """Reserved effects whose outcome has not settled yet."""
        return len(self._pending)

    def clear(self) -> None:
        self._pending.clear()
