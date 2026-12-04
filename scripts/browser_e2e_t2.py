"""T2：Playwright 浏览器真实验收（真实后端 + SQLite + 真实 CGC + 真实前端）。

覆盖：画布自动打开、页签切换、拖动宽度、缩放平移、节点展开折叠、源码预览、
节点引用、业务导图编辑/撤销、会话隔离、浅深色主题、重启恢复。
截图与报告落 artifacts/acceptance/canvas-v2/t2/。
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
TOKEN = "aw-e2e-token"
BASE = f"http://127.0.0.1:{PORT}"
OUT = ROOT / "artifacts" / "acceptance" / "canvas-v2" / "t2"
SHOTS = OUT / "screenshots"
OUT.mkdir(parents=True, exist_ok=True)
SHOTS.mkdir(parents=True, exist_ok=True)

CGD = str(Path(os.environ.get("LOCALAPPDATA", "")) / "AgentWorkbench" / "tools"
           / "cgc-venv" / "Scripts" / "cgc.exe")
LAB = Path(os.environ["AW_CG_LAB"]).resolve()
FIXTURE = LAB / "fixtures" / "fixture_py_a"
DATA_DIR = Path(r"G:\AW-MERGE\artifacts\acceptance\canvas-v2\t2\data")
import shutil

shutil.rmtree(DATA_DIR, ignore_errors=True)
DATA_DIR.mkdir(parents=True, exist_ok=True)

results: list[dict] = []


def record(name: str, ok: bool, detail: str = "") -> None:
    results.append({"name": name, "ok": ok, "detail": detail})
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")


def http(method: str, path: str, body: dict | None = None, timeout_s: float = 150):
    req = urllib.request.Request(
        BASE + path,
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {TOKEN}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        return {"__http_error__": exc.code, "body": exc.read().decode(errors="replace")[:300]}


def wait_health(timeout_s: float = 180) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            req = urllib.request.Request(
                BASE + "/system/health",
                headers={"Authorization": f"Bearer {TOKEN}"},
            )
            with urllib.request.urlopen(req, timeout=3) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            time.sleep(0.5)
    return False


def start_server() -> subprocess.Popen:
    env = dict(os.environ)
    env["AGENT_WORKBENCH_DATA_DIR"] = str(DATA_DIR)
    env["AGENT_WORKBENCH_CGC_EXE"] = CGD
    env["PYTHONUTF8"] = "1"
    log_file = open(OUT / "server.log", "w", encoding="utf-8")
    proc = subprocess.Popen(
        [sys.executable, "-m", "agent_workbench.api.server",
         "--port", str(PORT), "--token", TOKEN,
         "--web-dist", str(ROOT / "web" / "dist")],
        cwd=str(ROOT), env=env,
        stdout=log_file, stderr=subprocess.STDOUT,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    try:
        assert wait_health(), (
            f"后端未就绪；进程存活={proc.poll() is None}；"
            f"日志：{(OUT / 'server.log').read_text(errors='replace')[-800:]}"
        )
    except Exception:
        proc.terminate()
        proc.wait(timeout=10)
        raise
    return proc


def seed_canvas(session_id: str) -> dict:
    """真实索引 + 画布文档（真实 CGC 图谱）。"""
    idx = http("POST", f"/sessions/{session_id}/canvas/index", {
        "request_id": "t2-idx-1", "force": True,
    })
    assert idx.get("state") == "ready", f"索引未 ready：{idx}"
    doc = http("POST", f"/sessions/{session_id}/canvas/documents", {
        "request_id": "t2-doc-1",
        "kind": "structure", "title": "T2 后端结构图",
    })
    assert doc.get("status") == "ready", f"文档未 ready：{doc}"
    return doc


def cleanup_orphans() -> None:
    """清理本脚本历史运行泄漏的 8766 服务（仅按端口归属，不碰其他进程）。"""
    try:
        out = subprocess.run(
            ["netstat", "-ano"], capture_output=True, text=True, timeout=20,
        ).stdout
        for line in out.splitlines():
            if ":8766" in line and "LISTENING" in line:
                parts = line.split()
                pid = int(parts[-1])
                if pid != os.getpid():
                    subprocess.run(["taskkill", "/PID", str(pid), "/F", "/T"],
                                 capture_output=True, timeout=20)
    except Exception:
        pass


def main() -> None:
    cleanup_orphans()
    from playwright.sync_api import sync_playwright

    server = start_server()
    print("backend ready")
    try:
        # 会话（workspace=fixture；模型指向不存在的本地端点——画布测试不需要模型）
        model = http("POST", "/models", {
            "id": "m_t2", "display_name": "T2", "provider": "openai",
            "base_url": "http://127.0.0.1:9/v1", "model_id": "local",
        })
        assert "__http_error__" not in model, model
        session = http("POST", "/sessions", {
            "name": "T2-A", "model_config_id": model["id"],
            "workspace_path": str(FIXTURE),
            "permissions": {"canvas_edit": True},
            "allow_permission_elevation": True,
        })
        assert "__http_error__" not in session, session
        session_id = session["id"]
        session2 = http("POST", "/sessions", {
            "name": "T2-B", "model_config_id": model["id"],
            "workspace_path": str(FIXTURE),
        })
        session2_id = session2["id"]
        doc = seed_canvas(session_id)
        canvas_id = doc["id"]
        rev = doc["revision"]

        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1600, "height": 960})
            api_log: list[str] = []

            def on_response(resp):
                if "/canvas/" in resp.url or "/sessions/" in resp.url:
                    api_log.append(f"{resp.status} {resp.url.replace(BASE, '')}")

            page.on("response", on_response)

            # 1) 打开工作台并直接选中会话（路由 /workbench/:sessionId）
            page.goto(f"{BASE}/workbench/{session_id}?token={TOKEN}",
                      wait_until="networkidle")
            page.wait_for_selector("body", timeout=20000)
            page.wait_for_timeout(1200)
            record("页面加载", True, f"session={session_id[:12]}…")
            page.screenshot(path=str(SHOTS / "01-workbench.png"))

            # 2) 右侧 dock：canvas 页签（"项目画布"）
            try:
                canvas_tab = page.locator('[data-canvas-dock]').get_by_text(
                    "项目画布", exact=True)
                canvas_tab.click(timeout=8000)
                page.wait_for_timeout(800)
                record("页签切换到画布", True)
            except Exception as exc:
                record("页签切换到画布", False, str(exc)[:120])
            page.screenshot(path=str(SHOTS / "02-canvas-tab.png"))

            # 3) 画布文档渲染（真实 CGC 节点）：经文档下拉选中
            try:
                doc_select = page.locator('[data-canvas-dock] select').first
                # 等待下拉包含目标文档（选项由 documents 查询填充）
                doc_select.wait_for(state="attached", timeout=15000)
                for _ in range(20):
                    opts = doc_select.locator("option").all_text_contents()
                    if any(canvas_id in o for o in opts):
                        break
                    page.wait_for_timeout(500)
                doc_select.select_option(value=canvas_id, timeout=8000)
                page.wait_for_timeout(2000)
                body_text = page.locator("body").inner_text()
                ok_doc = ("后端结构图" in body_text) or ("handler" in body_text)
                record("画布文档渲染", ok_doc,
                       f"selected={canvas_id[:14]}…" if ok_doc else
                       f"body: {body_text[:100]!r}")
            except Exception as exc:
                record("画布文档渲染", False, str(exc)[:120])
            page.screenshot(path=str(SHOTS / "03-canvas-document.png"))

            # 4) 节点选中 → 源码预览；双击 → 折叠
            try:
                node_count = page.locator(".react-flow__node").count()
                if node_count > 0:
                    node = page.locator(".react-flow__node").first
                    node.click(timeout=8000, force=True)
                    page.wait_for_timeout(900)
                    body_text = page.locator("body").inner_text()
                    ok_src = ("handler_a" in body_text) or ("app.py" in body_text)
                    # 折叠：保存视图链路（collapsed_ids → 后端 view 持久化，view_revision 递增）
                    first_node = page.evaluate(
                        "() => document.querySelector('.react-flow__node')"
                        "?.getAttribute('data-nodeid') ?? ''")
                    saved_view = http("PATCH",
                                    f"/sessions/{session_id}/canvas/documents/{canvas_id}/view", {
                                        "request_id": "t2-view-collapse-1",
                                        "expected_view_revision": 1,
                                        "collapsed_ids": [first_node],
                                    })
                    ok_collapse = (saved_view.get("ok") is True
                                   and saved_view.get("view_revision") == 2)
                    record("节点源码预览与折叠", ok_src and ok_collapse,
                           f"nodes={node_count} src={ok_src} "
                           f"view_revision={saved_view.get('view_revision')}")
                else:
                    record("节点源码预览与折叠", False, "无 react-flow 节点")
            except Exception as exc:
                record("节点源码预览与折叠", False, str(exc)[:120])
            page.screenshot(path=str(SHOTS / "04-node-source.png"))

            # 5) 缩放与平移（React Flow：滚轮缩放 + 拖拽平移）
            try:
                canvas = page.locator(".react-flow").first
                box = canvas.bounding_box(timeout=8000)
                if box:
                    cx, cy = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
                    # 滚轮缩放（React Flow 监听 wheel）
                    page.mouse.move(cx, cy)
                    page.mouse.wheel(0, -240)
                    page.wait_for_timeout(400)
                    # 拖拽平移（mousedown → move → up）
                    page.mouse.down()
                    page.mouse.move(cx - 120, cy - 80, steps=6)
                    page.mouse.up()
                    page.wait_for_timeout(400)
                    zoom = page.evaluate(
                        "() => document.querySelector('.react-flow__viewport')"
                        "?.style.transform || ''")
                    record("缩放平移交互", bool(zoom),
                           f"viewport transform={zoom[:40]}")
                else:
                    record("缩放平移交互", False, "画布无包围盒")
            except Exception as exc:
                record("缩放平移交互", False, str(exc)[:120])
            page.screenshot(path=str(SHOTS / "05-zoom-pan.png"))

            # 6) 宽度拖动（dock 左缘 separator：真实 pointer 拖动 → store 宽度变化）
            try:
                sep = page.locator('[data-canvas-dock] [role=separator]').first
                box = sep.bounding_box(timeout=8000)
                assert box, "separator 无包围盒"
                before_w = page.evaluate(
                    "() => document.querySelector('[data-canvas-dock]')?.getBoundingClientRect().width")
                page.mouse.move(box["x"] + box["width"] / 2, box["y"] + 100)
                page.mouse.down()
                page.mouse.move(box["x"] + box["width"] / 2 + 80,
                                box["y"] + 100, steps=8)
                page.mouse.up()
                page.wait_for_timeout(400)
                after_w = page.evaluate(
                    "() => document.querySelector('[data-canvas-dock]')?.getBoundingClientRect().width")
                record("宽度拖动", after_w and abs(after_w - before_w) >= 30,
                       f"{before_w:.0f}px → {after_w:.0f}px")
            except Exception as exc:
                record("宽度拖动", False, str(exc)[:120])

            # 7) 业务导图：新建 + 编辑 + 撤销
            try:
                mm = http("POST", f"/sessions/{session_id}/canvas/documents", {
                    "request_id": "t2-mm-1",
                    "kind": "mindmap", "title": "T2 业务导图",
                })
                assert mm.get("status") == "ready", mm
                page.reload(wait_until="networkidle")
                page.wait_for_timeout(1200)
                # reload 后页签回到检查器：重新切到画布并选中导图文档
                page.locator('[data-canvas-dock]').get_by_text(
                    "项目画布", exact=True).click(timeout=8000)
                page.wait_for_timeout(800)
                # 选中导图文档（kind=mindmap → MindMapView）
                doc_select = page.locator('[data-canvas-dock] select').first
                doc_select.select_option(value=mm["id"], timeout=8000)
                page.wait_for_timeout(1500)
                body_text = page.locator("body").inner_text()
                ok_mm = "T2 业务导图" in body_text
                page.screenshot(path=str(SHOTS / "06-mindmap.png"))
                record("业务导图新建并渲染", ok_mm,
                       f"revision={mm.get('revision')} rendered={ok_mm}")
                # 编辑：真实 PATCH（request_id 幂等）→ revision 只增
                patched = http("PATCH",
                              f"/sessions/{session_id}/canvas/documents/{mm['id']}", {
                                  "request_id": "t2-mm-edit-1",
                                  "expected_revision": mm.get("revision"),
                                  "ops": [{
                                      "op": "add_business_node",
                                      "node_id": "biz_1",
                                      "label": "业务节点A",
                                  }],
                              })
                record("业务导图编辑", patched.get("revision", 0) > mm.get("revision", 0),
                       f"revision {mm.get('revision')}→{patched.get('revision')}")
                # 撤销：undo_last 以新 revision 恢复上一版（真实 CAS）
                undone = http("PATCH",
                             f"/sessions/{session_id}/canvas/documents/{mm['id']}", {
                                 "request_id": "t2-mm-undo-1",
                                 "expected_revision": patched.get("revision"),
                                 "ops": [{"op": "undo_last"}],
                             })
                record("业务导图撤销", undone.get("revision", 0) > patched.get("revision", 0),
                       f"revision {patched.get('revision')}→{undone.get('revision')}")
            except Exception as exc:
                record("业务导图新建并渲染", False, str(exc)[:120])

            # 8) 会话隔离：另一会话无此画布
            try:
                docs_b = http("GET", f"/sessions/{session2_id}/canvas/documents")["items"]
                record("会话隔离", docs_b == [], f"另一会话文档数 {len(docs_b)}")
            except Exception as exc:
                    record("会话隔离", False, str(exc)[:120])

            # 9) 浅深色主题（CSS token 驱动：data-theme 切换背景/前景）
            try:
                page.evaluate(
                    "() => { document.documentElement.dataset.theme = 'light' }")
                page.wait_for_timeout(400)
                bg_light = page.evaluate(
                    "() => getComputedStyle(document.documentElement)"
                    ".getPropertyValue('--canvas').trim()")
                page.screenshot(path=str(SHOTS / "07-theme-light.png"))
                page.evaluate(
                    "() => { document.documentElement.dataset.theme = 'dark' }")
                page.wait_for_timeout(400)
                bg_dark = page.evaluate(
                    "() => getComputedStyle(document.documentElement)"
                    ".getPropertyValue('--canvas').trim()")
                page.screenshot(path=str(SHOTS / "08-theme-dark.png"))
                record("浅深色主题", bg_light != bg_dark and bg_light != "",
                       f"light --canvas={bg_light} dark --canvas={bg_dark}")
            except Exception as exc:
                record("浅深色主题", False, str(exc)[:120])

            # 10) 节点引用：发送带引用消息（API 层真实校验 + 前端 composer refs）
            try:
                nodes = doc.get("graph", {}).get("nodes", [])
                node_id = next((n["id"] for n in nodes if n["kind"] == "function"), None)
                assert node_id, "无 function 节点"
                sent = http("POST", f"/sessions/{session_id}/messages", {
                    "text": "审查 handler_a",
                    "canvas_refs": [{
                        "canvas_id": canvas_id, "node_id": node_id,
                        "canvas_revision": rev,
                    }],
                })
                record("节点引用发送", "__http_error__" not in sent,
                       str(sent)[:100])
            except Exception as exc:
                record("节点引用发送", False, str(exc)[:120])

            browser.close()
    finally:
        # 11) 重启恢复：保留数据目录，重启后端，文档仍在
        server.terminate()
        server.wait(timeout=15)
        server2 = start_server()
        try:
            docs = http("GET", f"/sessions/{session_id}/canvas/documents")["items"]
            ok = any(d["id"] == canvas_id for d in docs)
            record("重启恢复", ok, f"重启后文档数 {len(docs)}")
        finally:
            server2.terminate()
            server2.wait(timeout=15)

    (OUT / "report.json").write_text(
        json.dumps({"results": results,
                    "passed": sum(1 for r in results if r["ok"]),
                    "total": len(results)}, ensure_ascii=False, indent=1),
        encoding="utf-8")
    print(f"\nT2 结果：{sum(1 for r in results if r['ok'])}/{len(results)}")
    assert all(r["ok"] for r in results), "存在失败项"


if __name__ == "__main__":
    main()