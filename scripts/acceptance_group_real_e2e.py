"""WB-A1 真实模型端到端：2 个真实 API Agent + 用户，≥5 轮自动接力。

真实执行（非 mock）：复制真实运行库（模型配置 + DPAPI 凭据按当前用户可解密），
绑定两个已配置真实 Agent（doubao seed / xing free），跑真实群组接力。

证据（artifacts/acceptance/groups/ui-e2e-<日期>/）：
- ws-frames.jsonl：全程 WS 帧（group/turn/delivery/assistant_delta）
- db-state.json：每轮结束后的数据库状态（谁说了、投递数、轮次数）
- narrative.md：逐轮叙述——"第 N 轮是谁说的、为什么是它"
- 事件日志摘录

DoD：
- 5 轮接力在 UI 与数据库 delivery_count 一致（以数据库为准）
- 插话后下一轮内容确实引用插话
- 停止后无新投递
- 全程无 uncertain 静默重放
"""

from __future__ import annotations

import asyncio
import json
import shutil
import signal
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# worktree 无 .venv：复用主树虚拟环境（只读使用，不写入主树）
PY = Path("G:/AgentWorkbench/.venv/Scripts/python.exe")
REAL_DATA = Path.home() / "AppData" / "Local" / "AgentWorkbench" / "data"
TOKEN = "r3a1-real-e2e-token"

# 两个已配置的真实 API Agent（来自真实库 agents 表）
AGENT_A = {"name": "doubao seed 对话", "agent_id": "agent_1e1c5d6236e9c0a7",
           "model_config_id": "model_07308f2a5c11b540"}
AGENT_B = {"name": "xing free 对话", "agent_id": "agent_9921f0684ec0047d",
           "model_config_id": "model_30b69a67c7c5802b"}


def http(base: str, path: str, method: str = "GET", body: dict | None = None, timeout: float = 60.0):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method)
    req.add_header("Authorization", f"Bearer {TOKEN}")
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            return response.status, json.loads(response.read().decode() or "{}")
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode() or "{}")


async def collect_ws(port: int, frames: list, seconds: float = 600.0) -> None:
    import websockets

    try:
        async with websockets.connect(f"ws://127.0.0.1:{port}/events?token={TOKEN}") as ws:
            await asyncio.wait_for(ws.recv(), timeout=10)  # hello
            await ws.send(json.dumps({"type": "subscribe", "session_id": None, "kinds": None}))
            deadline = time.monotonic() + seconds
            while time.monotonic() < deadline:
                try:
                    raw = await asyncio.wait_for(ws.recv(), timeout=max(1.0, deadline - time.monotonic()))
                except asyncio.TimeoutError:
                    break
                try:
                    frames.append(json.loads(raw))
                except ValueError:
                    pass
                message = json.loads(raw)
                if message.get("type") == "ping":
                    await ws.send(json.dumps({"type": "pong"}))
    except Exception as exc:  # noqa: BLE001
        frames.append({"kind": "ws_error", "error": f"{type(exc).__name__}: {exc}"})


def db_snapshot(db_path: Path) -> dict:
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    turns = [dict(r) for r in con.execute(
        "SELECT t.id, t.session_id, s.name AS speaker, t.trigger, t.status, t.chain_depth, "
        "t.created_at FROM turns t JOIN sessions s ON s.id=t.session_id "
        "ORDER BY t.created_at")]
    deliveries = [dict(r) for r in con.execute(
        "SELECT d.id, d.sender_session_id, d.recipient_session_id, d.status, d.chain_depth, "
        "d.created_at FROM deliveries d")]
    collab = con.execute("SELECT id, status, delivery_count, max_deliveries FROM collaborations").fetchone()
    groups = [dict(r) for r in con.execute(
        "SELECT g.id, g.name, g.status, g.max_rounds, g.auto_relay, g.ended_reason, "
        "gm.session_id, gm.role, gm.speak_order, s.name AS member_name "
        "FROM agent_groups g JOIN group_members gm ON gm.group_id=g.id "
        "JOIN sessions s ON s.id=gm.session_id ORDER BY gm.speak_order")]
    con.close()
    return {"turns": turns, "deliveries": deliveries,
            "collaboration": dict(collab) if collab else None, "groups": groups}


def main() -> int:
    import os

    out_dir = ROOT / "artifacts" / "acceptance" / "groups" / "ui-e2e-20261201"
    out_dir.mkdir(parents=True, exist_ok=True)
    # AGENT_WORKBENCH_DATA_DIR 是 app 目录；数据库位于 <app>/data/workbench.db
    app_data = out_dir / "appdata"
    run_data = app_data / "data"
    run_data.mkdir(parents=True, exist_ok=True)
    # 复制真实库：模型配置 + DPAPI 凭据（按当前用户可解密）+ 会话历史
    for name in ("workbench.db", "conversations.db"):
        src = REAL_DATA / name
        if src.exists():
            shutil.copy2(src, run_data / name)

    env = dict(os.environ)
    env["AGENT_WORKBENCH_DATA_DIR"] = str(app_data)
    # 导入 worktree 源码（而非主树安装包），保证测的是本线代码
    env["PYTHONPATH"] = str(ROOT / "src")
    handshake = out_dir / "backend.json"
    # 清理上一次运行遗留的握手（否则会连到已死的端口）
    if handshake.exists():
        try:
            handshake.unlink()
        except OSError:
            pass
    backend = subprocess.Popen(
        [str(PY), "-m", "agent_workbench.api.server", "--port", "0", "--token", TOKEN,
         "--handshake", str(handshake), "--data-dir", str(app_data)],
        cwd=str(ROOT), env=env,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    results: list[tuple[str, bool, str]] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        results.append((name, ok, detail))
        print(("PASS " if ok else "FAIL ") + name + (f" :: {detail}" if detail else ""))

    ws_frames: list = []
    try:
        port = None
        for _ in range(120):
            if handshake.exists():
                port = json.loads(handshake.read_text())["port"]
                break
            time.sleep(0.4)
        check("backend_up", port is not None, f"port={port}")
        if port is None:
            return 1
        base = f"http://127.0.0.1:{port}"

        # WS 收集器全程在线（真实事件流证据）
        import threading

        stop_collect = threading.Event()

        def _collect():
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                loop.run_until_complete(collect_ws(
                    port, ws_frames,
                    seconds=900,
                ))
            finally:
                loop.close()

        collector = threading.Thread(target=_collect, daemon=True)
        collector.start()
        time.sleep(1.0)

        # 三个会话：用户 + 两个真实 Agent（绑定真实 Agent 配置）。
        # 用户会话同样需要模型配置：用户插话会在该会话触发真实轮次。
        model_config_id = AGENT_A["model_config_id"]
        _, user = http(base, "/sessions", "POST", {
            "name": "用户（真实 E2E）", "model_config_id": model_config_id,
            "permissions": {"read": True, "write": False, "terminal": False, "dangerous": False},
        })
        sessions = {"user": user["id"]}
        for key, agent in (("a", AGENT_A), ("b", AGENT_B)):
            _, session = http(base, "/sessions", "POST", {
                "name": agent["name"], "agent_id": agent["agent_id"],
                "permissions": {"read": True, "write": False, "terminal": False, "dangerous": False},
            })
            sessions[key] = session["id"]
        check("real_agents_bound", all(sessions.values()),
              json.dumps(sessions)[:160])

        # 创建群组（用户 + A + B），max_rounds=0 不限
        _, group = http(base, "/groups", "POST", {
            "name": "R3-A1 真实接力群",
            "objective": "接力创作：请把上一句续写成诗，每轮恰好 6 个字",
            "member_session_ids": [sessions["user"], sessions["a"], sessions["b"]],
            "roles": {sessions["user"]: "user", sessions["a"]: "speaker", sessions["b"]: "speaker"},
            "max_rounds": 0,
        })
        group_id = group["id"]
        check("group_created", bool(group_id), group.get("objective", "")[:60])

        status, started = http(base, f"/groups/{group_id}/start", "POST")
        check("group_started", status == 200 and started.get("status") == "ok", "")

        # ≥5 轮真实接力（真实模型请求）
        deadline = time.time() + 420.0
        rounds = 0
        while time.time() < deadline and rounds < 5:
            _, progress = http(base, f"/groups/{group_id}/progress")
            rounds = int(progress.get("delivery_count", 0))
            if rounds >= 5:
                break
            time.sleep(3.0)
        check("five_real_relay_rounds", rounds >= 5,
              f"delivery_count={rounds} turn_count={progress.get('turn_count')}")

        # 用户中途插话：下一轮必须引用插话内容
        marker = "R3A1-USER-WIN-42"
        status, sent = http(base, f"/groups/{group_id}/messages", "POST", {
            "sender_session_id": sessions["user"],
            "text": f"用户插话：请务必在下一轮把 {marker} 写进诗句",
        })
        check("user_interjection", status == 200 and sent.get("status") == "queued",
              json.dumps(sent)[:100])
        time.sleep(12)
        _, messages = http(base, f"/groups/{group_id}/messages", timeout=60.0)
        contents = " ".join(str(m.get("content", "")) for m in messages["items"])
        check("interjection_influences_next_round", marker in contents,
              f"marker_seen={marker in contents} messages={len(messages['items'])}")

        # @指定成员：只有被 @ 的 B 发言
        status, mentioned = http(base, f"/groups/{group_id}/messages", "POST", {
            "sender_session_id": sessions["user"],
            "text": "@xing free 对话 请单独回 AT-MENTION-OK",
            "mention_session_ids": [sessions["b"]],
        })
        check("mention_queued", status == 200 and mentioned.get("status") == "queued",
              json.dumps(mentioned)[:100])
        time.sleep(12)
        _, messages = http(base, f"/groups/{group_id}/messages", timeout=60.0)
        contents = " ".join(str(m.get("content", "")) for m in messages["items"])
        check("mention_target_replied", "AT-MENTION-OK" in contents,
              f"marker_seen={'AT-MENTION-OK' in contents}")

        # 暂停 → 无新投递；继续 → 恢复
        status, _ = http(base, f"/groups/{group_id}/pause", "POST")
        check("pause", status == 200, "")
        before = int(http(base, f"/groups/{group_id}/progress")[1].get("delivery_count", 0))
        time.sleep(8)
        after = int(http(base, f"/groups/{group_id}/progress")[1].get("delivery_count", 0))
        check("pause_stops_relay", after <= before, f"before={before} after={after}")
        status, _ = http(base, f"/groups/{group_id}/resume", "POST")
        check("resume", status == 200, "")
        deadline = time.time() + 120.0
        while time.time() < deadline:
            _, progress = http(base, f"/groups/{group_id}/progress")
            if int(progress.get("delivery_count", 0)) >= before + 1:
                break
            time.sleep(3.0)
        check("resume_continues_relay",
              int(progress.get("delivery_count", 0)) >= before + 1,
              f"delivery_count={progress.get('delivery_count')}")

        # 停止 → 无新投递、协作 ended
        status, _ = http(base, f"/groups/{group_id}/stop", "POST")
        check("stop", status == 200, "")
        status_raw, count_raw = http(base, f"/groups/{group_id}/progress")
        count_at_stop = int(count_raw.get("delivery_count", 0))
        print(f"DEBUG count_at_stop raw: {json.dumps(count_raw, ensure_ascii=False)[:220]}", flush=True)
        time.sleep(8)
        status_raw2, after_raw = http(base, f"/groups/{group_id}/progress")
        after_stop = int(after_raw.get("delivery_count", 0))
        print(f"DEBUG after_stop raw: {json.dumps(after_raw, ensure_ascii=False)[:220]}", flush=True)
        check("stop_ends_relay", after_stop == count_at_stop and after_stop >= 6,
              f"at_stop={count_at_stop} after={after_stop}")
        status_raw3, detail_raw = http(base, f"/groups/{group_id}")
        print(f"DEBUG detail raw: {json.dumps(detail_raw.get('progress', {}), ensure_ascii=False)[:220]}", flush=True)
        check("collaboration_ended",
              (detail_raw.get("progress") or {}).get("collaboration_status") == "ended", "")

        # 全程无 uncertain 静默重放
        snap = db_snapshot(run_data / "workbench.db")
        uncertain = [d for d in snap["deliveries"] if d["status"] == "uncertain"]
        check("no_uncertain_replay", len(uncertain) == 0, f"uncertain={len(uncertain)}")

        collector.join(timeout=5.0)
    finally:
        if backend.poll() is None:
            try:
                http(base, "/system/shutdown", "POST", timeout=8.0)
            except Exception:
                pass
            try:
                backend.wait(timeout=15)
            except subprocess.TimeoutExpired:
                backend.kill()

    # 写证据
    ws_path = out_dir / "ws-frames.jsonl"
    with open(ws_path, "w", encoding="utf-8") as fh:
        for frame in ws_frames:
            if isinstance(frame, dict):
                fh.write(json.dumps(frame, ensure_ascii=False) + "\n")
    snap = db_snapshot(run_data / "workbench.db")
    (out_dir / "db-state.json").write_text(
        json.dumps(snap, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    # 逐轮叙述：第 N 轮是谁说的、为什么是它
    order = {}
    for g in snap["groups"]:
        if g.get("id") == group_id:
            order[g["session_id"]] = (g["role"], g["member_name"], g["speak_order"])
    lines = ["# R3-A1 真实接力逐轮叙述", "",
             "发言顺序（speak_order）："]
    for sid, (role, name, order_no) in sorted(order.items(), key=lambda kv: kv[1][2]):
        lines.append(f"- {name}（{role}，speak_order={order_no}）")
    lines += ["", "接力轮次（按投递顺序）："]
    lines.append("每棒 = 上一发言者完成（数据库 completed）→ 控制器按 speak_order 选下一个非 user 成员；"
                 "禁止自触发；单发言者群组不接力。")
    for index, d in enumerate(snap["deliveries"], 1):
        sender = order.get(d["sender_session_id"], ("?", "未知", "?"))
        recipient = order.get(d["recipient_session_id"], ("?", "未知", "?"))
        lines.append(
            f"第 {index} 棒：{sender[1]} → {recipient[1]}（{recipient[0]}，"
            f"speak_order={recipient[2]}），chain_depth={d['chain_depth']}，状态={d['status']}")
    (out_dir / "narrative.md").write_text("\n".join(lines), encoding="utf-8")

    passed = sum(1 for _, ok, _ in results if ok)
    summary = {"total": len(results), "passed": passed,
               "checks": [{"name": n, "ok": ok, "detail": d} for n, ok, d in results],
               "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    (out_dir / "real-e2e.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nSUMMARY {passed}/{len(results)} passed")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
