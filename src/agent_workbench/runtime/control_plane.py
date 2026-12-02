"""Execution Control Plane mixin：暂停/恢复控制（挂在 RuntimeManager 上）。

与 RuntimeManager 分离以控制规模；manager 继承本 mixin，
pipeline 经 ``manager.pause_for_control`` 调用。
"""
from __future__ import annotations

from typing import Any

from agent_workbench.domain.entities import Task, utc_now
from agent_workbench.domain.enums import CollaborationStatus


class ControlPlaneMixin:
    """控制面暂停：步数/预算耗尽→检查点+Task paused_budget，不判失败。"""

    def cancel_context(self, context_id: str) -> bool:
        """按执行上下文取消（G08）：入参是 context_id，永远不按 agent_id 查找；
        取消一个任务不会碰到同一 Agent 在其他会话/群组里的 turn。"""
        worker = self.workers.get(context_id)
        return bool(worker and worker.stop_current())

    def pause_for_control(self, task_id: str, reason: str, checkpoint_id: str = "") -> Task | None:
        task = self.repo.tasks.get(task_id)
        if task is None or task.status in ("completed", "cancelled"):
            return None
        for collab in self.repo.collaborations.by_task(task_id):
            if collab.status == CollaborationStatus.RUNNING.value:
                self.pause_collaboration(collab.id)
        updated = self.repo.tasks.set_status(task_id, "paused", progress={
            **task.progress,
            "control_status": "paused_budget", "control_reason": reason,
            "control_checkpoint": checkpoint_id, "control_at": utc_now(),
        }) or task
        self.event_bus.emit("execution.checkpoint.created", task_id, task_id=task_id, checkpoint_id=checkpoint_id, reason=reason)
        self.event_bus.emit("execution.paused_budget", task_id, task_id=task_id, reason=reason, checkpoint_id=checkpoint_id)
        return updated
