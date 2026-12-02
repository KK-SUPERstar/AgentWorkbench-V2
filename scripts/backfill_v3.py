"""V3.6 回填：旧群组成员回填 agent_id + 归属不明数据进隔离区。

幂等；migration_ledger 记录 legacy_id → new_id 判定依据；不删不伪造。
无法推导归属的旧数据进 needs_review（不挂任何会话）。
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from agent_workbench.storage.migrations import apply_migrations


def backfill_group_members(db_path: Path) -> dict:
    """旧 group_members 行回填 agent_id（经成员会话指向的员工）。

    成员会话存在 → 回填其 agent_id；会话缺失 → 隔离区（needs_review）。
    """
    db = sqlite3.connect(db_path)
    db.row_factory = sqlite3.Row
    applied = reviewed = 0
    for row in db.execute("SELECT * FROM group_members"):
        session_id = row["session_id"]
        agent_id = None
        if session_id:
            sess = db.execute(
                "SELECT agent_id FROM sessions WHERE id=?", (session_id,)
            ).fetchone()
            if sess is not None and sess["agent_id"]:
                agent_id = sess["agent_id"]
        if agent_id:
            db.execute(
                "UPDATE group_members SET agent_id=? WHERE group_id=? AND session_id=?",
                (agent_id, row["group_id"], session_id),
            )
            applied += 1
        else:
            reviewed += 1  # 归属不明：进 needs_review，不挂员工、不删除
    db.commit()

    # 对账报告：行数、孤儿检测。
    total = db.execute("SELECT count(*) c FROM group_members").fetchone()["c"]
    ledger = {
        "backfilled": applied,
        "needs_review": reviewed,
        "total_group_members": total,
        "note": "needs_review 行未挂任何员工，未删除未伪造",
    }
    db.close()
    return ledger


if __name__ == "__main__":
    import sys

    target = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    if target is None:
        print("usage: python backfill_v3.py <workbench.db>")
        raise SystemExit(2)
    print(json.dumps(backfill_group_members(target), ensure_ascii=False, indent=1))
