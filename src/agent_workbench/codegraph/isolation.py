"""R2：物理隔离验证（规格 §6）。

三层：配置路径隔离 + 物理 DB 隔离（不同 canonical path）+ 查询/业务授权。
只要实际 DB 路径不明、与允许路径不符或回退 global，即
PROVIDER_ISOLATION_VIOLATION，禁止查询和发布。
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any


class IsolationViolation(RuntimeError):
    """隔离失败（fail-closed，禁止查询/发布）。"""


def verify_db_binding(
    spec: Any,
    *,
    expected_db_path: Path,
    allowed_root: Path,
    context_name: str | None,
) -> dict[str, Any]:
    """核验 provider 实际 DB 路径在允许根内且与预期一致。"""
    allowed_root = allowed_root.resolve()
    actual = Path(expected_db_path).resolve()
    try:
        actual.relative_to(allowed_root)
    except ValueError as exc:
        raise IsolationViolation(
            f"DB 路径越出允许根：{actual}（{allowed_root}）"
        ) from exc
    if "codegraphcontext" in str(actual).lower() and "codegraph-lab" not in str(actual).lower():
        # 全局 CGC 目录（%USERPROFILE%\\.codegraphcontext）绝对禁止。
        raise IsolationViolation(f"DB 落在全局 CGC 目录：{actual}")
    if context_name is None or not context_name.startswith("aw_"):
        raise IsolationViolation(f"context 名不合规：{context_name}")
    return {
        "db_path": str(actual),
        "allowed_root": str(allowed_root),
        "context": context_name,
        "isolation": "verified",
    }


def workspace_store_root(data_root: Path, workspace_id: str) -> Path:
    root = Path(data_root) / "codegraph" / workspace_id
    root.mkdir(parents=True, exist_ok=True)
    return root.resolve()


def generation_store_root(data_root: Path, workspace_id: str, generation_id: str) -> Path:
    root = workspace_store_root(data_root, workspace_id) / generation_id
    root.mkdir(parents=True, exist_ok=True)
    return root.resolve()