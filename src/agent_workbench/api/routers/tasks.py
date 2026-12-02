"""Task, recovery and turn-verification endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from agent_workbench.api.deps import get_log, get_service
from agent_workbench.api.schemas import (
    ResolveDeliveryPayload,
    ResolveVerificationPayload,
    TaskPayload,
    TaskResumePayload,
)
from agent_workbench.api.serializers import items, to_jsonable
from agent_workbench.application.service import AppService

router = APIRouter(tags=["tasks"])


@router.get("/tasks")
async def list_tasks(
    status: str | None = Query(default=None),
    session_id: str | None = Query(default=None),
    service: AppService = Depends(get_service),
) -> dict:
    return items(service.list_tasks(status=status, session_id=session_id))


@router.get("/tasks/{task_id}")
async def get_task(task_id: str, service: AppService = Depends(get_service)) -> dict:
    task = service.get_task(task_id)
    if task is None:
        raise KeyError("任务不存在")
    return to_jsonable(task)


@router.post("/tasks")
async def create_task(payload: TaskPayload, service: AppService = Depends(get_service), log=Depends(get_log)) -> dict:
    task = service.create_task(
        title=payload.title,
        goal=payload.goal,
        owner_session_id=payload.owner_session_id,
        session_ids=payload.session_ids,
        constraints=payload.constraints,
        budget=payload.budget,
        acceptance=payload.acceptance,
        status=payload.status,
    )
    log.write("agent", "task_created", task_id=task.id, title=task.title)
    return to_jsonable(task)


@router.get("/tasks/{task_id}/sessions")
async def task_sessions(task_id: str, service: AppService = Depends(get_service)) -> dict:
    return {"items": service.task_sessions(task_id)}


@router.get("/tasks/{task_id}/usage")
async def task_usage(task_id: str, service: AppService = Depends(get_service)) -> dict:
    return to_jsonable(service.task_usage(task_id))


@router.get("/tasks/{task_id}/turns")
async def task_turns(task_id: str, service: AppService = Depends(get_service)) -> dict:
    return items(service.task_turns(task_id))


@router.get("/tasks/{task_id}/deliveries")
async def task_deliveries(task_id: str, service: AppService = Depends(get_service)) -> dict:
    return items(service.task_deliveries(task_id))


@router.get("/tasks/{task_id}/budget")
async def task_budget(task_id: str, service: AppService = Depends(get_service)) -> dict:
    return to_jsonable(service.task_budget(task_id))


@router.get("/tasks/{task_id}/budget-events")
async def task_budget_events(task_id: str, service: AppService = Depends(get_service)) -> dict:
    return items(service.task_budget_events(task_id))


@router.post("/tasks/{task_id}/pause")
async def pause_task(
    task_id: str,
    reason: str = Query(default="用户暂停任务"),
    service: AppService = Depends(get_service),
    log=Depends(get_log),
) -> dict:
    task = service.pause_task(task_id, reason)
    log.write("agent", "task_paused", task_id=task_id, reason=reason)
    return to_jsonable(task)


@router.post("/tasks/{task_id}/resume")
async def resume_task(task_id: str, payload: TaskResumePayload, service: AppService = Depends(get_service), log=Depends(get_log)) -> dict:
    task = await service.resume_task(
        task_id, budget_action=payload.budget_action, budget_percent=payload.budget_percent,
    )
    log.write(
        "audit", "task_resumed", level="warn" if payload.budget_action else "info",
        task_id=task_id, budget_action=payload.budget_action,
    )
    return to_jsonable(task)


@router.post("/tasks/{task_id}/cancel")
async def cancel_task(
    task_id: str,
    reason: str = Query(default="用户取消任务"),
    service: AppService = Depends(get_service),
    log=Depends(get_log),
) -> dict:
    task = service.cancel_task(task_id, reason)
    log.write("audit", "task_cancelled", level="warn", task_id=task_id, reason=reason)
    return to_jsonable(task)


@router.get("/tasks-recovery")
async def tasks_needing_recovery(service: AppService = Depends(get_service)) -> dict:
    return items(service.tasks_needing_recovery())


# ---- uncertain deliveries -----------------------------------------------
@router.get("/recovery/uncertain")
async def uncertain_deliveries(service: AppService = Depends(get_service)) -> dict:
    return items(service.uncertain_deliveries())


@router.get("/recovery/{delivery_id}/actions")
async def recovery_actions(delivery_id: str, service: AppService = Depends(get_service)) -> dict:
    return items(service.recovery_actions(delivery_id))


@router.get("/recovery/{delivery_id}/effects")
async def external_effects(delivery_id: str, service: AppService = Depends(get_service)) -> dict:
    return items(service.external_effects(delivery_id))


@router.post("/recovery/{delivery_id}/resolve")
async def resolve_delivery(delivery_id: str, payload: ResolveDeliveryPayload, service: AppService = Depends(get_service), log=Depends(get_log)) -> dict:
    result = await service.resolve_uncertain_delivery(
        delivery_id, payload.action, note=payload.note, force=payload.force,
    )
    log.write(
        "audit", "uncertain_delivery_resolved", level="warn",
        delivery_id=delivery_id, action=payload.action, force=payload.force,
    )
    return to_jsonable(result)


# ---- turn verification ---------------------------------------------------
@router.get("/verifications/pending")
async def pending_verifications(service: AppService = Depends(get_service)) -> dict:
    return items(service.pending_turn_verifications())


@router.post("/verifications/{turn_id}/resolve")
async def resolve_verification(turn_id: str, payload: ResolveVerificationPayload, service: AppService = Depends(get_service), log=Depends(get_log)) -> dict:
    service.resolve_turn_verification(turn_id, payload.status, note=payload.note)
    log.write("audit", "turn_verification_resolved", level="warn", turn_id=turn_id, status=payload.status)
    return {"ok": True}