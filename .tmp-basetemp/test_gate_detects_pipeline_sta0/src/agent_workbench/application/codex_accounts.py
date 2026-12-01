"""ChatGPT account operations for the Codex native route.

The GUI needs three things the runtime does not: read the account behind a
CODEX_HOME, start/observe a ChatGPT login, and sign out. All of it is plain
app-server JSON-RPC; this module owns a private event loop so the Qt thread
never blocks and no credential ever passes through Python.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import threading
from typing import Any

from agent_workbench.adapters.codex_app_server import (
    CodexAppServerError,
    CodexAppServerProcess,
    CodexLaunchConfig,
    CodexProcessPool,
    codex_home_for,
    load_codex_settings,
    resolve_codex_command,
)


def normalize_account(result: dict[str, Any]) -> dict[str, Any]:
    account = result.get("account") or {}
    return {
        "type": account.get("type") or None,
        "email": account.get("email"),
        "plan": account.get("planType"),
        "workspace": account.get("workspaceName"),
        "requires_openai_auth": bool(result.get("requiresOpenaiAuth")),
        "user_id": result.get("userId"),
    }


class CodexAccountController:
    def __init__(self, pool: CodexProcessPool | None = None):
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._loop.run_forever, name="codex-account", daemon=True)
        self._thread.start()
        # A dedicated pool: this loop must never share asyncio primitives with
        # the runtime loop that serves turns.
        self.pool = pool or CodexProcessPool()
        self._login_waiters: dict[str, asyncio.Future] = {}
        self._listener_installed: dict[str, bool] = {}

    # ---- thread plumbing -------------------------------------------------
    def submit(self, coro) -> concurrent.futures.Future:
        return asyncio.run_coroutine_threadsafe(coro, self._loop)

    def close(self) -> None:
        try:
            future = asyncio.run_coroutine_threadsafe(self.pool.close_all(), self._loop)
            future.result(timeout=8)
        except Exception:
            pass
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._thread.join(timeout=3)

    async def _process(self, home_mode: str) -> CodexAppServerProcess:
        launch = CodexLaunchConfig.build(home_mode=home_mode)
        process = await self.pool.get(launch)
        await process.initialize()
        if not self._listener_installed.get(launch.key):
            process.add_listener(self._on_notification)
            self._listener_installed[launch.key] = True
        return process

    def _on_notification(self, method: str, params: dict[str, Any]) -> None:
        if method == "account/login/completed":
            login_id = str(params.get("loginId") or "")
            future = self._login_waiters.pop(login_id, None)
            if future is not None and not future.done():
                future.set_result(params)
        elif method == "account/updated":
            for future in list(self._login_waiters.values()):
                if not future.done():
                    future.set_result({"success": True, "event": "account/updated"})

    # ---- operations ------------------------------------------------------
    def describe(self, home_mode: str | None = None) -> dict[str, Any]:
        settings = load_codex_settings()
        mode = home_mode or str(settings.get("home_mode") or "shared")
        home = codex_home_for(mode)
        info: dict[str, Any] = {
            "home_mode": mode,
            "codex_home": str(home),
            "auth_file": str(home / "auth.json"),
            "auth_file_exists": (home / "auth.json").exists(),
        }
        try:
            info["command"] = resolve_codex_command()
        except CodexAppServerError as exc:
            info["command"] = None
            info["error"] = str(exc)
        return info

    async def status(self, home_mode: str) -> dict[str, Any]:
        info = self.describe(home_mode)
        if not info.get("command"):
            info["ok"] = False
            return info
        try:
            process = await self._process(home_mode)
            result = await process.request("account/read", {"refreshToken": False}, timeout=45)
            info.update({"ok": True, "account": normalize_account(result)})
        except Exception as exc:  # noqa: BLE001
            info.update({"ok": False, "error": f"{type(exc).__name__}: {exc}"})
        return info

    async def start_login(self, home_mode: str, *, device_code: bool = False) -> dict[str, Any]:
        process = await self._process(home_mode)
        payload = {"type": "chatgptDeviceCode"} if device_code else {"type": "chatgpt"}
        result = await process.request("account/login/start", payload, timeout=45)
        login_id = str(result.get("loginId") or "")
        if login_id:
            self._login_waiters[login_id] = asyncio.get_running_loop().create_future()
        return result

    async def wait_login(self, login_id: str, timeout: float = 300.0) -> dict[str, Any]:
        future = self._login_waiters.get(login_id)
        if future is None:
            return {"success": False, "error": "登录会话不存在"}
        try:
            return await asyncio.wait_for(future, timeout=timeout)
        except asyncio.TimeoutError:
            return {"success": False, "error": "登录超时"}
        finally:
            self._login_waiters.pop(login_id, None)

    async def cancel_login(self, home_mode: str, login_id: str) -> dict[str, Any]:
        process = await self._process(home_mode)
        try:
            return await process.request("account/login/cancel", {"loginId": login_id}, timeout=20)
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": str(exc)}

    async def logout(self, home_mode: str) -> dict[str, Any]:
        process = await self._process(home_mode)
        try:
            await process.request("account/logout", {}, timeout=30)
            return {"ok": True}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
