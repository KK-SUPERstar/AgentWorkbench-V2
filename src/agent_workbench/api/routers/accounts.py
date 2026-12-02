"""Web account and Codex account endpoints."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from fastapi import APIRouter, Depends, Query

from agent_workbench.api.deps import get_log, get_service
from agent_workbench.api.schemas import WebAccountPayload
from agent_workbench.api.serializers import items, to_jsonable
from agent_workbench.application.service import AppService

router = APIRouter(tags=["accounts"])

logger = logging.getLogger(__name__)

_controller: Any = None


def _codex_controller():
    """Lazily create the Codex account controller (owns a dedicated event loop)."""
    global _controller
    if _controller is None:
        from agent_workbench.application.codex_accounts import CodexAccountController

        _controller = CodexAccountController()
    return _controller


def close_codex_controller() -> None:
    global _controller
    if _controller is not None:
        try:
            _controller.close()
        except Exception as exc:  # noqa: BLE001
            logger.error("CodexAccountController.close 失败: %s", exc)
        _controller = None


@router.get("/web-accounts")
async def list_web_accounts(service: AppService = Depends(get_service)) -> dict:
    return items(service.list_web_accounts())


@router.post("/web-accounts")
async def create_web_account(payload: WebAccountPayload, service: AppService = Depends(get_service), log=Depends(get_log)) -> dict:
    account = service.create_web_account(
        label=payload.label, url=payload.url, platform=payload.platform, user_data_dir=payload.user_data_dir,
    )
    log.write("audit", "web_account_created", account_id=getattr(account, "id", None), platform=payload.platform)
    return to_jsonable(account)


@router.delete("/web-accounts/{account_id}")
async def delete_web_account(account_id: str, service: AppService = Depends(get_service), log=Depends(get_log)) -> dict:
    removed = service.delete_web_account(account_id)
    log.write("audit", "web_account_deleted", level="warn", account_id=account_id, removed=removed)
    return {"ok": bool(removed)}


@router.get("/web-accounts/{account_id}/busy")
async def web_account_busy(account_id: str, service: AppService = Depends(get_service)) -> dict:
    return {"account_id": account_id, "busy": bool(service.web_account_busy(account_id))}


@router.get("/codex/accounts")
async def codex_accounts(
    home_mode: str | None = Query(default=None),
    with_status: bool = Query(default=True),
    log=Depends(get_log),
) -> dict:
    controller = _codex_controller()
    info = controller.describe(home_mode)
    if with_status and info.get("command"):
        try:
            status = await asyncio.wait_for(controller.status(info["home_mode"]), timeout=50)
            info = status
        except asyncio.TimeoutError:
            info["ok"] = False
            info["error"] = "timeout"
        except Exception as exc:  # noqa: BLE001
            info["ok"] = False
            info["error"] = f"{type(exc).__name__}: {exc}"
    log.write("audit", "codex_account_read", home_mode=info.get("home_mode"), ok=info.get("ok"))
    return to_jsonable(info)


@router.post("/codex/accounts/login")
async def codex_login(
    home_mode: str = Query(default="shared"),
    device_code: bool = Query(default=False),
    log=Depends(get_log),
) -> dict:
    controller = _codex_controller()
    result = await controller.start_login(home_mode, device_code=device_code)
    login_id = str(result.get("loginId") or "")
    log.write("audit", "codex_login_started", level="warn", home_mode=home_mode, login_id=login_id)
    return to_jsonable({"ok": bool(login_id), "login_id": login_id, "raw": result})


@router.get("/codex/accounts/login/{login_id}")
async def codex_login_wait(login_id: str, timeout: float = Query(default=120.0, ge=1, le=300), log=Depends(get_log)) -> dict:
    controller = _codex_controller()
    result = await controller.wait_login(login_id, timeout=timeout)
    log.write("audit", "codex_login_result", home_mode=None, success=bool(result.get("success")))
    return to_jsonable(result)


@router.post("/codex/accounts/logout")
async def codex_logout(home_mode: str = Query(default="shared"), log=Depends(get_log)) -> dict:
    controller = _codex_controller()
    result = await controller.logout(home_mode)
    log.write("audit", "codex_logout", level="warn", home_mode=home_mode)
    return to_jsonable(result)