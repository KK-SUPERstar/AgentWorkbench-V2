"""R0/R1：context 注册表位置核验 + 隔离 context 索引与事实查询。

只使用新建实验根（aw-codegraph-lab/<run_id>），不触碰用户全局 CGC DB。
"""
from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

CGD = r"C:\Users\admin\AppData\Local\AgentWorkbench\tools\cgc-venv\Scripts\cgc.exe"
LAB = Path(os.environ["AW_CG_LAB"]).resolve()
CTX_A = str(LAB / "stores" / "ctx-a")
CTX_B = str(LAB / "stores" / "ctx-b")


def run(args, timeout=300):
    env = dict(os.environ)
    env.update({"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"})
    env.pop("CGC_CONTEXT", None)
    return subprocess.run(
        [CGD, *args], capture_output=True, text=True, encoding="utf-8",
        errors="replace", env=env, timeout=timeout, cwd=str(LAB),
    )


def build_fixtures():
    py_a = LAB / "fixtures" / "fixture_py_a"
    py_b = LAB / "fixtures" / "fixture_py_b"
    ts_a = LAB / "fixtures" / "fixture_ts_a"
    ts_b = LAB / "fixtures" / "fixture_ts_b"
    for root in (py_a, py_b, ts_a, ts_b):
        root.mkdir(parents=True, exist_ok=True)

    (py_a / "app.py").write_text(
        '"""App A."""\n\n'
        "from helpers import helper_b\n\n\n"
        "def handler_a():\n"
        '    """Handle A."""\n'
        "    return helper_b(\"x\")\n\n\n"
        "class TinyService:\n"
        "    def run(self):\n"
        "        return handler_a()\n",
        encoding="utf-8",
    )
    (py_a / "helpers.py").write_text(
        '"""Helpers A."""\n\n\n'
        "def helper_b(payload):\n"
        '    """Helper B."""\n'
        '    return {"ok": payload, "marker": "unique_py_a"}\n',
        encoding="utf-8",
    )
    (py_b / "app.py").write_text(
        '"""App B."""\n\n'
        "from helpers import helper_b\n\n\n"
        "def handler_a():\n"
        '    """Handle A (same name)."""\n'
        "    return helper_b(2)\n",
        encoding="utf-8",
    )
    (py_b / "helpers.py").write_text(
        '"""Helpers B."""\n\n\n'
        "def helper_b(payload):\n"
        '    """Helper B (same name)."""\n'
        '    return {"ok": payload, "marker": "unique_py_b"}\n',
        encoding="utf-8",
    )
    ts_src = ts_a / "src"
    ts_src.mkdir(parents=True, exist_ok=True)
    (ts_src / "gateway.ts").write_text(
        '// gateway A\nexport function entryPoint() {\n'
        "  return routeTo(\"api\");\n}\n\n"
        "function routeTo(target: string) {\n  return { target };\n}\n\n"
        "export class Gateway {\n"
        "  constructor() { this.routeTo = routeTo; }\n}\n",
        encoding="utf-8",
    )
    (ts_src / "routes.ts").write_text(
        '// routes A\nexport function routeTo(target: string) {\n'
        '  return { target, marker: "unique_ts_a" };\n}\n',
        encoding="utf-8",
    )
    (ts_src / "View.tsx").write_text(
        'import React from "react";\n\nexport function View() {\n'
        "  return React.createElement(\"div\");\n}\n",
        encoding="utf-8",
    )
    (ts_a / "index.ts").write_text(
        'import { entryPoint } from "./src/gateway";\nentryPoint();\n',
        encoding="utf-8",
    )
    ts_b_src = ts_b / "src"
    ts_b_src.mkdir(parents=True, exist_ok=True)
    (ts_b_src / "gateway.ts").write_text(
        '// gateway B\nexport function entryPoint() {\n'
        "  return routeTo(\"b\");\n}\n\n"
        "function routeTo(target: string) {\n  return { target };\n}\n",
        encoding="utf-8",
    )
    (ts_b_src / "routes.ts").write_text(
        '// routes B\nexport function routeTo(target: string) {\n'
        '  return { target, marker: "unique_ts_b" };\n}\n',
        encoding="utf-8",
    )
    (ts_b / "index.ts").write_text(
        'import { entryPoint } from "./src/gateway";\nentryPoint();\n',
        encoding="utf-8",
    )
    return py_a, py_b, ts_a, ts_b


def main() -> int:
    build_fixtures()
    print("== context create (isolated db paths) ==")
    for name, path in (("ctxA", CTX_A), ("ctxB", CTX_B)):
        out = run(["context", "create", name, "--database", "kuzudb", "--db-path", path])
        print(f"{name}: rc={out.returncode} {(out.stdout or out.stderr).strip()[:120]}")

    print("\n== index fixture_py_a into ctxA ==")
    out = run(["index", str(LAB / "fixtures" / "fixture_py_a"), "--context", "ctxA"])
    print(f"rc={out.returncode}")
    print("stdout:", (out.stdout or "")[-500:])
    print("stderr:", (out.stderr or "")[-300:])

    print("\n== wait then query ctxA facts ==")
    time.sleep(2)
    for q in (
        "MATCH (n) RETURN labels(n) AS label, count(*) AS cnt",
        "MATCH (n:Function) RETURN n.name AS name, n.file_path AS file LIMIT 10",
        "MATCH (a)-[r]->(b) RETURN type(r) AS rel, count(*) AS cnt",
    ):
        out = run(["query", q, "--context", "ctxA"])
        body = out.stdout
        start = body.find("[")
        print(f"-- {q}")
        print("rc:", out.returncode, (body[start:start + 700] if start >= 0 else body[:300]))

    print("\n== isolation: unique markers ==")
    out_a = run(["query",
                 "MATCH (n) WHERE n.name CONTAINS 'marker' OR (n:File) RETURN labels(n) AS l, n.name AS n LIMIT 20",
                 "--context", "ctxA"])
    print("ctxA marker/any rows:", (out_a.stdout or out_a.stderr)[:400])
    out_b = run(["query", "MATCH (n) RETURN labels(n) AS label, count(*) AS cnt", "--context", "ctxB"])
    print("ctxB counts (should be empty):", (out_b.stdout or out_b.stderr)[:200])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())