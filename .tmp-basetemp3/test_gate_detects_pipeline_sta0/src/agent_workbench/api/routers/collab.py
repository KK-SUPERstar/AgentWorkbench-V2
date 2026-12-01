"""Subscription and collaboration endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from agent_workbench.api.deps import get_log, get_service
from agent_workbench.api.schemas import (
    CollaborationPayload,
    SubscriptionPatch,
    SubscriptionPayload,
)
from agent_workbench.api.serializers import items, to_jsonable
from agent_workbench.application.service import AppService

router = APIRouter(tags=["collaboration"])


# ---- subscriptions ------------------------------------------------------
@router.get("/sessions/{session_id}/subscriptions")
async def list_subscriptions(session_id: str, service: AppService = Depends(get_service)) -> dict:
    return items(service.list_subscriptions(session_id))


@router.post("/sessions/{session_id}/subscriptions")
async def create_subscription(session_id: str, payload: SubscriptionPayload, service: AppService = Depends(get_service), log=Depends(get_log)) -> dict:
    sub = service.create_subscription(
        subscriber_session_id=session_id,
        collaboration_id=payload.collaboration_id,
        source_session_ids=payload.source_session_ids,
        event_kinds=payload.event_kinds,
        filters=payload.filters,
        trigger_mode=payload.trigger_mode,
        wake_authorized=payload.wake_authorized,
        batch_window_ms=payload.batch_window_ms,
        max_events_per_wake=payload.max_events_per_wake,
        max_wakes_per_minute=payload.max_wakes_per_minute,
        cooldown_s=payload.cooldown_s,
        max_chain_depth=payload.max_chain_depth,
        max_inbox_pending=payload.max_inbox_pending,
        priority=payload.priority,
        expires_at=payload.expires_at,
    )
    log.write("agent", "subscription_created", session_id=session_id, subscription_id=sub.id, mode=payload.trigger_mode)
    return to_jsonable(sub)


@router.patch("/subscriptions/{subscription_id}")
async def set_subscription_enabled(subscription_id: str, payload: SubscriptionPatch, service: AppService = Depends(get_service), log=Depends(get_log)) -> dict:
    service.set_subscription_enabled(subscription_id, payload.enabled)
    log.write("agent", "subscription_toggled", subscription_id=subscription_id, enabled=payload.enabled)
    return {"ok": True}


@router.delete("/subscriptions/{subscription_id}")
async def delete_subscription(subscription_id: str, service: AppService = Depends(get_service), log=Depends(get_log)) -> dict:
    service.delete_subscription(subscription_id)
    log.write("agent", "subscription_deleted", subscription_id=subscription_id)
    return {"ok": True}


@router.get("/sessions/{session_id}/subscriptions/status")
async def subscription_status(session_id: str, service: AppService = Depends(get_service)) -> dict:
    return to_jsonable(service.subscription_status(session_id))


@router.get("/sessions/{session_id}/inbox")
async def subscription_inbox(
    session_id: str,
    limit: int = Query(default=100, ge=1, le=1000),
    service: AppService = Depends(get_service),
) -> dict:
    return items(service.subscription_inbox(session_id, limit=limit))


# ---- collaborations -----------------------------------------------------
@router.get("/collaborations")
async def list_collaborations(
    session_id: str | None = Query(default=None),
    service: AppService = Depends(get_service),
) -> dict:
    return items(service.list_collaborations(session_id))


@router.get("/sessions/{session_id}/collaborations")
async def active_collaborations(session_id: str, service: AppService = Depends(get_service)) -> dict:
    return items(service.active_collaborations(session_id))


@router.get("/sessions/{session_id}/signals")
async def signals(
    session_id: str,
    target_session_id: str | None = Query(default=None),
    collaboration_id: str | None = Query(default=None),
    service: AppService = Depends(get_service),
) -> dict:
    return items(service.peer_signals(session_id, target_session_id=target_session_id))


@router.get("/collaborations/{collaboration_id}/edges")
async def collaboration_edges(collaboration_id: str, service: AppService = Depends(get_service)) -> dict:
    collab = service.repo.collaborations.get(collaboration_id)
    if collab is None:
        raise KeyError("协作不存在")
    edges = service.repo.collab_edges.list(collaboration_id)
    return items([
        {"source": edge.source_session_id, "target": edge.target_session_id, "mode": getattr(edge, "mode", None)}
        for edge in edges
    ])


@router.post("/collaborations")
async def start_collaboration(payload: CollaborationPayload, service: AppService = Depends(get_service), log=Depends(get_log)) -> dict:
    members = list(dict.fromkeys(payload.member_session_ids))
    if len(members) < 2:
        raise ValueError("协作至少需要两个会话")
    initiator = payload.initiator_session_id or members[0]
    partner = payload.partner_session_id or next((m for m in members if m != initiator), members[1])
    edges = None
    if payload.edges:
        edges = [(str(edge.get("from")), str(edge.get("to"))) for edge in payload.edges]
    collab = await service.start_collaboration(
        initiator_session_id=initiator,
        partner_session_id=partner,
        mode=payload.mode,
        direction=payload.direction,
        initial_task=payload.objective or "",
        max_deliveries=payload.max_deliveries,
        stop_condition=payload.stop_condition,
        member_session_ids=members,
        edges=edges,
        budget=payload.budget,
    )
    log.write(
        "agent", "collaboration_started", session_id=initiator,
        collaboration_id=collab.id, mode=payload.mode, members=members,
    )
    return to_jsonable(collab)


@router.post("/collaborations/{collaboration_id}/pause")
async def pause_collaboration(collaboration_id: str, service: AppService = Depends(get_service), log=Depends(get_log)) -> dict:
    service.pause_collaboration(collaboration_id)
    log.write("agent", "collaboration_paused", collaboration_id=collaboration_id)
    return {"ok": True}


@router.post("/collaborations/{collaboration_id}/resume")
async def resume_collaboration(collaboration_id: str, service: AppService = Depends(get_service), log=Depends(get_log)) -> dict:
    await service.resume_collaboration(collaboration_id)
    log.write("agent", "collaboration_resumed", collaboration_id=collaboration_id)
    return {"ok": True}


@router.post("/collaborations/{collaboration_id}/stop")
async def stop_collaboration(
    collaboration_id: str,
    reason: str = Query(default="用户结束协作"),
    service: AppService = Depends(get_service),
    log=Depends(get_log),
) -> dict:
    service.stop_collaboration(collaboration_id, reason)
    log.write("agent", "collaboration_stopped", collaboration_id=collaboration_id, reason=reason)
    return {"ok": True}


@router.post("/collaborations/{collaboration_id}/finish")
async def finish_collaboration(
    collaboration_id: str,
    reason: str = Query(default=""),
    service: AppService = Depends(get_service),
    log=Depends(get_log),
) -> dict:
    result = await service.finish_collaboration(collaboration_id, reason)
    log.write("agent", "collaboration_finished", collaboration_id=collaboration_id)
    return to_jsonable(result)