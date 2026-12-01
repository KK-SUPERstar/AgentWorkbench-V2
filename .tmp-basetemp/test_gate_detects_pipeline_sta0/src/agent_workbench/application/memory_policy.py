"""Long-term memory authorization policy (M0).

This module is the single place where memory access is decided. The decision
runs in the application/service layer — never in a prompt the model is asked
to self-police — and every decision, including denials, is written to
``memory_access_log``.

Boundaries (see ``docs/design/memory/AUDIT-AND-MODEL.md``):

- Default deny. A session reads a space only through a valid grant.
- A session may auto-write its own session space without a grant; writing any
  other space requires a valid write grant.
- ``once`` grants are consumed (revoked) on first successful use.
- Local users with direct filesystem access can still copy the SQLite files;
  that host-level boundary cannot be enforced inside the application.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

from agent_workbench.storage.repositories import Repository
from agent_workbench.utils.ids import new_id

READ = "read"
WRITE = "write"
ACTIONS = frozenset({READ, WRITE})

MODE_ONCE = "once"
MODE_TIMED = "timed"
MODE_PERSISTENT = "persistent"
MODES = frozenset({MODE_ONCE, MODE_TIMED, MODE_PERSISTENT})

PERMISSIONS = frozenset({READ, WRITE})

SPACE_KINDS = frozenset({"session", "project", "workgroup"})


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


@dataclass(frozen=True, slots=True)
class Decision:
    """Outcome of one policy check."""

    allowed: bool
    grant_id: str | None
    reason: str
    action: str
    session_id: str | None
    space_id: str | None
    entry_id: str | None = None
    source: str = "policy"
    mode: str | None = None
    permission: str | None = None


class MemoryAccessPolicy:
    """Service-layer authorization checks over the memory M0 tables."""

    def __init__(self, repo: Repository, *, clock: Callable[[], str] | None = None):
        self.repo = repo
        self._clock = clock or _utc_now

    def _now(self) -> str:
        return self._clock()

    def effective_grant(
        self, session_id: str, space_id: str, permission: str
    ) -> dict[str, Any] | None:
        return self.repo.memory.grants.effective(
            session_id, space_id, permission, now_iso=self._now()
        )

    # -- core decision ----------------------------------------------------

    def decide(
        self,
        session_id: str | None,
        space_id: str | None,
        action: str,
        *,
        entry_id: str | None = None,
        reason: str | None = None,
        source: str = "policy",
        audit_action: str | None = None,
    ) -> Decision:
        if action not in ACTIONS:
            raise ValueError(f"未知记忆动作：{action}")
        permission = action

        if not session_id or not space_id:
            return self._deny(
                session_id, space_id, action, entry_id,
                "缺少会话或空间标识", source=source, audit_action=audit_action,
            )

        space = self.repo.memory.spaces.get(space_id)
        if space is None:
            return self._deny(
                session_id, space_id, action, entry_id,
                "记忆空间不存在", source=source, audit_action=audit_action,
            )
        if space["status"] != "active":
            return self._deny(
                session_id, space_id, action, entry_id,
                "记忆空间已归档", source=source, audit_action=audit_action,
            )

        if action == WRITE and self._is_own_session_space(space, session_id):
            decision = Decision(
                allowed=True, grant_id=None,
                reason="本会话自身空间，允许自动写入", action=action,
                session_id=session_id, space_id=space_id, entry_id=entry_id,
                source=source, mode="own", permission=permission,
            )
            self._audit(decision, audit_action or WRITE)
            return decision

        grant = self.effective_grant(session_id, space_id, permission)
        if grant is None:
            return self._deny(
                session_id, space_id, action, entry_id,
                reason or "无有效授权（未授权 / 已撤销 / 已过期）",
                source=source, audit_action=audit_action,
            )

        decision = Decision(
            allowed=True, grant_id=grant["id"],
            reason=f"有效 {grant['mode']} 授权", action=action,
            session_id=session_id, space_id=space_id, entry_id=entry_id,
            source=source, mode=grant["mode"], permission=permission,
        )
        self._audit(decision, audit_action or action)

        if grant["mode"] == MODE_ONCE:
            self.repo.memory.grants.consume(grant["id"])
            self.repo.memory.access_log.add(
                session_id=session_id, space_id=space_id, action="revoke",
                entry_id=entry_id, reason="once 授权已消费", source=source,
            )
        return decision

    # -- helpers ----------------------------------------------------------

    @staticmethod
    def _is_own_session_space(space: dict[str, Any], session_id: str) -> bool:
        return space["kind"] == "session" and space["owner_id"] == session_id

    def _deny(
        self,
        session_id: str | None,
        space_id: str | None,
        action: str,
        entry_id: str | None,
        reason: str,
        *,
        source: str,
        audit_action: str | None,
    ) -> Decision:
        decision = Decision(
            allowed=False, grant_id=None, reason=reason, action=action,
            session_id=session_id, space_id=space_id, entry_id=entry_id,
            source=source,
        )
        # Denials are always recorded under the `denied` action, even when the
        # caller passed an injection-oriented audit label.
        self._audit(decision, "denied")
        return decision

    def _audit(self, decision: Decision, action: str) -> None:
        self.repo.memory.access_log.add(
            session_id=decision.session_id,
            space_id=decision.space_id,
            action=action,
            entry_id=decision.entry_id,
            reason=decision.reason,
            source=decision.source,
        )

    # -- authorization surface used by the service layer ------------------

    def any_read_grant(self, session_id: str) -> bool:
        """True when the session holds at least one unexpired read grant."""
        for grant in self.repo.memory.grants.list(
            session_id=session_id, permission=READ, include_revoked=False,
        ):
            if grant["expires_at"] is None or grant["expires_at"] > self._now():
                return True
        return False
