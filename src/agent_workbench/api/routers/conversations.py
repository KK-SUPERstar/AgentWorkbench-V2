"""统一消息 API（R3-MSG 一期）。

契约：``docs/messaging/API-CONTRACT.md``。路由只做参数映射与响应组装，
写入核心是 ``ConversationStore.append``（群组）与既有 ``send_message``（Direct 兼容）。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from agent_workbench.api.deps import get_log, get_service
from agent_workbench.api.schemas import ConversationMessagePayload
from agent_workbench.application.service import AppService
from agent_workbench.messaging.conversations import ConversationStore, split_conversation_id

router = APIRouter(tags=["messaging"])

# task:<session_id> 是群组接力的内部 inbox，不对外暴露消息接口。
_EXPOSED_TYPES = frozenset({"group", "direct"})

# 契约状态 ← 一期落地状态（STATE-MACHINE.md 第 3 节）
_STAGE = {
    "queued": "queued",
    "claimed": "delivered",
    "running": "processing",
    "completed": "completed",
    "failed": "failed",
    "uncertain": "failed",
    "cancelled": "cancelled",
    "requeued": "retry",
}


def _store(service: AppService) -> ConversationStore:
    return ConversationStore(service.repo.db)


def _stage(status: str) -> str:
    return _STAGE.get(status, status)


def _delivery_dict(delivery: Any) -> dict[str, Any]:
    return {
        "delivery_id": delivery.id,
        "message_id": getattr(delivery, "message_id", None),
        "target_session_id": delivery.recipient_session_id,
        "sender_session_id": delivery.sender_session_id,
        "status": delivery.status,
        "stage": _stage(delivery.status),
        "attempts": delivery.attempt_count,
        "last_error": delivery.error,
        "created_at": delivery.created_at,
        "updated_at": delivery.completed_at or delivery.claimed_at or delivery.created_at,
    }


def _direct_dto(message: Any, conversation_id: str, session_id: str,
                client_message_id: str | None) -> dict[str, Any]:
    return {
        "message_id": message.id,
        "conversation_id": conversation_id,
        "conversation_type": "direct",
        "sequence": message.seq,
        "sender_id": "user" if message.role == "user" else session_id,
        "sender_type": "user" if message.role == "user" else "agent",
        "content": message.content,
        "source_session_id": session_id,
        "source_turn_id": None,
        "delivery_id": None,
        "target_session_id": session_id,
        "causation_id": None,
        "client_message_id": client_message_id,
        "status": "created",
        "metadata": message.metadata or {},
        "created_at": message.created_at,
    }


@router.post("/conversations/{conversation_id}/messages")
async def create_message(
    conversation_id: str,
    payload: ConversationMessagePayload,
    response: Response,
    service: AppService = Depends(get_service),
    log=Depends(get_log),
) -> dict:
    if not payload.content.strip():
        raise ValueError("消息不能为空")
    store = _store(service)
    resolved = store.resolve(conversation_id)
    if resolved is None:
        raise KeyError("会话不存在")
    kind, ref = split_conversation_id(resolved)
    if kind not in _EXPOSED_TYPES:
        raise KeyError("该会话类型暂不开放消息接口")

    if kind == "group":
        if not payload.sender_session_id:
            raise ValueError("群组消息必须提供 sender_session_id")
        result = await service.send_group_message(
            ref,
            payload.sender_session_id,
            payload.content,
            payload.mentions,
            payload.client_message_id,
        )
        if result.get("status") in ("error", "denied"):
            raise ValueError(str(result.get("error") or "发送失败"))
        message = store.get(str(result.get("message_id") or ""))
        if message is None:
            raise KeyError("消息落库失败")
        deliveries = service.repo.deliveries.list_for_message(message.id)
        response.status_code = 200 if result.get("status") == "duplicate" else 201
        log.write(
            "agent", "message_created", conversation_id=resolved,
            message_id=message.id, sequence=message.sequence,
        )
        return {"message": message.to_dict(),
                "deliveries": [_delivery_dict(item) for item in deliveries]}

    # Direct：一期保持现有 Session 消息路径，只做 DTO 统一。
    session = service.get_session(ref)
    if session is None:
        raise KeyError("会话不存在")
    service.send_message(ref, payload.content)
    rows = [m for m in service.messages(ref) if getattr(m, "role", "") == "user"]
    if not rows:
        raise KeyError("消息落库失败")
    response.status_code = 201
    return {"message": _direct_dto(rows[-1], resolved, ref, payload.client_message_id),
            "deliveries": []}


@router.get("/conversations/{conversation_id}/messages")
async def list_messages(
    conversation_id: str,
    limit: int = Query(default=50, ge=1, le=200),
    before: int | None = Query(default=None, ge=1),
    service: AppService = Depends(get_service),
) -> dict:
    store = _store(service)
    resolved = store.resolve(conversation_id)
    if resolved is None:
        raise KeyError("会话不存在")
    kind, ref = split_conversation_id(resolved)
    if kind not in _EXPOSED_TYPES:
        raise KeyError("该会话类型暂不开放消息接口")

    if kind == "group":
        if service.group_detail(ref) is None:
            raise KeyError("群组不存在")
        rows, has_more = store.page(resolved, limit=limit, before=before)
        return {
            "items": [item.to_dict() for item in rows],
            "has_more": has_more,
            "next_before": rows[0].sequence if (has_more and rows) else None,
        }

    # Direct：复用 session messages，映射成统一 DTO。
    all_rows = list(service.messages(ref))
    candidates = [m for m in all_rows if before is None or int(getattr(m, "seq", 0)) < before]
    has_more = len(candidates) > limit
    window = candidates[-limit:]
    return {
        "items": [_direct_dto(m, resolved, ref, None) for m in window],
        "has_more": has_more,
        "next_before": int(getattr(window[0], "seq", 0)) if (has_more and window) else None,
    }


@router.get("/messages/{message_id}")
async def get_message(
    message_id: str,
    service: AppService = Depends(get_service),
) -> dict:
    store = _store(service)
    message = store.get(message_id)
    if message is not None:
        deliveries = service.repo.deliveries.list_for_message(message_id)
        return {"message": message.to_dict(),
                "deliveries": [_delivery_dict(item) for item in deliveries]}

    legacy = service.repo.messages.get(message_id)
    if legacy is None:
        raise KeyError("消息不存在")
    conversation_id = f"direct:{legacy.session_id}"
    deliveries = service.repo.deliveries.list_for_message(message_id)
    return {"message": _direct_dto(legacy, conversation_id, legacy.session_id, None),
            "deliveries": [_delivery_dict(item) for item in deliveries]}


@router.get("/messages/{message_id}/deliveries")
async def list_deliveries(
    message_id: str,
    service: AppService = Depends(get_service),
) -> dict:
    deliveries = service.repo.deliveries.list_for_message(message_id)
    if not deliveries and service.repo.messages.get(message_id) is None \
            and _store(service).get(message_id) is None:
        raise KeyError("消息不存在")
    return {"items": [_delivery_dict(item) for item in deliveries]}


@router.post("/messages/{message_id}/retry", status_code=202)
async def retry_deliveries(
    message_id: str,
    service: AppService = Depends(get_service),
    log=Depends(get_log),
) -> dict:
    deliveries = service.repo.deliveries.list_for_message(message_id)
    if not deliveries:
        raise KeyError("消息不存在或没有关联投递")
    retryable = [item for item in deliveries if item.status in ("failed", "uncertain")]
    if not retryable:
        raise HTTPException(status_code=409, detail="not_retryable")
    retried: list[str] = []
    for item in retryable:
        if service.repo.deliveries.retry_failed(item.id):
            retried.append(item.id)
            service.runtime.ensure_worker(item.recipient_session_id).wake_delivery()
    service.event_bus.emit(
        "message.retrying", None, message_id=message_id,
        deliveries=retried, count=len(retried),
    )
    log.write("agent", "message_retried", message_id=message_id, deliveries=retried)
    return {"retried": retried, "count": len(retried)}
