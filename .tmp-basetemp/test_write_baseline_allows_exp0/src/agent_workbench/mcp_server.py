"""本地 MCP Server：把工作区工具以标准 MCP 协议暴露给任意 MCP Client（stdio）。

设计原则（对应"最小代码量、最少依赖、实际可用"）：
- 不新造协议，直接用官方 `mcp` SDK 的 stdio transport。
- 不新造安全层，路径约束与危险命令判定复用 Runtime 现有实现。
- 不暴露任意代码执行：只有 read_file / write_file / list_dir / run_command 四个白名单工具，
  参数逐个校验，命令走黑名单 + 固定工作目录 + 超时。

启动：
    python -m agent_workbench.mcp_server
环境变量：
    AW_MCP_ROOT  允许访问的工作区根目录，默认当前目录。
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer

from agent_workbench.tools.workspace_tools import _DANGEROUS, _resolve_inside, _truncate

MAX_OUTPUT = 20000
MAX_TIMEOUT = 300
_PS_PREAMBLE = (
    "chcp 65001 > $null; "
    "$OutputEncoding=[Text.Encoding]::UTF8; "
    "[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
    "$PSDefaultParameterValues['Get-Content:Encoding']='utf8'; "
    "$PSDefaultParameterValues['Set-Content:Encoding']='utf8'; "
    "$PSDefaultParameterValues['Out-File:Encoding']='utf8'; "
)


def _root() -> Path:
    return Path(os.environ.get("AW_MCP_ROOT") or os.getcwd()).resolve()


_PERM_ENV = "AW_MCP_PERMS"
_TOOL_PERMISSION = {
    "read_file": "read",
    "list_dir": "read",
    "write_file": "write",
    "run_command": "terminal",
}


def _permissions() -> set[str]:
    raw = os.environ.get(_PERM_ENV)
    if raw is None:
        # 命令行/旧脚本直接跑 Server 时保持原有行为；Web Agent 会显式传入。
        return {"read", "write", "terminal", "dangerous"}
    return {item.strip() for item in raw.split(",") if item.strip()}


def _allowed(tool: str) -> bool:
    perms = _permissions()
    need = _TOOL_PERMISSION.get(tool, "read")
    if need in perms:
        return True
    return "dangerous" in perms and need in ("write", "terminal")


def _ok(**payload: Any) -> str:
    return json.dumps({"ok": True, **payload}, ensure_ascii=False)


def _fail(tool: str, reason: str) -> str:
    return json.dumps({"ok": False, "tool": tool, "error": reason}, ensure_ascii=False)


def _decode(raw: bytes | None) -> str:
    data = raw or b""
    for encoding in ("utf-8", "gbk"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _guard(path: str) -> tuple[Path | None, str | None]:
    try:
        return _resolve_inside(_root(), path or "."), None
    except Exception as exc:  # noqa: BLE001 - 统一转成结构化错误
        return None, str(exc)


server = MCPServer(
    name="agent-workbench",
    title="AgentWorkbench 本地工作区",
    instructions="受限的本地文件与命令工具，所有路径都被限制在配置的工作区根目录内。",
)


@server.tool()
def read_file(path: str, max_bytes: int = 12000) -> str:
    """读取工作区内某个文本文件的内容。"""
    if not _allowed("read_file"):
        return _fail("read_file", "当前会话未授权读取")
    target, err = _guard(path)
    if target is None:
        return _fail("read_file", err or "路径非法")
    if not target.is_file():
        return _fail("read_file", f"文件不存在: {target}")
    limit = max(1, min(int(max_bytes or 12000), MAX_OUTPUT))
    text = target.read_text(encoding="utf-8", errors="replace")
    body, truncated = _truncate(text, limit)
    return _ok(path=str(target), content=body, truncated=truncated, size=target.stat().st_size)


@server.tool()
def write_file(path: str, content: str) -> str:
    """覆盖写入工作区内的文本文件，返回写入后的字节数。"""
    if not _allowed("write_file"):
        return _fail("write_file", "当前会话未授权写入；请在会话权限里开启“写入”")
    target, err = _guard(path)
    if target is None:
        return _fail("write_file", err or "路径非法")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content if content is not None else "", encoding="utf-8")
    return _ok(path=str(target), bytes=target.stat().st_size)


@server.tool()
def list_dir(path: str = ".") -> str:
    """列出工作区内某个目录的直接子项。"""
    if not _allowed("list_dir"):
        return _fail("list_dir", "当前会话未授权读取")
    target, err = _guard(path)
    if target is None:
        return _fail("list_dir", err or "路径非法")
    if not target.is_dir():
        return _fail("list_dir", f"目录不存在: {target}")
    items = [
        {"name": p.name, "dir": p.is_dir(), "bytes": p.stat().st_size if p.is_file() else None}
        for p in sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
    ][:200]
    return _ok(path=str(target), items=items)


@server.tool()
def run_command(command: str, timeout: int = 120) -> str:
    """在工作区根目录执行一条 PowerShell 命令并返回输出。"""
    if not _allowed("run_command"):
        return _fail("run_command", "当前会话未授权执行命令；请在会话权限里开启“终端”")
    if not command or not command.strip():
        return _fail("run_command", "命令为空")
    for pattern in _DANGEROUS:
        if pattern.search(command):
            return _fail("run_command", "命令命中危险操作模式，MCP Server 默认不授权")
    limit = max(1, min(int(timeout or 120), MAX_TIMEOUT))
    # Agent 通过本工具执行命令时，输入输出默认按 UTF-8 处理，避免中文被按 ANSI 解码
    wrapped = _PS_PREAMBLE + command
    try:
        completed = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", wrapped],
            cwd=str(_root()),
            capture_output=True,
            timeout=limit,
        )
    except subprocess.TimeoutExpired:
        return _fail("run_command", f"命令超时（>{limit}s）")
    out, truncated = _truncate(_decode(completed.stdout), MAX_OUTPUT)
    err, err_truncated = _truncate(_decode(completed.stderr), 4000)
    return _ok(
        exit_code=completed.returncode,
        stdout=out,
        stderr=err,
        truncated=truncated or err_truncated,
    )


def main() -> None:
    asyncio.run(server.run_stdio_async())


if __name__ == "__main__":
    main()
