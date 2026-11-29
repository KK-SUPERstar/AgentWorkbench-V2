from __future__ import annotations

from typing import Any

import asyncio

from agent_workbench.config import (
    DEFAULT_IDLE_SCAN_INTERVAL,
    DEFAULT_MAX_CONCURRENT_INFERENCE,
    memory_dir,
)
from agent_workbench.domain.entities import Collaboration, Task, Turn, utc_now
from agent_workbench.domain.enums import (
    CollaborationDirection,
    CollaborationMode,
    CollaborationStatus,
    DeliveryStatus,
)
from agent_workbench.messaging.bus import DurableMessageBus
from agent_workbench.runtime.budget import BudgetReport, TaskBudgetService
from agent_workbench.runtime.conversation import ConversationManager
from agent_workbench.runtime.events import EventBus
from agent_workbench.runtime.memory import MemoryService
from agent_workbench.runtime.session_worker import SessionWorker
from agent_workbench.security.credentials import CredentialStore
from agent_workbench.storage.repositories import Repository
from agent_workbench.utils.ids import new_id
from agent_workbench.utils.redact import redact


class RuntimeManager:
    """Owns session workers, the global inference limit and collaboration relay."""

    def __init__(
        self,
        *,
        repo: Repository,
        credentials: CredentialStore,
        event_bus: EventBus,
        conversations: ConversationManager,
        max_concurrent_inference: int = DEFAULT_MAX_CONCURRENT_INFERENCE,
        memory: MemoryService | None = None,
    ):
        self.repo = repo
        self.credentials = credentials
        self.event_bus = event_bus
        self.conversations = conversations
        self.memory = memory or MemoryService(memory_dir() / "memory.db", project_id="default")
        self.budget = TaskBudgetService(repo)
        self.semaphore = asyncio.Semaphore(max(1, max_concurrent_inference))
        self.workers: dict[str, SessionWorker] = {}
        self.bus = DurableMessageBus(repo, event_bus)
        self.bus.set_wake(self._wake)
        self._started = False
        self._watchdog_task: asyncio.Task | None = None
        self.idle_scan_interval = DEFAULT_IDLE_SCAN_INTERVAL

    async def start(self) -> None:
        if self._started:
            return
        self._started = True
        interrupted = self.repo.turns.mark_interrupted()
        uncertain_tools = self.repo.turns.mark_running_tools_uncertain()
        uncertain_effects = self.repo.external_effects.mark_running_uncertain()
        uncertain = self.bus.recover_startup()
        if interrupted or uncertain_tools or uncertain_effects:
            self.event_bus.emit(
                "runtime", None, status="recovered_interrupted",
                interrupted_turns=interrupted, uncertain_tools=uncertain_tools,
                uncertain_effects=uncertain_effects,
            )
        if uncertain:
            self.event_bus.emit("delivery", None, status="recovered_uncertain", count=uncertain)
        self.mark_tasks_recovery_required()
        await self.scan_pending()
        self._watchdog_task = asyncio.create_task(self._watchdog_loop(), name="runtime-idle-watchdog")

    async def scan_pending(self) -> list[str]:
        """Wake sessions with durable pending deliveries.

        This is a safety net for lost asyncio wake-ups. SQLite remains the
        source of truth; the scan itself never calls a model.
        """
        woken: list[str] = []
        for session in self.repo.sessions.list(include_archived=True):
            if session.archived:
                continue
            pending = self.repo.deliveries.pending_count(session.id)
            collab = self.repo.collaborations.active_for_session(session.id)
            if pending or collab:
                self.ensure_worker(session.id)
            if pending:
                await self.bus.notify_pending(session.id)
                woken.append(session.id)
        return woken

    async def _watchdog_loop(self) -> None:
        while self._started:
            try:
                await asyncio.sleep(self.idle_scan_interval)
            except asyncio.CancelledError:
                return
            if not self._started:
                return
            try:
                woken = await self.scan_pending()
                self.event_bus.emit(
                    "runtime", None, status="idle_scan",
                    interval_s=self.idle_scan_interval, woken_sessions=woken,
                )
            except Exception as exc:  # noqa: BLE001
                self.event_bus.emit("error", None, message=f"空闲扫描失败：{redact(str(exc))}")

    def ensure_worker(self, session_id: str) -> SessionWorker:
        worker = self.workers.get(session_id)
        if worker is None:
            worker = SessionWorker(
                session_id,
                repo=self.repo,
                bus=self.bus,
                event_bus=self.event_bus,
                conversations=self.conversations,
                credentials=self.credentials,
                manager=self,
                inference_semaphore=self.semaphore,
                memory=self.memory,
            )
            self.workers[session_id] = worker
            worker.start()
        return worker

    async def _wake(self, session_id: str) -> None:
        self.ensure_worker(session_id).wake_delivery()

    def submit_user_message(self, session_id: str, text: str) -> None:
        session = self.repo.sessions.get(session_id)
        if session is None:
            raise KeyError("会话不存在")
        if session.archived:
            raise ValueError("会话已归档")
        if not text.strip():
            raise ValueError("消息不能为空")
        self.ensure_worker(session_id).enqueue_user(text)

    def stop_session(self, session_id: str) -> bool:
        worker = self.workers.get(session_id)
        return bool(worker and worker.stop_current())

    def pending_count(self, session_id: str) -> int:
        worker = self.workers.get(session_id)
        queued = worker.pending_count if worker else 0
        return queued + self.repo.deliveries.pending_count(session_id)

    async def on_turn_completed(self, worker: SessionWorker, turn: Turn, output: str, result: Any) -> None:
        if turn.task_id:
            report = self.check_task_budget(turn.task_id, stop_workers=False)
            if report is not None and report.blocked:
                return
        if not turn.collaboration_id:
            return
        collab = self.repo.collaborations.get(turn.collaboration_id)
        if collab is None or collab.status != CollaborationStatus.RUNNING.value:
            return
        if collab.mode != CollaborationMode.RELAY.value:
            return
        if collab.direction == CollaborationDirection.ONE_WAY.value and turn.session_id != collab.initiator_session_id:
            return
        targets = self.repo.collab_edges.targets(collab.id, turn.session_id)
        if not targets and not self.repo.collab_edges.list(collab.id):
            # Backward compatibility only for collaborations created before the graph migration.
            # An explicit graph with no outgoing edge for this session is terminal for it.
            fallback = (
                collab.partner_session_id
                if turn.session_id == collab.initiator_session_id
                else collab.initiator_session_id
            )
            targets = [fallback]
        if not output.strip():
            return
        for target in targets:
            if target == turn.session_id:
                continue
            delivery, reason = await self.bus.enqueue(
                collaboration_id=collab.id,
                sender_session_id=turn.session_id,
                recipient_session_id=target,
                body=output,
                source_turn_id=turn.id,
                causation_id=turn.id,
                task_id=turn.task_id,
            )
            if delivery is None:
                self.event_bus.emit(
                    "collaboration", collab.id, status="delivery_skipped",
                    reason=reason, collaboration_id=collab.id, target_session_id=target,
                )
                if reason == "达到最大投递轮数" and collab.task_id:
                    self.repo.tasks.set_status(collab.task_id, "completed", finished=True)
            elif turn.task_id:
                task = self.repo.tasks.get(turn.task_id)
                if task is not None:
                    progress = dict(task.progress)
                    progress["delivery_count"] = int(progress.get("delivery_count", 0)) + 1
                    self.repo.tasks.update_progress(turn.task_id, progress)

    def mark_tasks_recovery_required(self) -> int:
        """Flag Tasks whose interrupted/uncertain work needs a human decision."""
        flagged = 0
        task_ids = {delivery.task_id for delivery in self.repo.recovery.list_uncertain() if delivery.task_id}
        for row in self.repo.db.query(
            "SELECT DISTINCT task_id FROM turns WHERE status='interrupted' AND task_id IS NOT NULL"
        ):
            task_ids.add(str(row["task_id"]))
        for task_id in task_ids:
            task = self.repo.tasks.get(task_id)
            if task is None or task.status in {"completed", "cancelled"}:
                continue
            progress = dict(task.progress)
            if progress.get("recovery_required") and progress.get("recovery_reason") == "interrupted":
                continue
            progress.update({
                "recovery_required": True,
                "recovery_reason": "interrupted",
                "recovery_flagged_at": utc_now(),
            })
            self.repo.tasks.update_progress(task_id, progress)
            flagged += 1
            self.event_bus.emit(
                "task", task_id, status="recovery_required", reason="interrupted",
                task_id=task_id,
            )
        return flagged

    def check_task_budget(
        self, task_id: str, *, pause: bool = True, stop_workers: bool = True,
        provisional: dict[str, int] | None = None,
    ) -> BudgetReport | None:
        report = self.budget.evaluate(task_id, provisional=provisional)
        if report is None:
            return None
        task = self.repo.tasks.get(task_id)
        if task is None or not report.blocked or task.status in {"completed", "cancelled"}:
            return report
        already_blocked = task.status == "paused" and bool(task.progress.get("budget_blocked"))
        if already_blocked or not pause:
            return report
        self.budget.pause(task, report)
        for collab in self.repo.collaborations.by_task(task_id):
            if collab.status == CollaborationStatus.RUNNING.value:
                self.pause_collaboration(collab.id)
        if stop_workers:
            for session_id in self.repo.tasks.sessions(task_id):
                worker = self.workers.get(session_id)
                if worker and worker.current_turn_id:
                    worker.stop_current()
        self.event_bus.emit(
            "task", task_id, status="budget_exceeded",
            task_id=task_id, report=report.to_dict(), reason=report.reason(),
        )
        return report

    async def resume_task_budget_override(self, task_id: str, note: str = "人工确认超预算继续") -> Task:
        task = self.repo.tasks.get(task_id)
        if task is None:
            raise KeyError("任务不存在")
        report = self.budget.evaluate(task_id)
        progress = dict(task.progress)
        progress["budget_override"] = True
        progress["budget_override_at"] = utc_now()
        progress["budget_override_note"] = note
        progress["recovery_required"] = False
        progress["recovery_reason"] = None
        updated = self.repo.tasks.set_status(task_id, "running", progress=progress) or task
        for collab in self.repo.collaborations.by_task(task_id):
            if collab.status == CollaborationStatus.PAUSED.value:
                await self.resume_collaboration(collab.id)
        if report is not None and report.exceeded:
            self.budget.record(task_id, report, "manual_override", note)
        self.event_bus.emit("task", task_id, status="budget_override", task_id=task_id, note=note)
        return updated

    async def start_collaboration(
        self,
        *,
        initiator_session_id: str,
        partner_session_id: str,
        mode: str,
        direction: str,
        initial_task: str,
        max_deliveries: int = 20,
        stop_condition: str | None = None,
        member_session_ids: list[str] | None = None,
        edges: list[tuple[str, str]] | None = None,
        budget: dict[str, Any] | None = None,
    ) -> Collaboration:
        members = list(dict.fromkeys(member_session_ids or [initiator_session_id, partner_session_id]))
        if initiator_session_id not in members:
            raise ValueError("发起会话必须在协作成员中")
        if partner_session_id not in members or partner_session_id == initiator_session_id:
            raise ValueError("配对会话必须是另一个协作成员")
        if len(members) < 2:
            raise ValueError("协作至少需要两个会话")
        if len(set(members)) != len(members):
            raise ValueError("协作成员不能重复")
        sessions = {}
        for session_id in members:
            session = self.repo.sessions.get(session_id)
            if session is None:
                raise KeyError(f"协作会话不存在：{session_id}")
            if session.archived:
                raise ValueError("归档会话不能参与协作")
            sessions[session_id] = session
            existing = self.repo.collaborations.active_for_session(session_id)
            if existing is not None:
                raise ValueError(f"会话 {session.name} 已有进行中的协作")
        if mode not in {m.value for m in CollaborationMode}:
            raise ValueError("未知协作模式")
        if direction not in {d.value for d in CollaborationDirection}:
            raise ValueError("未知协作方向")
        if direction == CollaborationDirection.ONE_WAY.value and len(members) > 2 and not edges:
            edges = [(members[i], members[i + 1]) for i in range(len(members) - 1)]
        if direction == CollaborationDirection.TWO_WAY.value and len(members) > 2 and not edges:
            raise ValueError("多会话双向协作必须显式提供通信边")

        collab = Collaboration(
            id=new_id("collab"),
            mode=mode,
            initiator_session_id=initiator_session_id,
            partner_session_id=partner_session_id,
            direction=direction,
            status=CollaborationStatus.RUNNING.value,
            max_deliveries=max(1, int(max_deliveries)),
            initial_task=initial_task,
            stop_condition=stop_condition,
        )
        task_budget = {"max_deliveries": max(1, int(max_deliveries))}
        task_budget.update(budget or {})
        task = Task(
            id=new_id("task"),
            title=(initial_task or "协作任务").strip()[:120] or "协作任务",
            goal=initial_task,
            status="running",
            owner_session_id=initiator_session_id,
            budget=task_budget,
            progress={"collaboration_id": collab.id, "delivery_count": 0},
            acceptance={"stop_condition": stop_condition} if stop_condition else {},
        )
        self.repo.tasks.create(task, members)
        collab.task_id = task.id
        self.repo.collaborations.create(collab)
        for session_id in members:
            role = "initiator" if session_id == initiator_session_id else (
                "partner" if session_id == partner_session_id else "member"
            )
            self.repo.collaborations.add_member(collab.id, session_id, role)
        if edges:
            for source, target in edges:
                if source not in sessions or target not in sessions:
                    raise ValueError("通信边的端点必须是协作成员")
                if source == target:
                    raise ValueError("通信边不能指向自己")
                self.repo.collab_edges.add(collab.id, source, target)
        elif len(members) == 2:
            self.repo.collab_edges.add(collab.id, initiator_session_id, partner_session_id)
            if direction == CollaborationDirection.TWO_WAY.value:
                self.repo.collab_edges.add(collab.id, partner_session_id, initiator_session_id)

        self.ensure_worker(initiator_session_id).enqueue_user(initial_task, collaboration_id=collab.id)
        for session_id in members:
            self.ensure_worker(session_id)
            self.event_bus.emit("collaboration", session_id, status="started", collaboration=self._collab_dict(collab))
        return collab

    def pause_collaboration(self, collaboration_id: str) -> None:
        collab = self.repo.collaborations.get(collaboration_id)
        if collab is None:
            raise KeyError("协作不存在")
        self.repo.collaborations.update_status(collaboration_id, CollaborationStatus.PAUSED.value)
        if collab.task_id:
            self.repo.tasks.set_status(collab.task_id, "paused")
        for session_id in self.repo.collaborations.members(collaboration_id):
            self.event_bus.emit("collaboration", session_id, status="paused", collaboration_id=collaboration_id)

    async def resume_collaboration(self, collaboration_id: str) -> None:
        collab = self.repo.collaborations.get(collaboration_id)
        if collab is None:
            raise KeyError("协作不存在")
        if collab.status != CollaborationStatus.PAUSED.value:
            return
        self.repo.collaborations.update_status(collaboration_id, CollaborationStatus.RUNNING.value)
        if collab.task_id:
            self.repo.tasks.set_status(collab.task_id, "running")
        for session_id in self.repo.collaborations.members(collaboration_id):
            if self.repo.deliveries.pending_count(session_id):
                await self.bus.notify_pending(session_id)
            self.event_bus.emit("collaboration", session_id, status="resumed", collaboration_id=collaboration_id)

    def stop_collaboration(self, collaboration_id: str, reason: str = "用户结束协作") -> None:
        collab = self.repo.collaborations.get(collaboration_id)
        if collab is None:
            raise KeyError("协作不存在")
        self.repo.collaborations.update_status(collaboration_id, CollaborationStatus.ENDED.value, reason=reason)
        if collab.task_id:
            self.repo.tasks.set_status(collab.task_id, "cancelled", finished=True)
        self.repo.deliveries.cancel_for_collaboration(collaboration_id, reason)
        for session_id in self.repo.collaborations.members(collaboration_id):
            worker = self.workers.get(session_id)
            if worker and worker.current_turn_id:
                turn = self.repo.turns.get(worker.current_turn_id)
                if turn and turn.collaboration_id == collaboration_id:
                    worker.stop_current()
            self.event_bus.emit("collaboration", session_id, status="ended", collaboration_id=collaboration_id, reason=reason)

    async def finish_collaboration(self, collaboration_id: str, reason: str = "") -> dict[str, Any]:
        collab = self.repo.collaborations.get(collaboration_id)
        if collab is None:
            return {"status": "error", "error": "协作不存在"}
        if collab.status != CollaborationStatus.RUNNING.value:
            return {"status": "ok", "note": f"协作已处于 {collab.status} 状态"}
        self.repo.collaborations.update_status(
            collaboration_id, CollaborationStatus.ENDED.value, reason=reason or "模型结束协作"
        )
        if collab.task_id:
            self.repo.tasks.set_status(collab.task_id, "completed", finished=True)
        self.repo.deliveries.cancel_for_collaboration(collaboration_id, reason or "模型结束协作")
        for session_id in self.repo.collaborations.members(collaboration_id):
            self.event_bus.emit("collaboration", session_id, status="ended", collaboration_id=collaboration_id, reason=reason)
        return {"status": "ok", "collaboration_id": collaboration_id, "state": "ended"}

    async def send_from_collaboration(
        self,
        collaboration_id: str,
        sender_session_id: str,
        target_session_id: str,
        content: str,
        source_turn_id: str | None,
    ) -> dict[str, Any]:
        collab = self.repo.collaborations.get(collaboration_id)
        if collab is None:
            return {"status": "denied", "error": "协作不存在"}
        if collab.status != CollaborationStatus.RUNNING.value:
            return {"status": "denied", "error": f"协作状态为 {collab.status}，不能发送"}
        members = set(self.repo.collaborations.members(collaboration_id))
        if sender_session_id not in members or target_session_id not in members:
            return {"status": "denied", "error": "目标会话不在本次协作授权范围内"}
        if sender_session_id == target_session_id:
            return {"status": "denied", "error": "不能向自己发送消息"}
        allowed_targets = set(self.repo.collab_edges.targets(collaboration_id, sender_session_id))
        if allowed_targets and target_session_id not in allowed_targets:
            return {"status": "denied", "error": "该目标不在当前会话的出边授权范围内"}
        delivery, reason = await self.bus.enqueue(
            collaboration_id=collaboration_id,
            sender_session_id=sender_session_id,
            recipient_session_id=target_session_id,
            body=content,
            source_turn_id=source_turn_id,
            causation_id=source_turn_id,
            task_id=collab.task_id,
        )
        if delivery is None:
            return {"status": "denied" if "状态" in reason or "授权" in reason else "error", "error": reason}
        return {"status": "queued", "delivery_id": delivery.id}

    def active_collaboration(self, session_id: str) -> Collaboration | None:
        return self.repo.collaborations.active_for_session(session_id)

    async def shutdown(self) -> None:
        self._started = False
        if self._watchdog_task is not None:
            self._watchdog_task.cancel()
            try:
                await self._watchdog_task
            except (asyncio.CancelledError, Exception):
                pass
            self._watchdog_task = None
        for worker in list(self.workers.values()):
            await worker.shutdown()
        self.workers.clear()

    def _collab_dict(self, collab: Collaboration) -> dict[str, Any]:
        return {
            "id": collab.id,
            "mode": collab.mode,
            "initiator_session_id": collab.initiator_session_id,
            "partner_session_id": collab.partner_session_id,
            "direction": collab.direction,
            "status": collab.status,
            "max_deliveries": collab.max_deliveries,
            "delivery_count": collab.delivery_count,
            "member_ids": self.repo.collaborations.members(collab.id),
            "edges": [
                [edge.source_session_id, edge.target_session_id]
                for edge in self.repo.collab_edges.list(collab.id)
            ],
        }
