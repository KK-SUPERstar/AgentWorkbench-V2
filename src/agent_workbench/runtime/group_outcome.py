"""A03/A11：把轮次终态结果交给群组控制器的职责（从 SessionWorker 拆出）。"""

from __future__ import annotations

import asyncio
from typing import Any

from agent_workbench.domain.entities import Turn
from agent_workbench.utils.redact import redact


class GroupOutcomeMixin:
    """一次 turn 的确定终态只通知群组控制器一次。

    普通异常、守卫取消、用户停止、预算暂停都走这里；由
    ``on_group_turn_failed`` 按异常类型决定"重试 / 终止 / 不接力"，
    而不是每个 catch 分支各自决定是否通知编排。
    """

    def _notify_group_outcome(self, turn: Turn, exc: BaseException) -> None:
        if turn.id in self._group_notified_turns:
            return
        self._group_notified_turns.add(turn.id)
        self._schedule_group_failure(turn, exc)

    def _notify_group_budget_paused(self, request: Any) -> None:
        """预算暂停：只上报原因，不触发重试（预算恢复由人工 force_budget 决定）。"""
        collaboration_id = request.collaboration_id
        if not collaboration_id:
            return
        group = self.manager._group_for_collaboration(collaboration_id)
        if group is None:
            return
        self.event_bus.emit(
            "group", None, status="budget_paused", group_id=group.id,
            session_id=self.session_id, collaboration_id=collaboration_id,
            reason="task_budget_blocked",
        )

    def _schedule_group_failure(self, turn: Turn, exc: BaseException) -> None:
        """把失败轮次交给群组控制器决定"重试还是终止"。

        turn 收尾是同步路径，而重投递是 async（同一个 Session 不能重入执行），
        因此挂一个后台任务；任务异常只记录事件，不允许反向影响 turn 状态。
        """
        hook = getattr(self.manager, "on_group_turn_failed", None)
        if hook is None:
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        task = loop.create_task(hook(turn, exc))
        pending = getattr(self.manager, "_group_retry_tasks", None)
        if pending is None:
            pending = set()
            self.manager._group_retry_tasks = pending
        pending.add(task)
        task.add_done_callback(pending.discard)
        task.add_done_callback(self._log_group_retry_failure)

    def _log_group_retry_failure(self, task: asyncio.Task) -> None:
        if task.cancelled():
            return
        exc = task.exception()
        if exc is not None:
            self.event_bus.emit(
                "error", self.session_id, message=f"群组失败重试调度失败：{redact(str(exc))}"
            )