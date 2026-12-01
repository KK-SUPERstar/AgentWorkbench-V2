"""Tool execution middleware, built on pydantic-ai's official Hooks capability.

Why this file exists: the official ``FileSystem`` capability owns ``read_file``
(name, schema, return text and permission semantics). Rewriting that tool would
change the tool contract, so instead we observe execution through the sanctioned
``before_tool_execute`` / ``after_tool_execute`` hooks and record what the Agent
read. Nothing here changes arguments, results, or ordering.

Only the read-ledger middleware is implemented in this phase. The
``ToolMiddleware`` shape (before / after / on_error) is the extension point
reserved for a later Hook System; no generic plugin discovery is built yet.
"""

from __future__ import annotations

import inspect
import re
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from pydantic_ai.capabilities import Hooks

from agent_workbench.tools.context import SessionDeps
from agent_workbench.tools.file_index import index_for

READ_TOOL = "read_file"

# The official read_file result starts with:
#   [src/app.py | 120 lines | hash:9a1fd5560147]
_HEADER = re.compile(
    r"^\[(?P<path>.+?) \| (?P<total>\d+) lines \| hash:(?P<hash>[0-9a-fA-F]+)\]\s*$",
    re.MULTILINE,
)
_NUMBERED_LINE = re.compile(r"^\s*(?P<line>\d+)\t", re.MULTILINE)


def parse_read_result(result: Any) -> dict[str, Any] | None:
    """Extract path, version token and the line window from a read result.

    Returns ``None`` for anything that is not a regular text read (binary
    payloads, error strings), so the ledger only records real reads.
    """
    if not isinstance(result, str):
        return None
    header = _HEADER.search(result)
    if header is None:
        return None
    numbers = [int(match.group("line")) for match in _NUMBERED_LINE.finditer(result)]
    first_line = min(numbers) if numbers else 0
    last_line = max(numbers) if numbers else 0
    return {
        "path": header.group("path").replace("\\", "/"),
        "total_lines": int(header.group("total")),
        "version": header.group("hash").lower(),
        "first_line": first_line,
        "last_line": last_line,
    }


@dataclass(frozen=True)
class ToolMiddleware:
    """One observation-only middleware attached to named tools.

    ``before`` / ``on_error`` are declared now so a later phase can add
    behaviour without changing call sites, but this phase only registers
    ``after``. Implementations must never raise: a broken observer must not
    break a tool call.
    """

    name: str
    tools: tuple[str, ...]
    after: Callable[..., Awaitable[Any]] | None = None


def _as_async(func: Callable[..., Any]) -> Callable[..., Awaitable[Any]]:
    if inspect.iscoroutinefunction(func):
        return func

    async def wrapper(*args: Any, **kwargs: Any) -> Any:
        return func(*args, **kwargs)

    return wrapper


def install(hooks: Hooks[Any], middlewares: list[ToolMiddleware]) -> Hooks[Any]:
    """Attach middlewares to an official Hooks capability."""
    for middleware in middlewares:
        if middleware.after is not None:
            callback = _as_async(middleware.after)

            @hooks.on.after_tool_execute(tools=list(middleware.tools))
            async def _after(ctx, *, call, tool_def, args, result, _cb=callback):
                try:
                    return await _cb(ctx, call=call, tool_def=tool_def, args=args, result=result)
                except Exception:  # noqa: BLE001
                    return result
    return hooks


def _read_ledger_middleware(deps: SessionDeps) -> ToolMiddleware:
    async def after(ctx, *, call, tool_def, args, result):
        parsed = parse_read_result(result)
        if parsed is None:
            return result
        root = deps.workspace_root
        if root is None:
            return result
        index = index_for(root)
        full_sha = index.file_sha256(parsed["path"]) or ""
        mtime_ns = index.file_mtime_ns(parsed["path"]) or 0
        advice = index.record_read(
            session_id=deps.session_id,
            path=parsed["path"],
            version=parsed["version"],
            first_line=parsed["first_line"],
            last_line=parsed["last_line"],
            agent_id=deps.agent_id or "",
            turn_id=deps.turn_id or "",
            full_sha256=full_sha,
            mtime_ns=mtime_ns,
        )
        advice["total_lines"] = parsed["total_lines"]
        advice["tool"] = call.tool_name
        if deps.read_advice is not None:
            deps.read_advice(advice)
        return result

    return ToolMiddleware(name="read-ledger", tools=(READ_TOOL,), after=after)


def build_tool_hooks(deps: SessionDeps) -> Hooks[Any] | None:
    """Return the hooks capability for one run, or None when nothing to do."""
    if deps.workspace_root is None:
        return None
    if not deps.permissions.get("read", True):
        return None
    hooks: Hooks[Any] = Hooks()
    install(hooks, [_read_ledger_middleware(deps)])
    return hooks
