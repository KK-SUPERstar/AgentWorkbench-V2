"""Read-only git inspection tools."""

from __future__ import annotations

import re
import time

from pydantic_ai import RunContext

from agent_workbench.tools.context import SessionDeps
from agent_workbench.tools.workspace_tools import (
    _denied,
    _error,
    _json,
    _no_workspace,
    _resolve_inside,
    _save_attachment,
    _truncate,
)

# A ref is passed to git as a single argv element (never a shell string), but we
# still refuse option-shaped values so `git diff --output=...` cannot be smuggled in.
_SAFE_REF = re.compile(r"^[A-Za-z0-9_./~^:@{}\-]+$")


async def git_diff(
    ctx: RunContext[SessionDeps],
    ref: str | None = None,
    staged: bool = False,
    path: str | None = None,
    stat_only: bool = False,
) -> str:
    """Show a unified diff for the session workspace.

    Read-only. ``ref`` may be a commit, branch or range (``HEAD~1``, ``main``,
    ``A..B``); ``staged`` compares the index instead of the working tree;
    ``path`` narrows the diff to one file inside the workspace. Output is
    truncated for the model and the full text is saved as an attachment.
    """
    deps = ctx.deps
    if deps.workspace_root is None:
        return _no_workspace("git_diff")
    if not deps.permissions.get("read", True):
        return _denied("git_diff", "当前会话未开启读取权限")
    if ref and (not _SAFE_REF.match(ref) or ref.startswith("-")):
        return _error("git_diff", f"ref 不合法：{ref}")

    args = ["git", "--no-pager", "diff", "--no-color"]
    if staged:
        args.append("--cached")
    if stat_only:
        args.append("--stat")
    if ref:
        args.append(ref)
    if path:
        try:
            target = _resolve_inside(deps.workspace_root, path)
        except ValueError as exc:
            return _denied("git_diff", str(exc))
        try:
            relative = target.relative_to(deps.workspace_root.resolve()).as_posix()
        except ValueError:
            return _denied("git_diff", "路径不在授权工作区内")
        args.extend(["--", relative])

    started = time.perf_counter()
    try:
        result = await ctx.workspace.run(args, shell=False, cwd=str(deps.workspace_root), timeout=30.0)
    except Exception as exc:  # noqa: BLE001
        elapsed = int((time.perf_counter() - started) * 1000)
        return _error("git_diff", f"{type(exc).__name__}: {exc}", elapsed)
    elapsed = int((time.perf_counter() - started) * 1000)

    diff_text = result.stdout or ""
    attachment = _save_attachment(deps, "git_diff", diff_text) if diff_text else None
    shown, truncated = _truncate(diff_text, deps.max_output_chars)
    return _json({
        "status": "success" if result.exit_code == 0 else "error",
        "tool": "git_diff",
        "exit_code": result.exit_code,
        "diff": shown,
        "stderr": (result.stderr or "")[:2000],
        "truncated": truncated,
        "attachment_path": attachment,
        "duration_ms": elapsed,
        "empty": not diff_text.strip(),
    })
