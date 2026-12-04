"""G0：CGC 真实索引 + 图 schema 验证（Python/TS fixtures + 同名函数隔离）。

只读验证：索引 fixture 工作区，查询真实 labels/属性/边；两个工作区互不泄露。
输出脱敏摘要写入 stdout（供 docs/canvas/cgc-compatibility.md 引用）。
"""
from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE = "http://127.0.0.1:18765"
FIXTURES = Path(r"G:\AW-MERGE\artifacts\acceptance\canvas\fixtures")
TIMEOUT = 60


def call(path: str, payload: dict | None = None, method: str = "POST") -> dict:
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        BASE + path, data=data, method=method,
        headers={"Content-Type": "application/json"},
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=TIMEOUT) as resp:
        return json.loads(resp.read())


def tool(name: str, arguments: dict) -> dict:
    return call("/api/v1/tools/call", {"name": name, "arguments": arguments})


def index(path: str) -> str:
    result = call("/api/v1/index", {"path": path})
    return str(result.get("data", {}).get("job_id") or result.get("job_id") or "")


def wait_job(job_id: str, workspace: str, rounds: int = 60) -> dict:
    for _ in range(rounds):
        status = tool("check_job_status", {"job_id": job_id})
        state = status.get("data", status)
        progress = state.get("progress") or state.get("status") or ""
        print("  job:", job_id[:12], "->", json.dumps(state)[:220])
        if str(state.get("status", "")).lower() in ("completed", "failed", "error"):
            return state
        time.sleep(2)
    return {"status": "timeout"}


def query(cypher: str, params: dict | None = None) -> dict:
    return call("/api/v1/query", {"query": cypher, "params": params or {}})


def main() -> int:
    print("== CGC version ==")
    print(call("/api/v1/status", method="GET"))
    results = {}
    for name in ("ws-python", "ws-typescript"):
        root = (FIXTURES / name).resolve()
        print(f"\n== index {name}: {root} ==")
        job_id = index(str(root))
        print("job_id:", job_id)
        state = wait_job(job_id, str(root))
        results[name] = {"job": job_id, "state": state}

    print("\n== graph schema (python workspace) ==")
    labels = query("MATCH (n) RETURN DISTINCT labels(n) AS label LIMIT 50")
    print("labels:", json.dumps(labels)[:800])

    print("\n== sample python nodes ==")
    nodes = query(
        "MATCH (n) WHERE n.file_path ENDS WITH 'app.py' "
        "RETURN labels(n) AS label, n.name AS name, n.file_path AS file, "
        "n.start_line AS start, n.end_line AS end LIMIT 20"
    )
    print(json.dumps(nodes)[:1500])

    print("\n== calls edges (python) ==")
    edges = query(
        "MATCH (a)-[r]->(b) WHERE type(r) = 'CALLS' "
        "RETURN a.name AS src, b.name AS dst LIMIT 20"
    )
    print(json.dumps(edges)[:1200])

    print("\n== isolation: same-name functions across workspaces ==")
    py_hits = tool("find_code", {"query": "handler_a", "repo_path": str((FIXTURES / 'ws-python').resolve())})
    ts_hits = tool("find_code", {"query": "entryPoint", "repo_path": str((FIXTURES / 'ws-typescript').resolve())})
    print("python handler_a hits:", json.dumps(py_hits)[:400])
    print("ts entryPoint hits:", json.dumps(ts_hits)[:400])
    py_only = "ws-typescript" not in json.dumps(py_hits)
    ts_only = "ws-python" not in json.dumps(ts_hits)
    print("isolation python-only:", py_only, " ts-only:", ts_only)

    out = {
        "cgc_version": "0.6.13",
        "database": "falkordb",
        "gateway": {"health": "/health", "status": "/api/v1/status"},
        "workspaces": results,
        "labels": labels,
        "isolation": {"python_only": py_only, "typescript_only": ts_only},
    }
    print("\n== summary ==")
    print(json.dumps(out, ensure_ascii=False, indent=2)[:2000])
    return 0 if (py_only and ts_only) else 2


if __name__ == "__main__":
    raise SystemExit(main())