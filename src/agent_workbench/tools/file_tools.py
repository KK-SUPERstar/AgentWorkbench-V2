"""Agent-facing tools backed by the code index.

Three tools, all read-only and all gated by the session's ``read`` permission:

* ``search_code``  – full-text search, returns path / score / snippet;
* ``read_symbol``  – read one function or class body, with a repeat-read hint;
* ``index_status`` – coverage, freshness and the parser capability (``regex``).

The index is refreshed lazily (throttled) before every query, so a stale index
degrades to "slightly old", never to "silently wrong".
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from pydantic_ai import RunContext

from agent_workbench.tools.context import SessionDeps
from agent_workbench.tools.file_index import index_for
from agent_workbench.tools.workspace_tools import (
    _denied,
    _error,
    _json,
    _no_workspace,
    _resolve_inside,
    _truncate,
)


def _read_guard(ctx: RunContext[SessionDeps], tool: str) -> Path | None:
    deps = ctx.deps
    if deps.workspace_root is None:
        return None
    if not deps.permissions.get("read", True):
        return None
    return deps.workspace_root


def _relative(root: Path, target: Path) -> str | None:
    try:
        return target.resolve().relative_to(root.resolve()).as_posix()
    except (ValueError, OSError):
        return None


def _index_brief(status: dict[str, Any]) -> dict[str, Any]:
    return {
        "files": status["files"],
        "symbols": status["symbols"],
        "fts5": status["fts5"],
        "parser": status["parser"],
        "last_update_at": status["last_update_at"],
    }


async def search_code(
    ctx: RunContext[SessionDeps],
    query: str,
    limit: int = 20,
    ext: str | None = None,
) -> str:
    """Search the workspace code index for a word, symbol or phrase.

    Returns matching relative paths with a short snippet. The index covers
    text files only, skips dependency and build directories, and is refreshed
    on demand; ``index_status`` reports coverage and freshness. Use this
    before reading files one by one: it is the cheapest way to locate code.
    """
    deps = ctx.deps
    root = _read_guard(ctx, "search_code")
    if root is None:
        return _no_workspace("search_code") if deps.workspace_root is None else _denied(
            "search_code", "当前会话未开启读取权限"
        )
    if not (query or "").strip():
        return _error("search_code", "query 不能为空")

    index = index_for(root)
    try:
        await asyncio.to_thread(index.update)
        results = await asyncio.to_thread(index.search, query, limit=limit, ext=ext)
        status = await asyncio.to_thread(index.status)
    except Exception as exc:  # noqa: BLE001
        return _error("search_code", f"索引查询失败：{type(exc).__name__}: {exc}")

    return _json({
        "status": "success",
        "tool": "search_code",
        "query": query,
        "count": len(results),
        "results": results,
        "index": _index_brief(status),
    })


async def read_symbol(
    ctx: RunContext[SessionDeps],
    name: str,
    path: str | None = None,
) -> str:
    """Read a function or class body by symbol name.

    Cheaper and more precise than reading a whole file: pass ``path`` when the
    same name exists in several files. The result includes the exact line
    range and whether this session already read the same range at the same
    file version, so repeated reads can be avoided.
    """
    deps = ctx.deps
    root = _read_guard(ctx, "read_symbol")
    if root is None:
        return _no_workspace("read_symbol") if deps.workspace_root is None else _denied(
            "read_symbol", "当前会话未开启读取权限"
        )
    if not (name or "").strip():
        return _error("read_symbol", "name 不能为空")

    relative: str | None = None
    if path:
        try:
            target = _resolve_inside(root, path)
        except ValueError as exc:
            return _denied("read_symbol", str(exc))
        relative = _relative(root, target)
        if relative is None:
            return _denied("read_symbol", "路径不在授权工作区内")

    index = index_for(root)
    try:
        await asyncio.to_thread(index.update)
        found = await asyncio.to_thread(index.read_symbol, name, path=relative)
    except Exception as exc:  # noqa: BLE001
        return _error("read_symbol", f"符号读取失败：{type(exc).__name__}: {exc}")

    if found is None:
        return _json({
            "status": "not_found",
            "tool": "read_symbol",
            "name": name,
            "path": relative,
            "error": "索引中没有该符号；可能是尚未索引的文件、非代码文件，或该语言没有符号解析器",
            "hint": "先用 search_code 确认位置，再按路径读取文件",
        })

    text, truncated = _truncate(found["text"], max(2_000, deps.max_output_chars // 2))
    sha = await asyncio.to_thread(index.file_sha256, found["path"])
    history = {"repeat": False, "previous_reads": 0}
    if sha:
        try:
            history = await asyncio.to_thread(
                index.note_read, deps.session_id, found["path"], sha,
                int(found["line"]), int(found["end_line"]),
                agent_id=deps.agent_id or "", turn_id=deps.turn_id or "",
            )
        except Exception:  # noqa: BLE001
            pass

    return _json({
        "status": "success",
        "tool": "read_symbol",
        "name": found["name"],
        "kind": found["kind"],
        "path": found["path"],
        "line": found["line"],
        "end_line": found["end_line"],
        "total_lines": found["total_lines"],
        "text": text,
        "truncated": truncated,
        "signature": found["signature"],
        "read_history": history,
        "alternatives": [
            {"path": item["path"], "line": item["line"], "kind": item["kind"]}
            for item in found.get("alternatives") or []
        ],
        "parser": "regex",
    })


async def index_status(ctx: RunContext[SessionDeps]) -> str:
    """Report code index coverage: files, symbols, languages, freshness.

    ``parser`` is reported honestly: the current build uses regex-based
    symbol extraction, not an AST or LSP, so nested or generated symbols may
    be missing. ``fts5=false`` means search fell back to substring matching.
    """
    deps = ctx.deps
    root = _read_guard(ctx, "index_status")
    if root is None:
        return _no_workspace("index_status") if deps.workspace_root is None else _denied(
            "index_status", "当前会话未开启读取权限"
        )
    index = index_for(root)
    try:
        update = await asyncio.to_thread(index.update)
        status = await asyncio.to_thread(index.status)
    except Exception as exc:  # noqa: BLE001
        return _error("index_status", f"索引状态读取失败：{type(exc).__name__}: {exc}")
    return _json({
        "status": "success",
        "tool": "index_status",
        "update": update.to_dict(),
        "index": status,
    })
