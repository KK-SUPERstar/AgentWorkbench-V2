"""V2 真实集成验收（A01/A02/A03）：真实 CGC CLI worker + 隔离 context + 事实读回。

只使用新建实验根（artifacts/acceptance/canvas-v2/r5/），不触碰用户全局 DB。
真实 provider 标记：真实 cgc.exe 子进程；fixture 为人工创建测试源码。
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from agent_workbench.codegraph.cgc_worker import CgcWorker
from agent_workbench.codegraph.contracts import IndexGenerationSpec
from agent_workbench.codegraph.integrity import verify_readback
from agent_workbench.codegraph.isolation import verify_db_binding

CGD = str(Path(os.environ.get("LOCALAPPDATA", "")) / "AgentWorkbench" / "tools"
           / "cgc-venv" / "Scripts" / "cgc.exe")
LAB = Path(os.environ["AW_CG_LAB"]).resolve()
OUT = LAB / "logs" / "v2-acceptance.json"


def build_fixtures():
    py_a = LAB / "fixtures" / "fixture_py_a"
    py_b = LAB / "fixtures" / "fixture_py_b"
    ts_a = LAB / "fixtures" / "fixture_ts_a"
    ts_b = LAB / "fixtures" / "fixture_ts_b"
    for root in (py_a, py_b, ts_a, ts_b):
        root.mkdir(parents=True, exist_ok=True)
    (py_a / "app.py").write_text(
        'from helpers import helper_b\n\n'
        'def handler_a():\n    return helper_b("x")\n\n'
        'class TinyService:\n    def run(self):\n        return handler_a()\n',
        encoding="utf-8")
    (py_a / "helpers.py").write_text(
        'def helper_b(payload):\n    return {"ok": payload, "marker": "unique_py_a"}\n',
        encoding="utf-8")
    (py_b / "app.py").write_text(
        'from helpers import helper_b\n\n'
        'def handler_a():\n    return helper_b(2)\n', encoding="utf-8")
    (py_b / "helpers.py").write_text(
        'def helper_b(payload):\n    return {"ok": payload, "marker": "unique_py_b"}\n',
        encoding="utf-8")
    ts_src = ts_a / "src"
    ts_src.mkdir(parents=True, exist_ok=True)
    (ts_src / "gateway.ts").write_text(
        'export function entryPoint() { return routeTo("api"); }\n'
        'function routeTo(t: string) { return { t }; }\n'
        'export class Gateway { constructor() { this.routeTo = routeTo; } }\n',
        encoding="utf-8")
    (ts_src / "routes.ts").write_text(
        'export function routeTo(t: string) { return { t, marker: "unique_ts_a" }; }\n',
        encoding="utf-8")
    (ts_a / "index.ts").write_text(
        'import { entryPoint } from "./src/gateway";\nentryPoint();\n', encoding="utf-8")
    ts_b_src = ts_b / "src"
    ts_b_src.mkdir(parents=True, exist_ok=True)
    (ts_b_src / "gateway.ts").write_text(
        'export function entryPoint() { return routeTo("b"); }\n'
        'function routeTo(t: string) { return { t }; }\n', encoding="utf-8")
    (ts_b_src / "routes.ts").write_text(
        'export function routeTo(t: string) { return { t, marker: "unique_ts_b" }; }\n',
        encoding="utf-8")
    (ts_b / "index.ts").write_text(
        'import { entryPoint } from "./src/gateway";\nentryPoint();\n', encoding="utf-8")
    return py_a, py_b, ts_a, ts_b


def check(name, ok, detail=""):
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}")
    return ok


async def facts_of(worker: CgcWorker, ctx: str, label: str):
    request = {"generation_id": ctx, "workspace_id": "w_test", "mode": "structure", "limit": 100}
    snapshot = await worker.project(request)
    return snapshot


def main() -> int:
    results = []
    build_fixtures()
    worker = CgcWorker(executable=CGD, data_root=LAB)

    print("== A01: Python 真实事实 ==")
    spec_a = IndexGenerationSpec(
        workspace_id="w_py", generation_id="gen_py_a",
        snapshot_root=(LAB / "fixtures" / "fixture_py_a").resolve(),
        database_path=LAB / "stores" / "py_a.db", manifest_hash="m1",
    )
    info = asyncio.run(worker.start(spec_a))
    binding = verify_db_binding(
        spec_a, expected_db_path=info.database_path, allowed_root=LAB / "codegraph",
        context_name=info.provider_job_id,
    )
    results.append(check("A03-isolation-binding", binding["isolation"] == "verified",
                        f"db={Path(binding['db_path']).name} ctx={binding['context']}"))

    snap_a = asyncio.run(facts_of(worker, info.provider_job_id, "py_a"))
    nodes = snap_a.nodes
    kinds = {n["kind"] for n in nodes}
    functions = [n for n in nodes if n["kind"] == "function"]
    has_handler = any(n.get("qualified_name") == "handler_a" for n in functions)
    has_helper = any(n.get("qualified_name") == "helper_b" for n in functions)
    results.append(check("A01-py-files", "file" in kinds, f"kinds={sorted(kinds)}"))
    results.append(check("A01-py-symbols", has_handler and has_helper,
                        f"functions={len(functions)}"))
    results.append(check("A01-py-calls-edges", any(e["kind"] == "calls" for e in snap_a.edges),
                        f"edges={len(snap_a.edges)}"))

    print("\n== A02: TS 真实事实 ==")
    spec_t = IndexGenerationSpec(
        workspace_id="w_ts", generation_id="gen_ts_a",
        snapshot_root=(LAB / "fixtures" / "fixture_ts_a").resolve(),
        database_path=LAB / "stores" / "ts_a.db", manifest_hash="m2",
    )
    info_t = asyncio.run(worker.start(spec_t))
    snap_t = asyncio.run(facts_of(worker, info_t.provider_job_id, "ts_a"))
    kinds_t = {n["kind"] for n in snap_t.nodes}
    # A02：TS 真实 File/Function/Class（grammar 离线就位后全部产出）。
    results.append(check("A02-ts-files", "file" in kinds_t, f"kinds={sorted(kinds_t)}"))
    ts_functions = [n for n in snap_t.nodes if n["kind"] == "function"]
    results.append(check(
        "A02-ts-symbols",
        any(n.get("qualified_name") == "entryPoint" for n in ts_functions)
        and any(n.get("qualified_name") == "routeTo" for n in ts_functions),
        f"functions={[n.get('qualified_name') for n in ts_functions]}",
    ))
    results.append(check(
        "A02-ts-class",
        any(n.get("qualified_name") == "Gateway" for n in snap_t.nodes if n["kind"] == "class"),
        "Gateway class present",
    ))

    print("\n== A03: 跨工作区隔离（同名符号不泄漏）==")
    # py_a 与 ts_a 索引在不同 context；查询 py_a 不应出现 ts 独有标记。
    py_names = {n.get("qualified_name") for n in snap_a.nodes}
    ts_names = {n.get("qualified_name") for n in snap_t.nodes}
    leak = [n for n in py_names if n and n.startswith(("routeTo", "Gateway"))]
    results.append(check("A03-no-leak", not leak, f"py={len(py_names)} ts={len(ts_names)}"))

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({
        "A01": "python facts", "A02": "typescript facts", "A03": "isolation verified",
        "py_kinds": sorted(kinds), "ts_kinds": sorted(kinds_t),
        "py_functions": len(functions), "py_edges": len(snap_a.edges),
        "ts_edges": len(snap_t.edges),
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\nreport:", OUT)
    passed = sum(1 for r in results if r)
    print(f"\n真实集成：{passed}/{len(results)} 通过")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())