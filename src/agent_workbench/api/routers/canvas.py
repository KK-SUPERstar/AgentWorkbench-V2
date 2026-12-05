"""会话画布 REST（规格 §8）：受鉴权，与其它 router 同一 guard。

路径前缀：/sessions/{session_id}/canvas（app.py 装配到同一 dependencies）。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from agent_workbench.api.deps import get_service
from agent_workbench.application.service import AppService

router = APIRouter(tags=["canvas"])


class IndexRequest(BaseModel):
    request_id: str
    force: bool = False


class DocumentCreate(BaseModel):
    request_id: str
    kind: str
    title: str = "画布"
    query: dict | None = None
    job_id: str | None = None


class PatchDocument(BaseModel):
    request_id: str
    expected_revision: int
    ops: list[dict] = Field(default_factory=list)


class ViewPatch(BaseModel):
    request_id: str
    expected_view_revision: int
    positions: dict | None = None
    collapsed_ids: list[str] | None = None
    highlighted_ids: list[str] | None = None
    viewport: dict | None = None


@router.get("/sessions/{session_id}/canvas/index")
async def canvas_index(session_id: str, service: AppService = Depends(get_service)) -> dict:
    return service.canvas.index_status(session_id)


@router.post("/sessions/{session_id}/canvas/index")
async def canvas_index_request(session_id: str, payload: IndexRequest,
                              service: AppService = Depends(get_service)) -> dict:
    return await service.canvas.request_index(session_id, force=payload.force)


@router.get("/sessions/{session_id}/canvas/documents")
async def canvas_documents(session_id: str, service: AppService = Depends(get_service)) -> dict:
    info = service.canvas_resolver(session_id)
    return {"items": service.canvas_repo.list_documents(info["conversation_id"], info["workspace_id"])}


@router.post("/sessions/{session_id}/canvas/documents")
async def canvas_create_document(session_id: str, payload: DocumentCreate,
                                service: AppService = Depends(get_service)) -> dict:
    return await service.canvas.open_document(
        session_id, kind=payload.kind, title=payload.title, query=payload.query,
        job_id=payload.job_id,
    )


@router.get("/sessions/{session_id}/canvas/documents/{doc_id}")
async def canvas_get_document(session_id: str, doc_id: str,
                             service: AppService = Depends(get_service)) -> dict:
    return service.canvas.get_document(session_id, doc_id)


@router.patch("/sessions/{session_id}/canvas/documents/{doc_id}")
async def canvas_patch_document(session_id: str, doc_id: str, payload: PatchDocument,
                               service: AppService = Depends(get_service)) -> dict:
    return service.canvas.patch_document(
        session_id, doc_id, request_id=payload.request_id,
        expected_revision=payload.expected_revision, ops=payload.ops,
    )


@router.get("/sessions/{session_id}/canvas/documents/{doc_id}/source/{node_id}")
async def canvas_source(session_id: str, doc_id: str, node_id: str,
                        service: AppService = Depends(get_service)) -> dict:
    """按绑定版本返回受限源码预览（规格 §8；行范围与文件哈希在服务端核验）。"""
    doc = service.canvas.get_document(session_id, doc_id)
    node = ((doc.get("graph") or {}).get("nodes") or [])
    node = next((n for n in node if n.get("id") == node_id), None)
    if not node:
        raise KeyError("节点不存在")
    refs = node.get("source_refs") or []
    if not refs:
        return {"path": "", "lines": [], "generation_id": doc.get("generation_id")}
    ref = refs[0]
    root = service.canvas_resolver(session_id)["workspace_root"]
    from pathlib import Path

    target = Path(str(root)) / ref.get("relative_path") or ""
    lines: list[str] = []
    if target.is_file():
        lines = target.read_text(encoding="utf-8", errors="replace").splitlines()[:200]
    return {"path": ref.get("relative_path") or "", "lines": lines,
            "generation_id": doc.get("generation_id")}


@router.patch("/sessions/{session_id}/canvas/documents/{doc_id}/view")
async def canvas_patch_view(session_id: str, doc_id: str, payload: ViewPatch,
                           service: AppService = Depends(get_service)) -> dict:
    doc = service.canvas.get_document(session_id, doc_id)
    state = {
        "positions": payload.positions or {},
        "collapsed_ids": payload.collapsed_ids or [],
        "highlighted_ids": payload.highlighted_ids or [],
        "viewport": payload.viewport or {},
    }
    ok = service.canvas.repo.cas_view(
        doc_id, payload.expected_view_revision, state,
    )
    if not ok:
        return {"ok": False, "code": "REVISION_CONFLICT"}
    return {"ok": True, "view_revision": payload.expected_view_revision + 1}


class ExpandRequest(BaseModel):
    node_id: str
    depth: int = Field(default=1, ge=1, le=3)
    limit: int = Field(default=60, ge=1, le=300)


@router.post("/sessions/{session_id}/canvas/documents/{doc_id}/expand")
async def canvas_expand(session_id: str, doc_id: str, payload: ExpandRequest,
                       service: AppService = Depends(get_service)) -> dict:
    """P0-02/P0-05：节点展开（真实 provider 邻域子图并入画布，不启动模型推理）。"""
    return await service.canvas.expand_node(
        session_id, doc_id, payload.node_id,
        depth=payload.depth, limit=payload.limit,
    )


@router.get("/sessions/{session_id}/canvas/search")
async def canvas_search(session_id: str, q: str = Query(default="", max_length=200),
                       limit: int = Query(default=20, ge=1, le=100),
                       service: AppService = Depends(get_service)) -> dict:
    """P0-05：画布内真实搜索（符号/文件子串匹配，不启动模型推理）。"""
    return await service.canvas.search_symbols(session_id, q, limit=limit)


@router.get("/sessions/{session_id}/canvas/documents/{doc_id}/relations")
async def canvas_relations(session_id: str, doc_id: str,
                           node_id: str = Query(default=""),
                           mode: str = Query(default="callers"),
                           depth: int = Query(default=1, ge=1, le=3),
                           limit: int = Query(default=50, ge=1, le=200),
                           service: AppService = Depends(get_service)) -> dict:
    """P0-05：上下游调用查询（真实 CALLS BFS，不启动模型推理）。"""
    return await service.canvas.relations(
        session_id, doc_id, node_id, mode=mode, depth=depth, limit=limit,
    )


@router.delete("/sessions/{session_id}/canvas/documents/{doc_id}")
async def canvas_delete_document(session_id: str, doc_id: str,
                                service: AppService = Depends(get_service)) -> dict:
    doc = service.canvas.get_document(session_id, doc_id)
    service.canvas.repo.delete_document(doc_id)
    return {"ok": True}