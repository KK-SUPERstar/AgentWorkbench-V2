"""Task domain: Task rows, membership, budget gates and lifecycle (R2.2 batch 2)."""

from __future__ import annotations

from typing import Any

from agent_workbench.application.service_base import ServiceBase
from agent_workbench.domain.entities import Task
from agent_workbench.utils.ids import new_id


class TaskService(ServiceBase):
    """Owns Task CRUD and the pause/resume/cancel gate in front of the runtime."""

    domain = "task"

    def create_task(
        self,
        *,
        title: str,
        goal: str = "",
        owner_session_id: str | None = None,
        session_ids: list[str] | None = None,
        constraints: dict[str, Any] | None = None,
        budget: dict[str, Any] | None = None,
        acceptance: dict[str, Any] | None = None,
        status: str = "draft",
    ) -> Task:
        if not title.strip():
            raise ValueError("任务标题不能为空")
        task = Task(
            id=new_id("task"), title=title.strip()[:200], goal=goal,
            status=status, owner_session_id=owner_session_id,
            constraints=constraints or {}, budget=budget or {},
            acceptance=acceptance or {},
        )
        participants = list(session_ids or [])
        if owner_session_id:
            participants.insert(0, owner_session_id)
        return self.repo.tasks.create(task, participants)

    def get_task(self, task_id: str) -> Task | None:
        return self.repo.tasks.get(task_id)

    def list_tasks(self, *, status: str | None = None, session_id: str | None = None) -> list[Task]:
        return self.repo.tasks.list(status=status, session_id=session_id)

    def task_sessions(self, task_id: str) -> list[str]:
        return self.repo.tasks.sessions(task_id)

    def task_usage(self, task_id: str) -> dict[str, int]:
        return self.repo.tasks.usage(task_id)

    def task_turns(self, task_id: str):
        return self.repo.tasks.turns(task_id)

    def task_deliveries(self, task_id: str):
        return self.repo.deliveries.list_by_task(task_id)

    def task_budget(self, task_id: str):
        return self.runtime.budget.evaluate(task_id)

    def task_budget_events(self, task_id: str):
        return self.repo.budget.list(task_id)

    def tasks_needing_recovery(self):
        return [
            task for task in self.repo.tasks.list(limit=200)
            if task.progress.get("recovery_required")
            and task.status not in ("completed", "cancelled")
        ]

    def pause_task(self, task_id: str, reason: str = "用户暂停任务") -> Task:
        task = self.repo.tasks.get(task_id)
        if task is None:
            raise KeyError("任务不存在")
        for collab in self.repo.collaborations.by_task(task_id):
            if collab.status == "running":
                self.runtime.pause_collaboration(collab.id)
        return self.repo.tasks.set_status(task_id, "paused", progress={
            **task.progress, "last_pause_reason": reason,
        }) or task

    async def resume_task(
        self,
        task_id: str,
        *,
        budget_action: str | None = None,
        budget_percent: int = 50,
    ) -> Task:
        """Resume a Task.

        A budget-blocked Task requires an explicit user action: ``extend`` to
        raise the caps, ``remove`` to clear this Task's caps, or ``cancel`` to
        end it. There is no implicit permanent bypass.
        """
        task = self.repo.tasks.get(task_id)
        if task is None:
            raise KeyError("任务不存在")
        blocked = bool(task.progress.get("budget_blocked"))
        if blocked and budget_action is None:
            report = self.runtime.budget.evaluate(task_id)
            reason = report.reason() if report is not None else "任务预算已超限"
            raise ValueError(reason + "；请选择追加预算、解除限制或结束任务")
        if budget_action == "extend":
            return await self.runtime.resume_task_with_budget(
                task_id, percent=budget_percent,
            )
        if budget_action == "remove":
            return await self.runtime.resume_task_without_budget(task_id)
        if budget_action == "cancel":
            return self.cancel_task(task_id, "用户因预算超限结束任务")
        if budget_action not in (None, ""):
            raise ValueError(f"未知预算处理动作：{budget_action}")
        for collab in self.repo.collaborations.by_task(task_id):
            if collab.status == "paused":
                await self.runtime.resume_collaboration(collab.id)
        return self.repo.tasks.set_status(task_id, "running") or task

    def cancel_task(self, task_id: str, reason: str = "用户取消任务") -> Task:
        task = self.repo.tasks.get(task_id)
        if task is None:
            raise KeyError("任务不存在")
        for collab in self.repo.collaborations.by_task(task_id):
            if collab.status in ("running", "paused"):
                self.runtime.stop_collaboration(collab.id, reason)
        return self.repo.tasks.set_status(task_id, "cancelled", finished=True,
                                          progress={**task.progress, "cancel_reason": reason}) or task
