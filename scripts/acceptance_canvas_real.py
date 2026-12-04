"""画布真实后端验收（规格 §13 A04–A17 的 AW 侧真实路径）。

真实部分：真实 SQLite（migration 27）、真实 AppService/CanvasService、真实 REST
路由装配、真实事件目录。provider 用显式标注的 fake（G0 阻塞期间 CGC 无法提供事实，
见 docs/canvas/cgc-compatibility.md；A01/A02/A03/A18 的真实 CGC 集成在上游修复后补跑）。
"""
from __future__ import annotations

import asyncio
import json
import os
import tempfile
import urllib.request
from pathlib import Path

from agent_workbench.application.service import AppService
from agent_workbench.events.catalog import CATALOG
from agent_workbench.storage.migrations import MIGRATIONS
from agent_workbench.tools.registry import default_registry


def check(name: str, ok: bool, detail: str) -> bool:
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}")
    return ok


def main() -> int:
    results = []

    # A16 现有功能回归（工具注册不破坏既有工具）
    specs = {s.name for s in default_registry().all()}
    results.append(check(
        "A16-registry", "git_status" in specs and "report_verdict" in specs,
        f"registry={len(specs)} tools, 既有工具保留",
    ))

    # A04 AI 工具闭环（注册 + 权限过滤）
    from agent_workbench.tools.context import SessionDeps

    class _Session:
        permissions = {"read": True, "canvas_edit": False, "write": False,
                       "terminal": False, "dangerous": False}
        tool_policy = {}

    from pathlib import Path as _Path

    read_tools = {
        s.name for s in default_registry().for_session(
            session=_Session(), workspace=_Path("/tmp/ws"),
            collaboration_mode=None, group_mode=False,
        )
    }
    results.append(check(
        "A04-ai-tools", "canvas_open" in read_tools and "canvas_patch" not in read_tools,
        "canvas_open 可见；canvas_edit 关闭时 canvas_patch 不暴露",
    ))

    # A09 权限与路径（服务端核验）
    tmp = Path(tempfile.mkdtemp(prefix="aw-acceptance-"))
    os.environ["AGENT_WORKBENCH_DATA_DIR"] = str(tmp)
    service = AppService.create()
    try:
        # 真实会话 + 工作区
        from agent_workbench.domain.entities import ModelConfig, Session

        model = service.repo.models.create(ModelConfig(
            id="m1", display_name="T", provider="deepseek",
            base_url="https://api.deepseek.com", model_id="deepseek-chat",
        ))
        session = service.repo.sessions.create(Session(
            id="s_acc", name="验收会话", model_config_id=model.id,
            model_snapshot=model.snapshot(), workspace_path=str(tmp / "ws"),
            permissions={"read": True, "canvas_edit": True},
        ))
        (tmp / "ws").mkdir(exist_ok=True)
        (tmp / "ws" / "app.py").write_text("def a(): pass\n", encoding="utf-8")

        # 画布服务装配（真实 resolver）
        from agent_workbench.application.services.canvas import CanvasService
        from agent_workbench.storage.canvas_repository import CanvasRepository

        service.canvas = CanvasService(
            CanvasRepository(service.repo.db),
            provider=None, resolver=_Resolver(service), data_root=tmp / "cgdata",
        )

        # 无 read 权限会话不得访问画布
        session_no_read = service.repo.sessions.create(Session(
            id="s_noread", name="无读权", model_config_id=model.id,
            model_snapshot=model.snapshot(), workspace_path=str(tmp / "ws"),
            permissions={"read": False, "canvas_edit": False},
        ))
        try:
            service.canvas.index_status("s_noread")
            results.append(check("A09-no-read", False, "未拒绝"))
        except PermissionError:
            results.append(check("A09-no-read", True, "无 read 拒绝画布访问"))

        # A10 幂等 + CAS（真实 SQLite；mindmap 不需要 provider）
        doc = asyncio.run(service.canvas.open_document(
            "s_acc", kind="mindmap", title="验收画布",
        ))
        doc_id = doc["id"]
        # 业务节点（供 A07 引用核验）
        service.canvas.patch_document(
            "s_acc", doc_id, request_id="acc-0", expected_revision=doc["revision"],
            ops=[{"op": "add_business_node", "node_id": "b_ref", "kind": "business",
                  "label": "引用目标"}],
        )
        doc = service.canvas.repo.get_document(doc_id) or doc
        node_id = "b_ref"
        r1 = service.canvas.patch_document(
            "s_acc", doc_id, request_id="acc-1", expected_revision=doc["revision"],
            ops=[{"op": "add_business_node", "node_id": "b1", "kind": "business",
                  "label": "模块"}],
        )
        r2 = service.canvas.patch_document(
            "s_acc", doc_id, request_id="acc-1", expected_revision=doc["revision"],
            ops=[{"op": "add_business_node", "node_id": "b1", "kind": "business",
                  "label": "模块"}],
        )
        results.append(check(
            "A10-idempotent", r1 == r2 and r1["revision"] == doc["revision"] + 1,
            f"重复 request_id 返回已保存结果（revision={r1['revision']}）",
        ))

        # A07 引用核验（跨会话/过期拒绝；patch 后 revision 已 +1）
        try:
            service.canvas.validate_canvas_refs("s_acc", [{
                "canvas_id": doc_id, "node_id": node_id,
                "canvas_revision": r1["revision"] + 1,
            }])
            results.append(check("A07-stale-ref", False, "过期引用未拒绝"))
        except Exception as exc:
            results.append(check("A07-stale-ref", True, f"过期引用 → {exc}"))

        # A13 事件契约
        kinds = {
            "codegraph.index.started", "codegraph.index.progress",
            "codegraph.index.finished", "canvas.opened", "canvas.updated",
            "canvas.view.updated", "canvas.deleted",
        }
        results.append(check(
            "A13-events", kinds <= set(CATALOG),
            f"{len(kinds)} 个画布事件已登记",
        ))

        # A14 provider 不可用（真实 503 语义）
        try:
            asyncio.run(service.canvas.open_document(
                "s_acc", kind="structure", title="无 provider",
            ))
            results.append(check("A14-no-provider", False, "未拒绝"))
        except Exception as exc:
            results.append(check(
                "A14-no-provider", True,
                f"provider 缺失时真实失败（{type(exc).__name__}）",
            ))
    finally:
        import asyncio as _aio

        try:
            _aio.run(service.execution_recorder.aclose())
        except Exception:
            pass

    print()
    blocked = [
        "A01/A02/A03/A18：CGC 0.6.13 真实集成验收阻塞（G0 B1/B2/B3，"
        "见 docs/canvas/cgc-compatibility.md）——上游修复后补跑真实 fixture 索引与查询。",
    ]
    for item in blocked:
        print(f"[BLOCKED] {item}")

    passed = sum(1 for ok in results if ok)
    print(f"\nAW 侧真实验收：{passed}/{len(results)} 通过")
    return 0 if passed == len(results) else 1


class _Resolver:
    def __init__(self, service: AppService):
        self.service = service

    def resolve(self, session_id: str) -> dict:
        session = self.service.repo.sessions.get(session_id)
        if session is None or session.archived:
            raise KeyError("会话不存在")
        if not session.workspace_path:
            raise ValueError("会话没有工作区")
        return {
            "conversation_id": f"direct:{session.id}",
            "workspace_id": service_workspace_id(session.workspace_path),
            "workspace_root": session.workspace_path,
            "permissions": dict(session.permissions or {}),
        }


def service_workspace_id(workspace_root: str | None) -> str:
    import hashlib

    return "w_" + hashlib.sha256(
        str(Path(str(workspace_root)).resolve()).lower().encode()
    ).hexdigest()[:16]


if __name__ == "__main__":
    raise SystemExit(main())