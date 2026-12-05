"""画布 Agent 工具（规格 §9）：经 ToolRegistry 注册，服务端重新核验。

所有工具从 RunContext[SessionDeps] 取得可信 session_id/workspace/permissions；
不信模型参数。canvas_edit 是独立能力开关（默认关闭），与源码 write 不互为等价。
"""
from __future__ import annotations

import json
from typing import Any

from pydantic_ai import RunContext

from agent_workbench.tools.context import SessionDeps


def _service(deps: SessionDeps) -> Any:
    service = getattr(deps, "canvas_service", None)
    if service is None:
        raise RuntimeError("画布服务未装配")
    return service


def _json(data: dict[str, Any]) -> str:
    return json.dumps(data, ensure_ascii=False)


def codegraph_status(ctx: RunContext[SessionDeps]) -> str:
    """读当前索引状态（read）。"""
    return _json(_service(ctx.deps).index_status(ctx.deps.session_id))


async def canvas_open(
    ctx: RunContext[SessionDeps], kind: str, title: str = "画布",
    query: dict[str, Any] | None = None, job_id: str | None = None,
) -> str:
    """生成文档并发 open 事件（P0-03：queued 时秒级返回 loading）。

    Args:
        kind: structure（目录/文件/类/函数层级）| dependency（调用/导入/继承）| mindmap（业务思维导图）。
        title: 画布标题。
        job_id: codegraph_index 受理的 job_id（绑定 queued 作业，秒级返回 loading）。
    """
    service = _service(ctx.deps)
    deps = ctx.deps
    doc = await service.open_document(
        deps.session_id, kind=kind, title=title, query=query, job_id=job_id,
    )
    service.event_bus.emit(
        "canvas.opened", deps.session_id,
        conversation_id=doc["conversation_id"], workspace_id=doc["workspace_id"],
        canvas_id=doc["id"], revision=doc["revision"], status=doc["status"],
        open_intent=True,
    )
    graph = doc.get("graph") or {}
    return _json({
        "ok": True, "canvas_id": doc["id"], "revision": doc["revision"],
        "status": doc["status"], "summary": doc["title"],
        "node_count": len(graph.get("nodes") or []),
        "edge_count": len(graph.get("edges") or []),
        "truncated": bool(graph.get("truncated")),
    })


def canvas_get(ctx: RunContext[SessionDeps], canvas_id: str) -> str:
    """当前文档摘要、revision（read）。"""
    doc = _service(ctx.deps).get_document(ctx.deps.session_id, canvas_id)
    graph = doc.get("graph") or {}
    return _json({
        "ok": True, "canvas_id": doc["id"], "revision": doc["revision"],
        "status": doc["status"], "summary": doc["title"],
        "node_count": len(graph.get("nodes") or []),
        "edge_count": len(graph.get("edges") or []),
    })


def canvas_highlight(
    ctx: RunContext[SessionDeps], canvas_id: str, node_ids: list[str],
) -> str:
    """UI 视图改动（read + UI 副作用）。"""
    service = _service(ctx.deps)
    doc = service.get_document(ctx.deps.session_id, canvas_id)
    view = doc.get("view") or {}
    ok = service.repo.cas_view(
        canvas_id, int(view.get("view_revision") or 1),
        {"highlighted_ids": list(node_ids)},
    )
    return _json({
        "ok": ok, "canvas_id": canvas_id,
        "view_revision": int(view.get("view_revision") or 1) + (1 if ok else 0),
    })


def canvas_patch(
    ctx: RunContext[SessionDeps], canvas_id: str, expected_revision: int,
    ops: list[dict[str, Any]],
) -> str:
    """业务文档改动（独立 canvas_edit 授权）。"""
    result = _service(ctx.deps).patch_document(
        ctx.deps.session_id, canvas_id, request_id=f"tool-{ctx.deps.turn_id}",
        expected_revision=expected_revision, ops=ops,
    )
    return _json(result)


async def canvas_expand(
    ctx: RunContext[SessionDeps], canvas_id: str, node_id: str,
    expected_revision: int, depth: int = 1, limit: int = 60,
) -> str:
    """增量展开（P0-02）：真实 provider 邻域子图查询并并入画布。"""
    result = await _service(ctx.deps).expand_node(
        ctx.deps.session_id, canvas_id, node_id, depth=depth, limit=limit,
    )
    return _json(result)


async def codegraph_search(
    ctx: RunContext[SessionDeps], query: str, limit: int = 20,
) -> str:
    """只读搜索（P0-02）：真实符号/文件子串匹配。"""
    return _json(await _service(ctx.deps).search_symbols(
        ctx.deps.session_id, query, limit=limit,
    ))


async def codegraph_relations(
    ctx: RunContext[SessionDeps], canvas_id: str, node_id: str,
    mode: str = "callers", depth: int = 1, limit: int = 50,
) -> str:
    """只读有界查询（P0-02）：真实 CALLS 邻接 BFS（callers/callees/impact）。"""
    return _json(await _service(ctx.deps).relations(
        ctx.deps.session_id, canvas_id, node_id,
        mode=mode, depth=depth, limit=limit,
    ))


async def codegraph_index(ctx: RunContext[SessionDeps], force: bool = False) -> str:
    """受理索引作业（read + 索引副作用审查；不允许隐式 force）。"""
    return _json(await _service(ctx.deps).request_index(
        ctx.deps.session_id, force=bool(force),
    ))