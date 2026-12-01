"""H2 收尾：真实运行中的应用后端做一次端到端验收。

用途（一次性验收脚本，不入库）：
1. 读取 /harness/tools 能力矩阵；
2. 新建独立验收会话（真实模型 + 工作区），观察 /harness/index 构建进度；
3. 发一条需要连续两次 read_file 的真实请求；
4. 轮询 execution events / tool-calls，抓 harness_file_read_advice。
"""

import json
import sys
import time
from pathlib import Path

import httpx

PORT = 22606
TOKEN = "rs3WBST-EhNmJdNdPiGkurU4LROVfD9mfhmEvyIXkJE"
BASE = f"http://127.0.0.1:{PORT}"
LOG = Path(r"G:\AgentWorkbench\artifacts\harness\h2\acceptance_live.log")

client = httpx.Client(base_url=BASE, headers={"Authorization": f"Bearer {TOKEN}"}, timeout=120)
lines: list[str] = []


def log(msg: str = "") -> None:
    print(msg)
    lines.append(msg)
    LOG.write_text("\n".join(lines), encoding="utf-8")


def section(title: str) -> None:
    log("")
    log("=" * 70)
    log(title)
    log("=" * 70)


section("1. 能力矩阵 /harness/tools")
tools = client.get("/harness/tools").json()
log("counts=" + json.dumps(tools["counts"], ensure_ascii=False))
log("sources=" + json.dumps(tools["sources"], ensure_ascii=False)[:600])
non_exec = [t["name"] for t in tools["items"] if not t.get("executable")]
log(f"registered={len(tools['items'])} non_executable_items={non_exec}")

section("2. 新建验收会话")
sessions = client.get("/sessions").json()["items"]
pre_idx = client.get(f"/harness/index/{sessions[0]['id']}").json()
log("既有会话索引快照: " + json.dumps(pre_idx, ensure_ascii=False)[:500])

payload = {
    "name": "H2-验收-索引与读取提示",
    "model_config_id": "model_07308f2a5c11b540",
    "workspace_path": r"G:\AgentWorkbench",
    "system_prompt": "你是一个用于验收的助手，请严格按用户指令调用工具，不要编造工具结果。",
    "permissions": {"read": True, "write": False, "terminal": False, "dangerous": False},
    "memory_enabled": False,
}
resp = client.post("/sessions", json=payload)
log(f"POST /sessions -> {resp.status_code}")
session = resp.json()
sid = session["id"]
log(f"session_id={sid} workspace={session.get('workspace_path')} perms={session.get('permissions')}")

section("3. 索引构建进度")
phases: list[str] = []
deadline = time.time() + 90
last_key = None
while time.time() < deadline:
    st = client.get(f"/harness/index/{sid}").json()
    build = st.get("build") or {}
    idx = st.get("index") or {}
    key = (build.get("phase"), build.get("scanned"), build.get("total"), idx.get("files"))
    if key != last_key:
        last_key = key
        phases.append(key)
        log(f"  phase={build.get('phase')} scanned={build.get('scanned')}/{build.get('total')} "
            f"files={idx.get('files')} symbols={idx.get('symbols')} parser={idx.get('parser')} "
            f"fts5={idx.get('fts5')}")
    if build.get("phase") in ("ready", "failed") and idx.get("files"):
        break
    time.sleep(1.0)
final_idx = client.get(f"/harness/index/{sid}").json()
log("最终: " + json.dumps(final_idx, ensure_ascii=False)[:700])

section("4. 真实模型调用（两次 read_file）")
prompt = (
    "请严格执行两步：第一步用 read_file 读取 README.md 的前 20 行；"
    "第二步再用 read_file 读取同一个 README.md 的前 20 行（不要修改任何文件）；"
    "最后用一句话告诉我这个文件的第一行内容是什么。"
)
r = client.post(f"/sessions/{sid}/messages", json={"text": prompt})
log(f"POST messages -> {r.status_code} {r.text[:200]}")

section("5. 事件与工具调用")
start = time.time()
advices: list[dict] = []
seen_ids: set[str] = set()
last_status = None
while time.time() - start < 240:
    info = client.get(f"/sessions/{sid}").json()
    status = (info.get("status"), info.get("connection_state"))
    if status != last_status:
        last_status = status
        log(f"[{int(time.time() - start)}s] session status={status}")
    ev = client.get(f"/sessions/{sid}/events", params={"limit": 500}).json()
    ev = ev["items"] if isinstance(ev, dict) else ev
    for e in ev:
        if e.get("id") in seen_ids:
            continue
        seen_ids.add(e.get("id"))
        kind = e.get("kind")
        if kind in ("harness_file_read_advice", "harness_index_started", "harness_index_progress",
                    "harness_index_completed", "harness_index_failed", "tool_started", "tool_finished",
                    "tool_call", "turn_started", "turn_finished", "message", "error", "tool_error"):
            log(f"  event {kind}: {json.dumps(e.get('payload'), ensure_ascii=False)[:400]}")
        if kind == "harness_file_read_advice":
            advices.append(e.get("payload") or {})
    calls = client.get(f"/sessions/{sid}/tool-calls").json()
    calls = calls["items"] if isinstance(calls, dict) else calls
    if len([c for c in calls if c.get("tool_name") == "read_file"]) >= 2 and advices:
        break
    if status[0] in ("idle", "done", "error", "failed") and advices and time.time() - start > 10:
        break
    time.sleep(2.0)

calls = client.get(f"/sessions/{sid}/tool-calls").json()
calls = calls["items"] if isinstance(calls, dict) else calls
log("")
log(f"tool_calls={len(calls)}")
for c in calls:
    log(f"  {c.get('tool_name')} status={c.get('status')} args={json.dumps(c.get('args'), ensure_ascii=False)[:150]}")
log("")
log(f"read_advice events={len(advices)}")
for a in advices:
    log("  " + json.dumps(a, ensure_ascii=False)[:600])

msgs = client.get(f"/sessions/{sid}/messages").json()
msgs = msgs["items"] if isinstance(msgs, dict) else msgs
log("")
log(f"messages={len(msgs)}")
for m in msgs[-4:]:
    text = (m.get("text") or m.get("content") or "")[:300]
    log(f"  {m.get('role')}: {text}")

section("6. 收尾索引快照")
log(json.dumps(client.get(f"/harness/index/{sid}").json(), ensure_ascii=False)[:800])
log("")
log(f"SESSION_ID={sid}")
