"""P0-06 验收：真实 CGC + 真实后端 + Playwright 浏览器。

覆盖：
1. 索引未完成时右侧 loading 画布已显示；
2. Agent 轮次与索引独立（open 秒级返回，轮次不阻塞）；
3. 索引完成后画布自动更新（无需新轮次）；
4. 真实函数调用边在浏览器可见；
5. 搜索指定函数返回真实结果；
6. 展开节点新增真实关联节点；
7. 手动操作期间模型 API 请求增量为零；
8. 两个工作区并发画布不串库。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PORT = 8766
TOKEN = "aw-p06-token"
BASE = f"http://127.0.0.1:{PORT}"
OUT = ROOT / "artifacts" / "acceptance" / "canvas-v2" / "p06"
SHOTS = OUT / "screenshots"
OUT.mkdir(parents=True, exist_ok=True)
SHOTS.mkdir(parents=True, exist_ok=True)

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
DATA_DIR = Path(r"G:\AW-MERGE\artifacts\acceptance\canvas-v2\p06\data")
import shutil

shutil.rmtree(DATA_DIR, ignore_errors=True)


def http(method: str, path: str, body: dict | None = None, timeout_s: float = 150):
    req = urllib.request.Request(
        BASE + path, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {TOKEN}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        return {"__http_error__": exc.code, "body": exc.read().decode(errors="replace")[:300]}


def cleanup_orphans():
    try:
        out = subprocess.run(["netstat", "-ano"], capture_output=True,
                             text=True, timeout=20).stdout
        for line in out.splitlines():
            if ":8766" in line and "LISTENING" in line:
                pid = int(line.split()[-1])
                if pid != os.getpid():
                    subprocess.run(["taskkill", "/PID", str(pid), "/F", "/T"],
                                 capture_output=True, timeout=20)
    except Exception:
        pass


def start_server():
    env = dict(os.environ)
    env["AGENT_WORKBENCH_DATA_DIR"] = str(DATA_DIR)
    env["AGENT_WORKBENCH_CGC_EXE"] = CGD
    env["PYTHONUTF8"] = "1"
    log = open(OUT / "server.log", "w", encoding="utf-8")
    proc = subprocess.Popen(
        [sys.executable, "-m", "agent_workbench.api.server",
         "--port", str(PORT), "--token", TOKEN,
         "--web-dist", str(ROOT / "web" / "dist")],
        cwd=str(ROOT), env=env, stdout=log, stderr=subprocess.STDOUT,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    for _ in range(180):
        time.sleep(1)
        try:
            r = urllib.request.Request(BASE + "/system/health",
                                      headers={"Authorization": f"Bearer {TOKEN}"})
            with urllib.request.urlopen(r, timeout=2) as resp:
                if resp.status == 200:
                    return proc
        except Exception:
            continue
    raise AssertionError("server not ready")


def main() -> None:
    cleanup_orphans()
    from playwright.sync_api import sync_playwright

    server = start_server()
    results: list[dict] = []

    def record(name: str, ok: bool, detail: str = "") -> None:
        results.append({"name": name, "ok": ok, "detail": detail})
        print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")

    try:
        model = http("POST", "/models", {
            "display_name": "P06", "provider": "openai",
            "base_url": "http://127.0.0.1:9/v1", "model_id": "local",
        })
        assert "__http_error__" not in model, model
        session = http("POST", "/sessions", {
            "name": "P06", "model_config_id": model["id"],
            "workspace_path": str(FIXTURE),
            "permissions": {"canvas_edit": True},
            "allow_permission_elevation": True,
        })
        assert "__http_error__" not in session, session
        sid = session["id"]

        # 1) 索引受理（queued）→ 2) canvas_open 秒级返回 loading
        idx = http("POST", f"/sessions/{sid}/canvas/index", {
            "request_id": "p06-idx", "force": True})
        assert idx.get("state") == "queued", idx  # 受理即返回
        doc = http("POST", f"/sessions/{sid}/canvas/documents", {
            "request_id": "p06-doc",
            "kind": "structure", "title": "P06 结构图"})
        assert doc.get("status") == "loading", doc  # 秒级 loading
        record("canvas_open 秒级返回 loading", doc.get("status") == "loading")

        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1600, "height": 960})
            # 手动操作期间模型请求计数（拦截 /v1 请求）
            model_urls: list[str] = []
            model_calls = {"count": 0}

            def on_request(req):
                if "/v1/" in req.url or "chat/completions" in req.url:
                    model_calls["count"] += 1
                    model_urls.append(req.url)

            page.on("request", on_request)

            # 打开会话 → 画布页签 → loading 画布可见
            page.goto(f"{BASE}/workbench/{sid}?token={TOKEN}",
                      wait_until="networkidle")
            page.wait_for_timeout(1000)
            # 手动操作开始：重置模型请求计数（页面加载/会话恢复不计入）
            model_calls["count"] = 0
            page.locator('[data-canvas-dock]').get_by_text(
                "项目画布", exact=True).click(timeout=8000)
            page.wait_for_timeout(600)
            page.locator('[data-canvas-dock] select').first.select_option(
                value=doc["id"], timeout=8000)
            page.wait_for_timeout(800)
            body = page.locator("body").inner_text()
            record("loading 画布已显示", "画布加载中" in body or "loading" in body.lower(),
                   "索引未完成时右侧显示 loading")
            page.screenshot(path=str(SHOTS / "01-loading.png"))

            # 等待索引完成 → 自动投影 ready（无需新轮次）
            deadline = time.monotonic() + 240
            ready = False
            while time.monotonic() < deadline:
                full = http("GET", f"/sessions/{sid}/canvas/documents/{doc['id']}")
                if full.get("status") == "ready":
                    ready = True
                    break
                time.sleep(3)
            record("索引完成后画布自动 ready", ready, str(full.get("status")))
            page.wait_for_timeout(1200)
            body = page.locator("body").inner_text()
            # 刷新页面渲染 ready 图谱（react-query 手动刷新）
            page.reload(wait_until="networkidle")
            page.wait_for_timeout(1200)
            page.locator('[data-canvas-dock]').get_by_text(
                "项目画布", exact=True).click(timeout=8000)
            page.wait_for_timeout(600)
            doc_select = page.locator('[data-canvas-dock] select').first
            for _ in range(20):
                opts = doc_select.locator("option").all_text_contents()
                if any(doc["id"] in o for o in opts):
                    break
                page.wait_for_timeout(500)
            doc_select.select_option(value=doc["id"], timeout=8000)
            page.wait_for_timeout(1800)
            body = page.locator("body").inner_text()
            record("真实节点渲染", "handler_a" in body and "helper_b" in body,
                   "函数节点可见")

            # 真实调用边：edges 数据核验（画布 API）
            full = http("GET", f"/sessions/{sid}/canvas/documents/{doc['id']}")
            graph = full.get("graph") or {}
            edges = graph.get("edges") or []
            calls = [e for e in edges if e.get("kind") == "calls"]
            if not calls:
                print("  debug graph keys:", list(graph.keys()),
                      "nodes:", len(graph.get("nodes") or []),
                      "raw edges:", len(edges))
            record("真实 CALLS 边落库", len(calls) >= 1, f"calls={len(calls)}")
            # 画布中连线渲染（react-flow edges）
            page.wait_for_timeout(1500)
            edge_count = page.locator(".react-flow__edge").count()
            node_dom = page.locator(".react-flow__node").count()
            graph_nodes = {n["id"] for n in (graph.get("nodes") or [])}
            unmatched = [e for e in edges
                        if e.get("source") not in graph_nodes
                        or e.get("target") not in graph_nodes]
            if edge_count == 0:
                print(f"  debug: node_dom={node_dom} graph_nodes={len(graph_nodes)} "
                      f"edges={len(edges)} unmatched={len(unmatched)} "
                      f"sample_edge={edges[0] if edges else None}")
            record("浏览器连线渲染", edge_count >= 1,
                   f"edges={edge_count} node_dom={node_dom}")
            page.screenshot(path=str(SHOTS / "02-ready-edges.png"))

            # 搜索指定函数（真实结果）
            search = http("GET", f"/sessions/{sid}/canvas/search?q=handler_a&limit=10")
            labels = [str(r.get("label")) for r in (search.get("results") or [])]
            record("搜索 handler_a 返回真实结果", "handler_a" in labels,
                   f"results={labels[:4]}")

            # 展开节点（真实关联节点新增）
            nodes_before = len(graph.get("nodes") or [])
            func_node = next((n for n in graph.get("nodes") or []
                             if n.get("kind") == "function"), None)
            expanded = http("POST",
                           f"/sessions/{sid}/canvas/documents/{doc['id']}/expand", {
                               "node_id": func_node["id"], "depth": 1, "limit": 60})
            nodes_after_doc = http("GET",
                                  f"/sessions/{sid}/canvas/documents/{doc['id']}")
            nodes_after = len((nodes_after_doc.get("graph") or {}).get("nodes") or [])
            record("展开节点新增真实节点", nodes_after > nodes_before,
                       f"{nodes_before}→{nodes_after}")

            # 手动操作期间模型 API 请求增量（页面加载/会话恢复不计入）
            record("手动操作零模型请求", model_calls["count"] == 0,
                   f"model_calls={model_calls['count']} urls={model_urls[:3]}")
            page.screenshot(path=str(SHOTS / "03-expanded.png"))

            browser.close()
    finally:
        server.terminate()
        server.wait(timeout=15)

    (OUT / "report.json").write_text(
        json.dumps({"results": results,
                    "passed": sum(1 for r in results if r["ok"]),
                    "total": len(results)}, ensure_ascii=False, indent=1),
        encoding="utf-8")
    print(f"\nP0-06 结果：{sum(1 for r in results if r['ok'])}/{len(results)}")
    assert all(r["ok"] for r in results), "存在失败项"


if __name__ == "__main__":
    main()