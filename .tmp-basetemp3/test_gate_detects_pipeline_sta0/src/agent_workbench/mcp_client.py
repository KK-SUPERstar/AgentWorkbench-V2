"""本地 MCP Client：以 stdio 方式拉起 `agent_workbench.mcp_server` 并调用工具。

只做三件事：连、列工具、调工具。权限与路径约束由 Server 端执行，Client 不旁路。
"""

from __future__ import annotations

import json
import os
import sys
from contextlib import AsyncExitStack
from pathlib import Path
from typing import Any

from mcp import ClientSession, StdioServerParameters, stdio_client

_ENV_KEYS = ("SYSTEMROOT", "PATH", "TEMP", "TMP", "USERPROFILE", "COMSPEC", "WINDIR", "PATHEXT")


class LocalMCPClient:
    def __init__(
        self,
        root: str | Path,
        *,
        python: str | None = None,
        timeout_s: float = 120.0,
        permissions: dict[str, bool] | None = None,
    ):
        self.root = str(Path(root).resolve())
        self.python = python or sys.executable
        self.timeout_s = timeout_s
        self.permissions = permissions
        self._stack: AsyncExitStack | None = None
        self.session: ClientSession | None = None
        self.tools: list[dict[str, Any]] = []

    def _allowed_tools(self) -> set[str] | None:
        """None = 不启用过滤（旧脚本/命令行直连）。"""
        if self.permissions is None:
            return None
        perms = {key for key, value in self.permissions.items() if value}
        if "dangerous" in perms:
            perms.update({"read", "write", "terminal"})
        allowed = set()
        if "read" in perms:
            allowed.update({"read_file", "list_dir"})
        if "write" in perms:
            allowed.add("write_file")
        if "terminal" in perms:
            allowed.add("run_command")
        return allowed

    async def __aenter__(self) -> "LocalMCPClient":
        env = {k: v for k, v in os.environ.items() if k in _ENV_KEYS}
        env["AW_MCP_ROOT"] = self.root
        env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1])
        env["PYTHONIOENCODING"] = "utf-8"
        if self.permissions is not None:
            env["AW_MCP_PERMS"] = ",".join(
                sorted(key for key, value in self.permissions.items() if value)
            )
        params = StdioServerParameters(
            command=self.python,
            args=["-m", "agent_workbench.mcp_server"],
            env=env,
        )
        self._stack = AsyncExitStack()
        # stderr 必须有人读：子进程日志写满管道会连握手一起卡死
        read, write = await self._stack.enter_async_context(stdio_client(params, errlog=sys.stderr))
        self.session = await self._stack.enter_async_context(ClientSession(read, write))
        await self.session.initialize()
        listed = await self.session.list_tools()
        allowed = self._allowed_tools()
        self.tools = []
        for tool in listed.tools:
            data = tool.model_dump(by_alias=True)
            name = data.get("name", "")
            if allowed is not None and name not in allowed:
                continue
            self.tools.append(
                {
                    "name": name,
                    "description": data.get("description") or "",
                    "schema": data.get("inputSchema") or {},
                }
            )
        return self

    async def __aexit__(self, *exc: object) -> None:
        if self._stack is not None:
            await self._stack.aclose()
        self._stack = None
        self.session = None

    async def call(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if self.session is None:
            raise RuntimeError("MCP client 未连接")
        if name not in {t["name"] for t in self.tools}:
            return {"ok": False, "error": f"工具未注册：{name}"}
        result = await self.session.call_tool(name, arguments or {})
        text = result.content[0].text if result.content else "{}"
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return {"ok": True, "text": text}

    def describe_tools(self) -> str:
        lines = []
        for tool in self.tools:
            props = (tool["schema"] or {}).get("properties", {})
            args = ", ".join(f"{k}:{v.get('type', 'any')}" for k, v in props.items())
            lines.append(f"- {tool['name']}({args})：{tool['description']}")
        return "\n".join(lines)
