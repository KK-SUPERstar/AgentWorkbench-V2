"""G1-G5 群组验收：真实模型 + 真实 HTTP + 真实 SQLite。

覆盖本轮新增语义（不是旧接力基线）：

1. 人工触发一次（POST /groups/{id}/start）后自动接力推进；
2. 轮次在"末位 → 首位"回绕时自增，并写入 ``kind=round`` 系统消息；
3. 末位成员通过 ``report_verdict`` 提交验收；accepted 立即终止整组，
   之后不再产生新投递；
4. 执行中人工插话走 safe 队列（``queued_interjection``），不新开执行链；
5. 停止群组后不再有投递。

证据目录：artifacts/acceptance/groups/verdict-e2e-<ts>/
- progress.jsonl：逐次轮询到的 progress（轮次/验收/排队插话）
- db-state.json：结束时 agent_groups / deliveries / messages 的真实行
- narrative.md：逐条检查项与结论

用法：
    .\.venv\Scripts\python.exe scripts\acceptance_group_verdict_e2e.py
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = Path("G:/AgentWorkbench/.venv/Scripts/python.exe")
REAL_DATA = Path.home() / "AppData" / "Local" / "AgentWorkbench" / "data"
TOKEN = "g-verdict-e2e-token"

AGENT_A = {"name": "doubao seed 对话", "agent_id": "agent_1e1c5d6236e9c0a7",
           "model_config_id": "model_07308f2a5c11b540"}
AGENT_B = {"name": "xing free 对话", "agent_id": "agent_9921f0684ec0047d",
           "model_config_id": "model_30b69a67c7c5802b"}


def http(base: str, path: str, method: str = "GET", body: dict | None = None, timeout: float = 90.0):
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


def db_rows(db_path: Path, group_id: str) -> dict:
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        group = conn.execute(
            "SELECT id, status, ended_reason, round_no, verdict, verdict_reason,"
            " retry_limit, retry_count, auto_relay, collaboration_id"
            " FROM agent_groups WHERE id=?", (group_id,),
        ).fetchone()
        collab_id = group["collaboration_id"] if group else None
        deliveries = conn.execute(
            "SELECT id, sender_session_id, recipient_session_id, status, causation_id"
            " FROM deliveries WHERE collaboration_id=? ORDER BY created_at", (collab_id,),
        ).fetchall()
        conversations = conn.execute(
            "SELECT id FROM conversations WHERE type='group' AND ref_id=?",
            (group_id,),
        ).fetchone()
        messages = []
        if conversations:
            messages = conn.execute(
                "SELECT sender_type, content, metadata_json FROM conversation_messages"
                " WHERE conversation_id=? ORDER BY sequence", (conversations["id"],),
            ).fetchall()
        return {
            "group": dict(group) if group else None,
            "deliveries": [dict(row) for row in deliveries],
            "messages": [
                {
                    "sender_type": row["sender_type"],
                    "content": row["content"],
                    "metadata": json.loads(row["metadata_json"] or "{}"),
                }
                for row in messages
            ],
        }
    finally:
        conn.close()


def main() -> int:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir = ROOT / "artifacts" / "acceptance" / "groups" / f"verdict-e2e-{stamp}"
    out_dir.mkdir(parents=True, exist_ok=True)
    app_data = out_dir / "appdata"
    run_data = app_data / "data"
    run_data.mkdir(parents=True, exist_ok=True)
    for name in ("workbench.db", "conversations.db"):
        src = REAL_DATA / name
        if src.exists():
            shutil.copy2(src, run_data / name)
    db_path = run_data / "workbench.db"

    env = dict(os.environ)
    env["AGENT_WORKBENCH_DATA_DIR"] = str(app_data)
    env["PYTHONPATH"] = str(ROOT / "src")
    handshake = out_dir / "backend.json"
    if handshake.exists():
        handshake.unlink()
    backend = subprocess.Popen(
        [str(PY), "-m", "agent_workbench.api.server", "--port", "0", "--token", TOKEN,
         "--handshake", str(handshake), "--data-dir", str(app_data)],
        cwd=str(ROOT), env=env,
        stdout=(out_dir / "backend.log").open("wb"), stderr=subprocess.STDOUT,
    )

    results: list[tuple[str, bool, str]] = []
    progress_log: list[dict] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        results.append((name, ok, detail))
        print(("PASS " if ok else "FAIL ") + name + (f" :: {detail}" if detail else ""))

    try:
        port = None
        for _ in range(180):
            if handshake.exists():
                try:
                    port = json.loads(handshake.read_text())["port"]
                    break
                except (json.JSONDecodeError, KeyError):
                    pass
            time.sleep(0.4)
        check("backend_up", port is not None, f"port={port}")
        if port is None:
            return 1
        base = f"http://127.0.0.1:{port}"

        _, user = http(base, "/sessions", "POST", {
            "name": "用户（G 验收）", "model_config_id": AGENT_A["model_config_id"],
            "permissions": {"read": True, "write": False, "terminal": False, "dangerous": False},
        })
        sessions = {"user": user["id"]}
        for key, agent in (("a", AGENT_A), ("b", AGENT_B)):
            _, session = http(base, "/sessions", "POST", {
                "name": agent["name"], "agent_id": agent["agent_id"],
                "permissions": {"read": True, "write": False, "terminal": False, "dangerous": False},
            })
            sessions[key] = session["id"]
        check("real_agents_bound", all(sessions.values()), json.dumps(sessions))

        _, group = http(base, "/groups", "POST", {
            "name": "G1-G5 验收群",
            "objective": (
                "两棒任务：A 用一句话写出群组机制的三个要点；"
                "B 复核 A 的输出是否覆盖'人工触发、自动接力、持续循环'三点，"
                "覆盖则调用 report_verdict(accepted=true) 判定通过，否则驳回并说明缺哪一点。"
            ),
            "member_session_ids": [sessions["user"], sessions["a"], sessions["b"]],
            "roles": {sessions["user"]: "user", sessions["a"]: "speaker", sessions["b"]: "speaker"},
            "max_rounds": 0,
        })
        group_id = group.get("id", "")
        check("group_created", bool(group_id), group_id)

        status, started = http(base, f"/groups/{group_id}/start", "POST")
        check("manual_start", status == 200 and started.get("status") == "ok", str(started))

        # 执行中插话：A 正在跑时发 safe 消息，必须入队而不是新开链。
        interjection_status = ""
        interjection_deadline = time.time() + 90
        while time.time() < interjection_deadline:
            _, sent = http(base, f"/groups/{group_id}/messages", "POST", {
                "sender_session_id": sessions["user"],
                "text": "补充要求：请在结论里点名'手动触发一次即可启动'。",
                "mode": "safe",
            })
            interjection_status = sent.get("status", "")
            if interjection_status == "queued_interjection":
                break
            if interjection_status in ("queued", "denied", "error"):
                time.sleep(2.0)
                continue
            time.sleep(1.0)
        check(
            "interjection_queued_while_running",
            interjection_status == "queued_interjection",
            f"status={interjection_status}",
        )

        deadline = time.time() + 300
        final = {}
        while time.time() < deadline:
            _, progress = http(base, f"/groups/{group_id}/progress")
            progress_log.append({
                "t": round(time.time(), 1),
                "round_no": progress.get("round_no"),
                "delivery_count": progress.get("delivery_count"),
                "turn_count": progress.get("turn_count"),
                "verdict": progress.get("verdict"),
                "pending_interjections": progress.get("pending_interjections"),
                "status": progress.get("status"),
                "ended_reason": progress.get("ended_reason"),
            })
            final = progress
            if progress.get("status") in ("stopped", "ended"):
                break
            time.sleep(3.0)

        (out_dir / "progress.jsonl").write_text(
            "\n".join(json.dumps(item) for item in progress_log), encoding="utf-8"
        )

        state = db_rows(db_path, group_id)
        (out_dir / "db-state.json").write_text(
            json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        group_row = state["group"] or {}
        check("relay_happened", int(final.get("delivery_count") or 0) >= 1,
              f"delivery_count={final.get('delivery_count')}")
        check(
            "round_or_verdict_recorded",
            bool(group_row.get("verdict")) or int(group_row.get("round_no") or 0) >= 1,
            f"round_no={group_row.get('round_no')} verdict={group_row.get('verdict')}",
        )

        verdict = group_row.get("verdict")
        if verdict == "accepted":
            check("accepted_ends_group", group_row.get("status") == "ended",
                  f"status={group_row.get('status')} reason={group_row.get('ended_reason')}")
            before = len(state["deliveries"])
            time.sleep(12.0)
            after_state = db_rows(db_path, group_id)
            check("no_delivery_after_accept",
                  len(after_state["deliveries"]) == before,
                  f"{before} -> {len(after_state['deliveries'])}")
            kinds = [m["metadata"].get("kind") for m in after_state["messages"]]
            check("verdict_message_rendered", "verdict" in kinds, f"kinds={kinds}")
        else:
            # 真实模型可能持续循环/驳回：只要没静默停摆就算接力语义成立，
            # 但必须显式记录"本轮没验到 accepted 终止"。
            check("accepted_path_not_observed", False,
                  f"verdict={verdict} status={group_row.get('status')}")

        http(base, f"/groups/{group_id}/stop", "POST", {"reason": "验收结束"})
        after_stop = db_rows(db_path, group_id)
        time.sleep(8.0)
        later = db_rows(db_path, group_id)
        check(
            "no_delivery_after_stop",
            len(later["deliveries"]) == len(after_stop["deliveries"]),
            f"{len(after_stop['deliveries'])} -> {len(later['deliveries'])}",
        )
    finally:
        backend.terminate()
        try:
            backend.wait(timeout=15)
        except subprocess.TimeoutExpired:
            backend.kill()

    passed = sum(1 for _, ok, _ in results if ok)
    lines = [f"# 群组 G1-G5 真实端到端验收（{stamp}）", ""]
    lines += [f"- {'PASS' if ok else 'FAIL'} `{name}` {detail}" for name, ok, detail in results]
    lines += ["", f"结论：{passed}/{len(results)} 项通过", ""]
    (out_dir / "narrative.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"\n{passed}/{len(results)} passed -> {out_dir}")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
