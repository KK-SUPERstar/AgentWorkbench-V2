"""上游事实 → AW 规范节点/边（规格 §5.3/§6.2）。

只做确定性映射与裁剪；不合成不存在的事实（G0 B2：上游只有 Repository 级）。
node_id = sha256(workspace_id|kind|relative_path|qualified_name) 的前 16 位，
跨代稳定；来源与证据随引用保留。
"""
from __future__ import annotations

import hashlib
from typing import Any


def node_id(workspace_id: str, *, kind: str, relative_path: str = "",
            qualified_name: str = "") -> str:
    payload = "|".join((workspace_id, kind, relative_path, qualified_name))
    return "n_" + hashlib.sha256(payload.encode()).hexdigest()[:16]


def normalize(workspace_id: str, generation_id: str | None,
              rows: list[dict[str, Any]], *, limit: int = 100) -> dict[str, Any]:
    """把上游 Repository 行映射成 AW GraphNode 列表。"""
    nodes: list[dict[str, Any]] = []
    for row in rows[: max(1, int(limit))]:
        name = str(row.get("name") or row.get("path") or "root")
        path = str(row.get("path") or "")
        nodes.append({
            "id": node_id(workspace_id, kind="project", qualified_name=name),
            "kind": "project",
            "label": name,
            "origin": "cgc_static",
            "qualified_name": name,
            "summary": "CGC Repository 级事实（G0 B2：无 File/Class/Function 事实）",
            "source_refs": [{
                "generation_id": generation_id,
                "relative_path": path or "",
                "start_line": None,
                "end_line": None,
                "file_hash": "",
            }] if path else [],
        })
    return {
        "generation_id": generation_id,
        "nodes": nodes,
        "edges": [],
        "truncated": len(rows) > len(nodes),
        "next_cursor": None,
        "warnings": ["CGC 0.6.13 上游仅 Repository 级事实（G0 B2）"],
    }
