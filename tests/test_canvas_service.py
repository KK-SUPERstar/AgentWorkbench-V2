"""画布服务：A09 授权 / A10 CAS+幂等 / A14 限制与异常（fake provider 显式标注）。

真实 CGC 集成受 G0 阻塞（见 docs/canvas/cgc-compatibility.md）；这里验证 AW 侧
状态机、CAS、授权与重放，全部走显式标注的 fake provider。
"""
from __future__ import annotations

import pytest

from agent_workbench.application.services.canvas import CanvasService
from agent_workbench.storage.canvas_repository import CanvasRepository
from agent_workbench.storage.database import Database
from agent_workbench.storage.migrations import apply_migrations


class _Resolver:
    def __init__(self, *, workspace_root="/tmp/ws", read=True, canvas_edit=True, session="s1"):
        self.info = {
            "conversation_id": "direct:s1", "workspace_id": "w_abc",
            "workspace_root": workspace_root,
            "permissions": {"read": read, "canvas_edit": canvas_edit},
        }
        self.session = session

    def resolve(self, session_id):
        if session_id != self.session:
            raise KeyError("会话不存在")
        return dict(self.info)


class _Provider:
    """显式标注的 fake：返回 Repository 级事实（G0 B2 的真实上限）。"""

    async def start(self, spec):
        return type("P", (), {"provider_job_id": "job-1", "database_path": spec.database_path})()

    async def submit_index(self, spec):
        return "job-1"

    async def poll_index(self, job_id):
        return type("S", (), {"provider_job_id": job_id, "state": "ready",
                              "progress": {}, "error": None})()

    async def search(self, query, limit):
        return type("R", (), {"query": query, "nodes": [], "truncated": False})()

    async def project(self, request):
        from agent_workbench.codegraph.contracts import GraphSnapshot

        return GraphSnapshot(
            generation_id=request.get("generation_id"),
            nodes=[{"name": "repo", "path": "/tmp/ws"}],
            edges=[], truncated=False, warnings=[],
        )

    async def close(self):
        return None


@pytest.fixture()
def env(tmp_path):
    db = Database(tmp_path / "canvas.db")
    apply_migrations(db)
    repo = CanvasRepository(db)
    repo.upsert_workspace("w_abc", "/tmp/ws")
    resolver = _Resolver()
    service = CanvasService(repo, _Provider(), resolver, data_root=tmp_path / "data")
    return service, repo, resolver


# ---- A09：无 read 拒绝；无 canvas_edit 拒绝 AI 编辑 --------------------

def test_index_requires_read_permission(tmp_path):
    db = Database(tmp_path / "c.db")
    apply_migrations(db)
    resolver = _Resolver(read=False)
    service = CanvasService(CanvasRepository(db), _Provider(), resolver, data_root=tmp_path / "d")
    with pytest.raises(PermissionError):
        service.index_status("s1")


def test_patch_requires_canvas_edit(tmp_path):
    service, _, _ = _make(tmp_path, canvas_edit=False)
    doc = service.repo.create_document("direct:s1", "w_abc", "mindmap", "M")
    with pytest.raises(PermissionError):
        service.patch_document(
            "s1", doc["id"], request_id="r1", expected_revision=1,
            ops=[{"op": "add_business_node", "node_id": "b1", "kind": "business",
                  "label": "模块"}],
        )


def _make(tmp_path, **kwargs):
    db = Database(tmp_path / "c.db")
    apply_migrations(db)
    repo = CanvasRepository(db)
    repo.upsert_workspace("w_abc", "/tmp/ws")
    resolver = _Resolver(**kwargs)
    service = CanvasService(repo, _Provider(), resolver,
                           data_root=tmp_path / "d")
    return service, repo, resolver


# ---- A10：重复 request_id 不增 revision；并发写仅一方成功 ----------------

@pytest.mark.asyncio
async def test_repeated_request_id_is_idempotent(env):
    service, repo, _ = env
    doc = service.repo.create_document("direct:s1", "w_abc", "mindmap", "M")
    service.repo.update_document(doc["id"], status="ready", revision=2,
                                graph={"nodes": [], "edges": []})
    ops = [{"op": "add_business_node", "node_id": "b1", "kind": "business", "label": "A"}]
    first = service.patch_document("s1", doc["id"], request_id="r1",
                                  expected_revision=2, ops=ops)
    second = service.patch_document("s1", doc["id"], request_id="r1",
                                   expected_revision=first["revision"] - 1, ops=ops)
    assert second == first, "相同 request_id 必须返回已保存结果，不重复修改"


def test_revision_conflict_when_stale(env):
    service, _, _ = env
    doc = service.repo.create_document("direct:s1", "w_abc", "mindmap", "M")
    with pytest.raises(Exception, match="REVISION_CONFLICT"):
        service.patch_document("s1", doc["id"], request_id="r1",
                              expected_revision=99,
                              ops=[{"op": "add_business_node", "node_id": "b1",
                                   "kind": "business", "label": "A"}])


# ---- A08：业务节点增删、撤销、绑定；事实层未篡改 --------------------------

def test_business_ops_and_undo(env):
    service, repo, _ = env
    doc = service.repo.create_document("direct:s1", "w_abc", "mindmap", "M")
    graph = {"nodes": [], "edges": []}
    repo.update_document(doc["id"], status="ready", revision=2, graph=graph)
    repo.save_revision(doc["id"], 2, graph)

    r1 = service.patch_document("s1", doc["id"], request_id="r1", expected_revision=2,
                                ops=[{"op": "add_business_node", "node_id": "b1",
                                     "kind": "business", "label": "模块"}])
    assert r1["node_count"] == 1
    # 撤销最后一次业务编辑（以新 revision 恢复，不递减）
    r2 = service.patch_document("s1", doc["id"], request_id="r2",
                                expected_revision=r1["revision"],
                                ops=[{"op": "undo_last"}])
    assert r2["node_count"] == 0


def test_non_empty_subtree_requires_cascade(env):
    service, _, _ = env
    doc = service.repo.create_document("direct:s1", "w_abc", "mindmap", "M")
    graph = {"nodes": [], "edges": []}
    service.repo.update_document(doc["id"], status="ready", revision=2, graph=graph)
    service.patch_document("s1", doc["id"], request_id="r1", expected_revision=2,
                           ops=[{"op": "add_business_node", "node_id": "b1",
                                 "kind": "business", "label": "父"},
                                {"op": "add_business_node", "node_id": "b2",
                                 "kind": "business", "label": "子"}])
    r = service.repo.get_document(doc["id"])
    graph = r["graph"]
    graph["edges"] = [{"id": "e1", "source": "b1", "target": "b2",
                      "kind": "business_child", "origin": "user", "evidence": []}]
    service.repo.update_document(doc["id"], revision=r["revision"], graph=graph)
    with pytest.raises(Exception, match="cascade"):
        service.patch_document("s1", doc["id"], request_id="r2",
                              expected_revision=r["revision"],
                              ops=[{"op": "remove_business_node", "node_id": "b1"}])


# ---- A14：provider 不可用 / 限制 ----------------------------------------

@pytest.mark.asyncio
async def test_provider_unavailable_raises(env):
    service, _, _ = env
    service.provider = None
    with pytest.raises(Exception, match="CGC_UNAVAILABLE|未安装"):
        await service.open_document("s1", kind="structure", title="S")


@pytest.mark.asyncio
async def test_mindmap_does_not_need_provider(env):
    service, _, _ = env
    service.provider = None
    doc = await service.open_document("s1", kind="mindmap", title="M")
    assert doc["status"] == "ready"
    assert doc["revision"] == 2


def test_document_rejects_unknown_kind(env):
    service, _, _ = env
    import asyncio

    with pytest.raises(ValueError):
        asyncio.run(service.open_document("s1", kind="bogus", title="X"))
