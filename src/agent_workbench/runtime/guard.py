"""Execution Guard (H1, module B).

Detects repeated tool fingerprints, stuck loops, and step overruns, and
stores per-turn checkpoints. The guard is a plain object: it receives a
`Database` (or repository) and an injectable clock, and does **not** depend
on `SessionWorker`, the adapter layer, or the UI.

Design notes
------------
- Thresholds are conservative and configurable; `enabled=False` is an
  explicit rollback switch that lets every decision pass through.
- Read-only tools are guarded too: re-reading the same file with an unchanged
  result still wastes a turn and budget.
- Every block is persisted to `harness_guard_events`; state snapshots are
  redacted before persistence and capped at 64 KB.
- Persistence is the only external dependency; the decision logic itself is
  synchronous and testable in isolation.
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from agent_workbench.domain.entities import utc_now
from agent_workbench.storage.database import Database
from agent_workbench.utils.ids import new_id
from agent_workbench.utils.redact import redact_obj


# Args stripped before fingerprinting because they are per-call volatile and
# do not reflect the *intent* of the call. Volatile values must not make two
# otherwise identical calls look different, nor should two changed calls look
# the same.
_VOLATILE_ARG_KEYS = {
    "timestamp", "time", "now", "nonce", "uuid", "uuid4", "request_id",
    "call_id", "run_id", "token", "cache_buster", "ms", "epoch",
}

# Rough 64 KB cap for checkpoint state JSON; oversize snapshots are truncated
# and marked `truncated` rather than dropped silently.
_CHECKPOINT_MAX_BYTES = 64 * 1024

_SIDE_EFFECT_KINDS = {"read", "write", "command", "unknown"}


def _coerce_int(value: Any, default: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return number if number >= 0 else default


@dataclass(slots=True)
class GuardConfig:
    enabled: bool = True
    checkpoints_enabled: bool = True
    max_steps: int = 40
    repeat_tool_threshold: int = 3
    no_progress_turns: int = 6
    repeat_window: int = 12

    @classmethod
    def from_params(cls, params: dict[str, Any] | None) -> "GuardConfig":
        """Build from a params dict under the `guard` key (legacy injection)."""
        guard_params: dict[str, Any] = {}
        if isinstance(params, dict):
            raw = params.get("guard")
            if isinstance(raw, dict):
                guard_params = raw
        return cls.from_settings(guard_params)

    @classmethod
    def from_settings(cls, settings: dict[str, Any] | None) -> "GuardConfig":
        """Build from the service-layer guard settings dict (H1 §7).

        Missing/illegal values fall back to defaults; ``enabled: false`` is
        the explicit rollback switch that lets every decision pass through.
        """
        raw = settings or {}
        return cls(
            enabled=bool(raw.get("enabled", True)),
            checkpoints_enabled=bool(raw.get("checkpoints_enabled", True)),
            max_steps=_coerce_int(raw.get("max_steps"), 40),
            repeat_tool_threshold=_coerce_int(raw.get("repeat_tool_threshold"), 3),
            no_progress_turns=_coerce_int(raw.get("no_progress_turns"), 6),
            repeat_window=_coerce_int(raw.get("repeat_window"), 12),
        )


@dataclass(slots=True)
class GuardDecision:
    allowed: bool
    reason: str
    kind: str  # allow | repeat_blocked | loop_blocked | step_limit
    count: int
    message_zh: str
    # soft=True：拦截但不停摆——调用方应保存检查点并暂停 Task（paused_budget），
    # 由审批后新 Worker 续跑；soft=False：硬拦截，直接终止轮次。
    fatal: bool = True


def _canonical_args(args: dict[str, Any]) -> str:
    """Canonical JSON for fingerprinting: sorted keys, compact separators."""
    cleaned: dict[str, Any] = {}
    for key, value in (args or {}).items():
        if not isinstance(key, str) or key.lower() in _VOLATILE_ARG_KEYS:
            continue
        cleaned[key] = value
    return json.dumps(cleaned, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


@dataclass(slots=True)
class _FingerprintState:
    fingerprint: str
    tool_name: str
    occurrences: list[float] = field(default_factory=list)
    progressed_last: bool = True
    consecutive_no_progress: int = 0


class ExecutionGuard:
    """Per-turn execution guard. One instance per running turn/worker."""

    def __init__(
        self,
        db: Database,
        *,
        config: GuardConfig | None = None,
        session_id: str | None = None,
        turn_id: str | None = None,
        clock: Callable[[], float] | None = None,
    ):
        self.db = db
        self.config = config or GuardConfig()
        self.session_id = session_id
        self.turn_id = turn_id
        self._clock = clock or time.monotonic
        self._steps = 0
        self._progress_streak = 0  # consecutive turns with no progress
        self._fingerprints: dict[str, _FingerprintState] = {}
        self._last_fingerprint: str | None = None

    # -- fingerprinting -----------------------------------------------------

    @staticmethod
    def tool_fingerprint(tool_name: str, args: dict[str, Any]) -> str:
        payload = f"{tool_name}\x1f{_canonical_args(args)}"
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    # -- public decision API ----------------------------------------------

    def before_tool(
        self,
        tool_name: str,
        args: dict[str, Any],
        *,
        side_effect: str = "unknown",
    ) -> GuardDecision:
        if side_effect not in _SIDE_EFFECT_KINDS:
            side_effect = "unknown"

        # Rollback switch: disabled guard passes everything through.
        if not self.config.enabled:
            return GuardDecision(True, "guard disabled", "allow", 0, "守护已关闭，直接放行。")

        self._steps += 1
        fingerprint = self.tool_fingerprint(tool_name, args)
        self._last_fingerprint = fingerprint

        # Step limit first: an over-long run stops regardless of repetition.
        # H1.1：步数上限是软限制——保存检查点并暂停 Task（paused_budget），
        # 审批后新 Worker 续跑；不再直接判轮次失败（冻结决策 §4）。
        if self._steps > self.config.max_steps:
            decision = GuardDecision(
                False, "step limit exceeded", "step_limit", self._steps,
                f"已执行 {self._steps} 步，超过步数上限 {self.config.max_steps}，"
                "已保存检查点并暂停任务，等待预算审批后继续。",
                fatal=False,
            )
            self._record_event(decision, tool_name, fingerprint, side_effect)
            return decision

        state = self._fingerprints.setdefault(
            fingerprint,
            _FingerprintState(fingerprint=fingerprint, tool_name=tool_name),
        )
        now = self._clock()
        # Keep only occurrences inside the configured rolling window.
        window = max(1, self.config.repeat_window)
        state.occurrences = [t for t in state.occurrences if now - t <= window]
        state.occurrences.append(now)
        count = len(state.occurrences)

        # Repeat detection: the same fingerprint repeats and the previous
        # result carried no progress. Read-only tools are not exempt.
        threshold = self.config.repeat_tool_threshold
        if count >= threshold and not state.progressed_last:
            decision = GuardDecision(
                False, "repeated fingerprint without progress", "repeat_blocked", count,
                self._repeat_message(side_effect, tool_name, count),
            )
            self._record_event(decision, tool_name, fingerprint, side_effect)
            return decision

        # Stuck-loop detection: consecutive tool/turn results with no progress.
        if self._progress_streak >= self.config.no_progress_turns:
            decision = GuardDecision(
                False, "no progress for consecutive turns", "loop_blocked",
                self._progress_streak,
                f"连续 {self._progress_streak} 轮没有取得新进展，疑似无效循环，已暂停。",
            )
            self._record_event(decision, tool_name, fingerprint, side_effect)
            return decision

        return GuardDecision(True, "allowed", "allow", count, "放行。")

    def note_tool_result(
        self,
        fingerprint: str,
        *,
        progressed: bool,
        summary: str | None = None,
    ) -> None:
        state = self._fingerprints.get(fingerprint)
        if state is None:
            state = _FingerprintState(fingerprint=fingerprint, tool_name="")
            self._fingerprints[fingerprint] = state
        state.progressed_last = bool(progressed)
        if progressed:
            self._progress_streak = 0
            state.consecutive_no_progress = 0
        else:
            self._progress_streak += 1
            state.consecutive_no_progress += 1

    def note_turn_progress(self, progressed: bool, *, summary: str | None = None) -> None:
        if progressed:
            self._progress_streak = 0
        else:
            self._progress_streak += 1

    # -- checkpoints -------------------------------------------------------

    def write_checkpoint(
        self,
        session_id: str,
        turn_id: str | None,
        step: int,
        state: dict[str, Any],
    ) -> str:
        if not self.config.checkpoints_enabled:
            return ""
        redacted = redact_obj(state)
        serialized = json.dumps(redacted, ensure_ascii=False, separators=(",", ":"))
        truncated = False
        encoded = serialized.encode("utf-8")
        if len(encoded) > _CHECKPOINT_MAX_BYTES:
            encoded = encoded[:_CHECKPOINT_MAX_BYTES]
            # Keep a valid JSON-ish envelope; the payload body is cut and
            # flagged so readers know state is incomplete.
            serialized = json.dumps(
                {"truncated": True, "state": redact_obj({"raw_bytes": len(encoded)})},
                ensure_ascii=False,
            )
            truncated = True
        checkpoint_id = new_id("hcp")
        detail: dict[str, Any] = {"truncated": truncated}
        self.db.execute(
            """
            INSERT INTO harness_checkpoints(id, session_id, turn_id, step, state_json, at)
            VALUES (?,?,?,?,?,?)
            """,
            (checkpoint_id, session_id, turn_id, int(step), serialized, utc_now()),
        )
        # The truncation marker lives with the row via a side record only when
        # needed; keep the checkpoint row itself self-describing in state_json.
        if truncated:
            self._record_event(
                GuardDecision(True, "checkpoint truncated", "allow", 1, ""),
                tool_name="checkpoint",
                fingerprint=checkpoint_id,
                side_effect="unknown",
                detail=detail,
            )
        return checkpoint_id

    def latest_checkpoint(self, session_id: str, turn_id: str | None) -> dict[str, Any] | None:
        row = self.db.query_one(
            """
            SELECT id, session_id, turn_id, step, state_json, at
            FROM harness_checkpoints
            WHERE session_id=? AND (turn_id IS ? OR turn_id=?)
            ORDER BY step DESC, at DESC LIMIT 1
            """,
            (session_id, turn_id, turn_id),
        )
        if row is None:
            return None
        try:
            state = json.loads(row["state_json"])
        except (TypeError, ValueError):
            state = {}
        return {
            "id": row["id"],
            "session_id": row["session_id"],
            "turn_id": row["turn_id"],
            "step": int(row["step"]),
            "state": state,
            "at": row["at"],
        }

    def clear_checkpoints(self, session_id: str, turn_id: str | None) -> int:
        return self.db.execute_count(
            "DELETE FROM harness_checkpoints WHERE session_id=? AND (turn_id IS ? OR turn_id=?)",
            (session_id, turn_id, turn_id),
        )

    # -- persistence helpers -----------------------------------------------

    def _repeat_message(self, side_effect: str, tool_name: str, count: int) -> str:
        if side_effect == "read":
            return (
                f"已重复读取同一对象 {count} 次且结果未变化（{tool_name}）；"
                "避免重复读取代价，先核对已有结论或换用新的取证角度。"
            )
        return (
            f"同一操作已重复 {count} 次且结果无进展（{tool_name}）；"
            "疑似在原地循环，已暂停以避免继续浪费额度。"
        )

    def _record_event(
        self,
        decision: GuardDecision,
        tool_name: str,
        fingerprint: str,
        side_effect: str,
        *,
        detail: dict[str, Any] | None = None,
    ) -> None:
        payload = redact_obj({
            "reason": decision.reason,
            "side_effect": side_effect,
            "steps": self._steps,
            **(detail or {}),
        })
        self.db.execute(
            """
            INSERT INTO harness_guard_events(
                id, session_id, turn_id, kind, tool_name, fingerprint,
                count, detail_json, at
            ) VALUES (?,?,?,?,?,?,?,?,?)
            """,
            (
                new_id("hge"), self.session_id, self.turn_id, decision.kind,
                tool_name, fingerprint, int(decision.count),
                json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
                utc_now(),
            ),
        )
