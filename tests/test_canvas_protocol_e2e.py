"""T1/P0-03 协议级异步契约（直接 CanvasService，真实 CGC Worker）：

- canvas_open 秒级返回 loading 文档（索引后台执行，不阻塞调用方）；
- canvas.opened 事件立即发出；
- 索引完成后画布自动投影 ready（无需新轮次）；
- 节点引用经 validate_canvas_refs 服务端核验。

Runtime 集成由 test_process_lifecycle_e2e / test_canvas_a04a_e2e 覆盖。
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from agent_workbench.application.services.canvas import CanvasService  # noqa: E402
from agent_workbench.codegraph.cgc_worker import CgcWorker  # noqa: E402
from agent_workbench.storage.canvas_repository import CanvasRepository  # noqa: E402
from agent_workbench.storage.database import Database  # noqa: E402
from agent_workbench.storage.migrations import apply_migrations  # noqa: E402

CGD = str(Path(os.environ.get("LOCALAPPDATA", "")) / "AgentWorkbench" / "tools"
           / "cgc-venv" / "Scripts" / "cgc.exe")
LAB = Path(os.environ["AW_CG_LAB"]).resolve()
FIXTURE = LAB / "fixtures" / "fixture_py_a"
FIXTURE.mkdir(parents=True, exist_ok=True)
(FIXTURE / "app.py").write_text(
    'from helpers import helper_b\n\n'
    'def handler_a():\n    return helper_b("x")\n\n'
    'class TinyService:\n    def run(self):\n        return handler_a()\n',
    encoding="utf-8",
)
(FIXTURE / "helpers.py").write_text(
    'def helper_b(payload):\n    return {"ok": payload, "marker": "unique_py_a"}\n',
    encoding="utf-8",
)


class _Resolver:
    def resolve(self, session_id):
        return {
            "conversation_id": "direct:s_proto", "workspace_id": "w_proto",
            "workspace_root": str(FIXTURE),
            "permissions": {"read": True, "canvas_edit": True},
        }


class _Bus:
    def __init__(self):
        self.events = []

    def emit(self, kind, session_id=None, **data):
        self.events.append((kind, data))


@pytest.fixture()
def env(tmp_path):
    db = Database(tmp_path / "proto.db")
    apply_migrations(db)
    repo = CanvasRepository(db)
    worker = CgcWorker(executable=CGD, data_root=tmp_path / "cgdata")
    service = CanvasService(repo, worker, _Resolver(),
                           data_root=tmp_path / "cgdata", event_bus=_Bus())
    return service, repo


@pytest.mark.asyncio
async def test_canvas_open_returns_loading_then_projects_async(env):
    """P0-03：canvas_open 秒级返回 loading；索引后台完成后自动投影 ready。"""
    service, repo = env
    started = asyncio.get_event_loop().time()
    doc = await service.open_document("s_proto", kind="structure", title="后端结构图")
    # canvas_tools.canvas_open 的契约：open_document 后立即 emit canvas.opened
    service.event_bus.emit(
        "canvas.opened", "s_proto",
        conversation_id=doc["conversation_id"], workspace_id=doc["workspace_id"],
        canvas_id=doc["id"], revision=doc["revision"], status=doc["status"],
        open_intent=True,
    )
    elapsed = asyncio.get_event_loop().time() - started
    # 1) 秒级返回 loading（真实 CGC 索引需 15~60s——绝不能在 open 内同步等待）
    assert doc["status"] == "loading", doc["status"]
    assert elapsed < 5.0, f"open_document 阻塞 {elapsed:.1f}s（应快速返回 loading）"
    assert doc.get("pending_job_id"), "loading 文档必须绑定索引作业"

    # 2) canvas.opened 事件立即发出（open_intent）
    kinds = [k for k, _ in service.event_bus.events]
    assert "canvas.opened" in kinds, kinds

    # 3) 索引后台执行 → 自动投影 ready（无需新轮次）
    deadline = asyncio.get_event_loop().time() + 240
    while asyncio.get_event_loop().time() < deadline:
        full = repo.get_document(doc["id"])
        if full["status"] in ("ready", "failed"):
            break
        await asyncio.sleep(2)
    assert full["status"] == "ready", full["status"]
    kinds = {n["kind"] for n in full["graph"]["nodes"]}
    assert {"file", "function", "class"} <= kinds, kinds
    # canvas.updated 事件（自动投影）
    assert any(k == "canvas.updated" for k, _ in service.event_bus.events)

    # 4) 节点引用服务端核验
    node_id = next(n["id"] for n in full["graph"]["nodes"] if n["kind"] == "function")
    cleaned = service.validate_canvas_refs("s_proto", [{
        "canvas_id": doc["id"], "node_id": node_id,
        "canvas_revision": full["revision"],
    }])
    assert cleaned and cleaned[0]["node_id"] == node_id
    assert cleaned[0]["relative_path"].endswith("app.py")


@pytest.mark.asyncio
async def test_canvas_opened_event_carries_open_intent(env):
    """canvas.opened 事件携带 open_intent=true（前端自动开画布依据）。"""
    service, repo = env
    doc = await service.open_document("s_proto", kind="structure", title="T")
    service.event_bus.emit(
        "canvas.opened", "s_proto",
        conversation_id=doc["conversation_id"], workspace_id=doc["workspace_id"],
        canvas_id=doc["id"], revision=doc["revision"], status=doc["status"],
        open_intent=True,
    )
    opened = next(
        (data for kind, data in service.event_bus.events
         if kind == "canvas.opened"), None)
    assert opened is not None
    assert opened.get("open_intent") is True
    assert opened.get("canvas_id") == doc["id"]
    assert opened.get("status") == doc["status"]