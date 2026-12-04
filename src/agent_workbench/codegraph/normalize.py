"""上游事实 → AW 规范节点/边（规格 §5.3/§6.2）。

只做确定性映射与裁剪；不合成不存在的事实（G0 B2：上游只有 Repository 级）。
node_id = sha256(workspace_id|kind|relative_path|qualified_name) 的前 16 位，
跨代稳定；来源与证据随引用保留。

cgc_worker.project() 已按真实 schema 产出带 kind 的节点（file/function/class）；
本模块按 kind 透传映射，不再把所有行压成 project。
"""
from __future__ import annotations

import hashlib
from typing import Any

_KIND_MAP = {
    "file": "file",
    "function": "function",
    "class": "class",
    "directory": "directory",
    "project": "project",
}


def node_id(workspace_id: str, *, kind: str, relative_path: str = "",
            qualified_name: str = "") -> str:
    payload = "|".join((workspace_id, kind, relative_path, qualified_name))
    return "n_" + hashlib.sha256(payload.encode()).hexdigest()[:16]


def normalize(workspace_id: str, generation_id: str | None,
              rows: list[dict[str, Any]], *, limit: int = 100) -> dict[str, Any]:
    """把上游事实行映射成 AW GraphNode 列表（kind 透传）。"""
    nodes: list[dict[str, Any]] = []
    for row in rows[: max(1, int(limit))]:
        kind = str(row.get("kind") or "project")
        aw_kind = _KIND_MAP.get(kind, "project")
        name = str(row.get("name") or row.get("label") or "root")
        # relative_path 优先（已相对化）；path 兜底（上游 File 节点字段）
        path = str(row.get("relative_path") or row.get("path") or "")
        nodes.append({
            "id": node_id(workspace_id, kind=aw_kind,
                          relative_path=path, qualified_name=name),
            "kind": aw_kind,
            "label": name,
            "origin": "cgc_static",
            "qualified_name": name,
            "summary": row.get("summary") or "",
            "source_refs": [{
                "generation_id": generation_id,
                "relative_path": path or "",
                "start_line": row.get("start_line"),
                "end_line": row.get("end_line"),
                "file_hash": row.get("file_hash") or "",
            }] if path else [],
        })
    return {
        "generation_id": generation_id,
        "nodes": nodes,
        "edges": [],
        "truncated": len(rows) > len(nodes),
        "next_cursor": None,
        "warnings": ["CGC 事实为静态分析结果（origin=cgc_static）"],
    }