"""在临时数据目录里造一个"正在接力"的演示群组，供 Release 截图取真实渲染。

只写临时库（AGENT_WORKBENCH_DATA_DIR 指向的 appdata），不碰真实库：
- agent_groups：active、round_no=1、verdict=rejected + 原因
- group_members：user + A + B
- conversations(type=group) + conversation_messages：
  user 消息、A/B 输出、kind=round / retry / verdict 系统消息
- collaborations：running，delivery_count=3

用法：
    python scripts/seed_group_demo.py <appdata_dir>
"""

from __future__ import annotations

import json
import shutil
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REAL_DATA = Path.home() / "AppData" / "Local" / "AgentWorkbench" / "data"
GROUP_ID = "grp_demo_round_verdict"
COLLAB_ID = "collab_demo_round_verdict"
CONV_ID = "group:grp_demo_round_verdict"


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def main(appdata: Path) -> int:
    data = appdata / "data"
    data.mkdir(parents=True, exist_ok=True)
    for name in ("workbench.db", "conversations.db"):
        src = REAL_DATA / name
        if src.exists() and not (data / name).exists():
            shutil.copy2(src, data / name)
    db = sqlite3.connect(data / "workbench.db")
    try:
        sessions = [
            row[0] for row in db.execute(
                "SELECT id FROM sessions WHERE archived=0 ORDER BY created_at LIMIT 3"
            ).fetchall()
        ]
        if len(sessions) < 3:
            print(f"need 3 sessions, got {len(sessions)}")
            return 1
        user, a, b = sessions
        stamp = now()
        # 隔离：其余群组归档、清空待执行投递，避免启动恢复把真实 Agent 拉起来。
        db.execute("UPDATE agent_groups SET status='archived', auto_relay=0 WHERE id<>?", (GROUP_ID,))
        db.execute("UPDATE sessions SET status='idle'")
        db.execute("DELETE FROM deliveries WHERE status IN ('queued','running')")
        db.execute("DELETE FROM agent_groups WHERE id=?", (GROUP_ID,))
        db.execute("DELETE FROM group_members WHERE group_id=?", (GROUP_ID,))
        db.execute("DELETE FROM deliveries WHERE collaboration_id=?", (COLLAB_ID,))
        db.execute("DELETE FROM collaborations WHERE id=?", (COLLAB_ID,))
        db.execute("DELETE FROM conversations WHERE id=?", (CONV_ID,))
        db.execute("DELETE FROM conversation_messages WHERE conversation_id=?", (CONV_ID,))
        db.execute(
            "INSERT INTO collaborations(id, mode, direction, status, initiator_session_id,"
            " partner_session_id, task_id, delivery_count, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (COLLAB_ID, "relay", "one_way", "running", user, a, None, 3, stamp, stamp),
        )
        db.execute(
            "INSERT INTO agent_groups(id, name, objective, status, workspace_path, speak_policy,"
            " max_rounds, auto_relay, collaboration_id, task_id, ended_reason, created_at,"
            " updated_at, round_no, verdict, verdict_reason, retry_limit, retry_count)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (GROUP_ID, "接力验收演示群",
             "A 写机制要点，B 复核是否覆盖'人工触发/自动接力/持续循环'",
             "active", None, "round_robin", 0, 0, COLLAB_ID, None, None, stamp, stamp,
             1, "rejected", "缺少'持续循环'的说明", 2, 1),
        )
        for order, (sid, role) in enumerate(((user, "user"), (a, "speaker"), (b, "speaker"))):
            db.execute(
                "INSERT INTO group_members(group_id, session_id, role, speak_order, joined_at)"
                " VALUES (?,?,?,?,?)",
                (GROUP_ID, sid, role, order, stamp),
            )
        db.execute(
            "INSERT INTO conversations(id, type, ref_id, title, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?)",
            (CONV_ID, "group", GROUP_ID, "接力验收演示群", stamp, stamp),
        )
        rows = [
            (user, "user", "group", {"mentions": [a]}),
            (a, "agent", "group", {"relay": True}),
            ("system", "system", "round", {"kind": "round", "round": 1}),
            (b, "agent", "group", {"relay": True}),
            ("system", "system", "verdict", {"kind": "verdict", "round": 1}),
            ("system", "system", "retry", {"kind": "retry", "round": 1}),
        ]
        texts = [
            "开始接力：把群组机制的三个要点讲清楚",
            "A：1) 人工触发一次即可启动；2) 每棒完成自动交给下一位。",
            "第 1 轮开始",
            "B：复核结论——只讲到两点，缺'持续循环'，本轮驳回。",
            "验收驳回：缺少'持续循环'的说明",
            "B 本轮执行失败，第 1/2 次重试",
        ]
        for seq, ((sid, stype, _, meta), text) in enumerate(zip(rows, texts), start=1):
            db.execute(
                "INSERT INTO conversation_messages(id, conversation_id, sequence, sender_id,"
                " sender_type, content, status, metadata_json, created_at)"
                " VALUES (?,?,?,?,?,?,?,?,?)",
                (f"cmsg_demo_{seq}", CONV_ID, seq, sid, stype, text, "completed",
                 json.dumps(meta, ensure_ascii=False), stamp),
            )
        db.commit()
        print(f"seeded group={GROUP_ID} sessions={[user, a, b]}")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))

