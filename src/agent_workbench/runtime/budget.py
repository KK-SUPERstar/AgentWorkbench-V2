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
