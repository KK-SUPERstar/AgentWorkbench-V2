from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from agent_workbench.domain.entities import BudgetEvent, Task, utc_now
from agent_workbench.storage.repositories import Repository
from agent_workbench.utils.ids import new_id


BUDGET_KEYS = ("max_tokens", "max_model_calls", "max_wall_seconds", "max_tool_calls")
_BUDGET_LABELS = {
    "max_tokens": "Token",
    "max_model_calls": "模型调用",
    "max_wall_seconds": "执行时间（秒）",
    "max_tool_calls": "工具调用",
}


@dataclass(slots=True)
class BudgetExceeded:
    kind: str
    limit: float
    observed: float
    label: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind, "label": self.label,
            "limit": self.limit, "observed": self.observed,
        }


@dataclass(slots=True)
class BudgetReport:
    task_id: str
    usage: dict[str, int]
    limits: dict[str, float]
    exceeded: list[BudgetExceeded] = field(default_factory=list)

    @property
    def blocked(self) -> bool:
        return bool(self.exceeded)

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "usage": self.usage,
            "limits": self.limits,
            "exceeded": [item.to_dict() for item in self.exceeded],
            "blocked": self.blocked,
        }

    def reason(self) -> str:
        if not self.exceeded:
            return ""
        parts = [
            f"{item.label} {item.observed:g}/{item.limit:g}"
            for item in self.exceeded
        ]
        return "任务预算已达上限：" + "；".join(parts)


def _as_non_negative(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number >= 0 else None


def _wall_seconds(task: Task) -> int:
    if not task.started_at:
        return 0
    try:
        start = datetime.fromisoformat(task.started_at)
        end = datetime.fromisoformat(task.finished_at) if task.finished_at else datetime.now(timezone.utc)
    except ValueError:
        return 0
    return max(0, int((end - start).total_seconds()))


def raise_budget_limits(task: Task, report: BudgetReport, percent: int = 50) -> dict[str, Any]:
    """Return a budget dict whose exceeded limits are raised explicitly.

    The new cap is the larger of a percentage increase and a small margin above
    observed usage. This avoids immediately re-blocking on the same Turn while
    keeping the user's chosen increase meaningful.
    """
    budget = dict(task.budget)
    factor = 1.0 + max(1, min(1000, int(percent))) / 100.0
    for item in report.exceeded:
        current = _as_non_negative(budget.get(item.kind))
        base = current if current is not None else item.limit
        budget[item.kind] = int(max(base * factor, item.observed * 1.1, base + 1))
    return budget


def clear_budget_limits(task: Task) -> dict[str, Any]:
    """Remove this Task's budget caps; the Task remains explicit about it."""
    budget = dict(task.budget)
    for key in BUDGET_KEYS:
        budget.pop(key, None)
    return budget


class TaskBudgetService:
    """Evaluate and record real Task budget consumption.

    Limits are inclusive hard caps: reaching the limit blocks the next turn or
    pauses the Task after the current turn. When blocked, the user must choose
    an explicit action: raise the limit, remove this Task's limits, or end the
    Task. There is deliberately no permanent "override" flag.
    """

    def __init__(self, repo: Repository):
        self.repo = repo

    def evaluate(
        self, task_id: str, *, provisional: dict[str, int] | None = None,
    ) -> BudgetReport | None:
        task = self.repo.tasks.get(task_id)
        if task is None:
            return None
        usage = self.repo.tasks.usage(task_id)
        usage["wall_seconds"] = _wall_seconds(task)
        if provisional:
            # Mid-turn checks cannot see the still-running Turn's persisted
            # usage. Add a conservative lower bound for the current turn so a
            # long tool/model loop cannot continue indefinitely past budget.
            for key, value in provisional.items():
                if key in usage:
                    usage[key] = int(usage[key]) + max(0, int(value))
        limits: dict[str, float] = {}
        for key in BUDGET_KEYS:
            value = _as_non_negative(task.budget.get(key))
            if value is not None:
                limits[key] = value
        exceeded: list[BudgetExceeded] = []
        mapping = {
            "max_tokens": "total_tokens",
            "max_model_calls": "model_calls",
            "max_tool_calls": "tool_calls",
            "max_wall_seconds": "wall_seconds",
        }
        for key, usage_key in mapping.items():
            if key in limits and usage[usage_key] >= limits[key]:
                exceeded.append(BudgetExceeded(
                    kind=key, limit=limits[key], observed=float(usage[usage_key]),
                    label=_BUDGET_LABELS[key],
                ))
        return BudgetReport(
            task_id=task_id, usage=usage, limits=limits,
            exceeded=exceeded,
        )

    def record(self, task_id: str, report: BudgetReport, action: str, note: str | None = None) -> None:
        for item in report.exceeded:
            self.repo.budget.add(BudgetEvent(
                id=new_id("budget"),
                task_id=task_id,
                kind=item.kind,
                limit_value=str(item.limit),
                observed_value=str(item.observed),
                action=action,
                note=note,
                created_at=utc_now(),
            ))

    def pause(self, task: Task, report: BudgetReport, note: str | None = None) -> Task | None:
        progress = dict(task.progress)
        progress.update({
            "budget_blocked": report.to_dict(),
            "budget_blocked_at": utc_now(),
            "budget_block_reason": report.reason(),
            "recovery_required": True,
            "recovery_reason": "budget_exceeded",
        })
        updated = self.repo.tasks.set_status(task.id, "paused", progress=progress)
        self.record(task.id, report, "paused", note or report.reason())
        return updated


# ---------------------------------------------------------------------------
# H1 incremental multi-dimensional usage aggregation.
#
# The Task-level gate above is preserved unchanged. The code below only
# persists per-record usage rows and answers read-only aggregation queries.
# It does not alter the existing `budget_blocked` / `force_budget` semantics
# or the evaluation order in `TaskBudgetService`.
# ---------------------------------------------------------------------------


def _usage_get(usage: Any, *names: str, default: int = 0) -> int:
    """Read a numeric usage field from either a real Usage object or a dict.

    Missing / None / non-numeric values fall back to 0; we never invent a
    token count. Negative values are clamped to 0.
    """
    source: Any = usage
    if usage is None:
        return default
    if isinstance(usage, dict):
        for name in names:
            value = usage.get(name)
            if value is not None:
                source = value
                break
        else:
            return default
    else:
        for name in names:
            if hasattr(usage, name):
                source = getattr(usage, name)
                break
        else:
            return default
    if source is None or isinstance(source, bool):
        return default
    try:
        number = int(source)
    except (TypeError, ValueError):
        return default
    return max(0, number)


def _usage_cost(usage: Any) -> tuple[float | None, str]:
    """Return (cost_usd, cost_status).

    Only a real, non-numeric cost returned by the provider is recorded. When
    the source provides no cost we persist NULL and `unknown`; we never look
    up a price table ourselves. `partial` appears only in aggregation when
    mixed rows exist (some known, some unknown).
    """
    cost: Any = None
    if isinstance(usage, dict):
        for name in ("cost", "cost_usd"):
            if usage.get(name) is not None:
                cost = usage[name]
                break
    elif usage is not None:
        for name in ("cost", "cost_usd"):
            if hasattr(usage, name) and getattr(usage, name) is not None:
                cost = getattr(usage, name)
                break
    if cost is None or isinstance(cost, bool):
        return None, "unknown"
    try:
        number = float(cost)
    except (TypeError, ValueError):
        return None, "unknown"
    if number < 0:
        return None, "unknown"
    return number, "known"


def _scope_where(scope_kind: str, scope_id: str, since: str | None) -> tuple[str, list[Any]]:
    clauses = ["scope_kind = ?", "scope_id = ?"]
    params: list[Any] = [scope_kind, scope_id]
    if since:
        clauses.append("at >= ?")
        params.append(since)
    return " AND ".join(clauses), params


class UsageAggregationService:
    """Persist raw usage rows and read-only aggregate them across scopes.

    `scope_kind` is one of `session`, `task`, `provider`, `model`; callers
    record the same run under every dimension they know (see
    `aggregate_scopes`). Aggregation itself happens in the query layer.
    """

    def __init__(self, repo: Repository):
        self.repo = repo

    def record_usage(
        self,
        *,
        scope_kind: str,
        scope_id: str,
        session_id: str | None = None,
        task_id: str | None = None,
        provider: str | None = None,
        model: str | None = None,
        usage: Any,
        requests: int = 1,
    ) -> str:
        input_tokens = _usage_get(usage, "input_tokens", "input")
        output_tokens = _usage_get(usage, "output_tokens", "output")
        cache_read = _usage_get(usage, "cache_read_tokens", "cache_read_input_tokens")
        cache_write = _usage_get(usage, "cache_write_tokens", "cache_write_input_tokens")
        cost_usd, cost_status = _usage_cost(usage)
        request_count = max(1, int(requests)) if requests is not None else 1
        record_id = new_id("hbu")
        self.repo.db.execute(
            """
            INSERT INTO harness_budget_usage(
                id, scope_kind, scope_id, session_id, task_id, provider, model,
                input_tokens, output_tokens, cache_read_tokens, cache_write_tokens,
                cost_usd, cost_status, requests, at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                record_id, scope_kind, scope_id, session_id, task_id, provider, model,
                input_tokens, output_tokens, cache_read, cache_write,
                cost_usd, cost_status, request_count, utc_now(),
            ),
        )
        return record_id

    def usage_summary(
        self, scope_kind: str, scope_id: str, *, since: str | None = None,
    ) -> dict[str, Any]:
        where, params = _scope_where(scope_kind, scope_id, since)
        row = self.repo.db.query_one(
            f"""
            SELECT
                COALESCE(SUM(input_tokens), 0)  AS input_tokens,
                COALESCE(SUM(output_tokens), 0) AS output_tokens,
                COALESCE(SUM(cache_read_tokens), 0)  AS cache_read_tokens,
                COALESCE(SUM(cache_write_tokens), 0) AS cache_write_tokens,
                COALESCE(SUM(requests), 0)    AS requests,
                COALESCE(SUM(cost_usd), 0)    AS cost_usd_sum,
                SUM(CASE WHEN cost_status = 'known' THEN 1 ELSE 0 END) AS known_rows,
                COUNT(*) AS total_rows
            FROM harness_budget_usage WHERE {where}
            """,
            params,
        )
        if row is None:
            return {
                "scope_kind": scope_kind, "scope_id": scope_id,
                "input_tokens": 0, "output_tokens": 0,
                "cache_read_tokens": 0, "cache_write_tokens": 0,
                "cost_usd": None, "cost_status": "unknown", "requests": 0,
                "by_provider": {}, "by_model": {},
            }
        known = int(row["known_rows"] or 0)
        total = int(row["total_rows"] or 0)
        if total == 0 or known == 0:
            cost_usd: float | None = None
            cost_status = "unknown"
        elif known == total:
            cost_usd = float(row["cost_usd_sum"] or 0.0)
            cost_status = "known"
        else:
            cost_usd = float(row["cost_usd_sum"] or 0.0)
            cost_status = "partial"
        return {
            "scope_kind": scope_kind,
            "scope_id": scope_id,
            "input_tokens": int(row["input_tokens"] or 0),
            "output_tokens": int(row["output_tokens"] or 0),
            "cache_read_tokens": int(row["cache_read_tokens"] or 0),
            "cache_write_tokens": int(row["cache_write_tokens"] or 0),
            "cost_usd": cost_usd,
            "cost_status": cost_status,
            "requests": int(row["requests"] or 0),
            "by_provider": self.usage_by(scope_kind, scope_id, group_by="provider", since=since),
            "by_model": self.usage_by(scope_kind, scope_id, group_by="model", since=since),
        }

    def usage_by(
        self,
        scope_kind: str,
        scope_id: str,
        *,
        group_by: str = "provider",
        since: str | None = None,
    ) -> dict[str, dict[str, Any]]:
        if group_by not in ("provider", "model"):
            raise ValueError("group_by must be 'provider' or 'model'")
        where, params = _scope_where(scope_kind, scope_id, since)
        rows = self.repo.db.query(
            f"""
            SELECT
                COALESCE({group_by}, '(none)') AS bucket,
                COALESCE(SUM(input_tokens), 0)  AS input_tokens,
                COALESCE(SUM(output_tokens), 0) AS output_tokens,
                COALESCE(SUM(cache_read_tokens), 0)  AS cache_read_tokens,
                COALESCE(SUM(cache_write_tokens), 0) AS cache_write_tokens,
                COALESCE(SUM(requests), 0)    AS requests,
                COALESCE(SUM(cost_usd), 0)    AS cost_usd_sum,
                SUM(CASE WHEN cost_status = 'known' THEN 1 ELSE 0 END) AS known_rows,
                COUNT(*) AS total_rows
            FROM harness_budget_usage WHERE {where}
            GROUP BY {group_by}
            """,
            params,
        )
        result: dict[str, dict[str, Any]] = {}
        for row in rows:
            total = int(row["total_rows"] or 0)
            known = int(row["known_rows"] or 0)
            cost_status = "known" if known == total and total > 0 else (
                "partial" if known > 0 else "unknown"
            )
            cost_usd = None if known == 0 else float(row["cost_usd_sum"] or 0.0)
            result[row["bucket"]] = {
                "input_tokens": int(row["input_tokens"] or 0),
                "output_tokens": int(row["output_tokens"] or 0),
                "cache_read_tokens": int(row["cache_read_tokens"] or 0),
                "cache_write_tokens": int(row["cache_write_tokens"] or 0),
                "cost_usd": cost_usd,
                "cost_status": cost_status,
                "requests": int(row["requests"] or 0),
            }
        return result

    def aggregate_scopes(self, session_id: str) -> dict[str, Any]:
        """Map one session's usage onto every dimension the real entities carry.

        The current data model has no standalone Project entity. A session's
        `workspace_path` and `session_overrides` are the closest signals; we
        derive a stable workspace fingerprint as a provisional project bucket,
        but do not invent a project entity. Dimensions returned: `session`,
        `provider`, `model`; `project` is reported with `available=False` and
        the derived workspace digest when present.
        """
        session = self.repo.sessions.get(session_id)
        session_summary = self.usage_summary("session", session_id)
        provider_summary = self.usage_by("session", session_id, group_by="provider")
        model_summary = self.usage_by("session", session_id, group_by="model")

        workspace_digest: str | None = None
        if session is not None and session.workspace_path:
            import hashlib

            workspace_digest = hashlib.sha1(session.workspace_path.strip().lower().encode("utf-8")).hexdigest()[:12]
        overrides = dict(session.session_overrides) if session is not None else {}
        override_project = overrides.get("project") or overrides.get("project_id")

        return {
            "session": session_summary,
            "by_provider": provider_summary,
            "by_model": model_summary,
            "project": {
                "available": False,
                "reason": "data model has no standalone Project entity; "
                          "workspace digest / session override recorded for future mapping",
                "workspace_digest": workspace_digest,
                "override_project": override_project,
            },
        }

