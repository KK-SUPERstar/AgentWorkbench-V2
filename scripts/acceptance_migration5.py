"""Apply and verify Migration 5 on a copy first, then the real local database."""

from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REAL = Path.home() / "AppData" / "Local" / "AgentWorkbench" / "data" / "workbench.db"
BACKUP = ROOT / ".acceptance" / "workbench_pre_migration5.db"
TRIAL = ROOT / ".acceptance" / "migration5_trial.db"
HISTORICAL_SRC = ROOT / ".acceptance" / "p0_kill" / "state" / "data" / "workbench.db"
HISTORICAL = ROOT / ".acceptance" / "migration5_historical.db"
OUT = ROOT / "artifacts" / "acceptance" / "migration5.json"

TABLES = [
    "sessions", "model_configs", "tasks", "task_sessions", "turns",
    "deliveries", "collaborations", "external_effects", "tool_calls",
]


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _snapshot(path: Path) -> dict:
    conn = sqlite3.connect(str(path))
    try:
        migrations = [row[0] for row in conn.execute(
            "SELECT version FROM schema_migrations ORDER BY version"
        )]
        columns = [row[1] for row in conn.execute("PRAGMA table_info(external_effects)")]
        tables = [row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        )]
        counts = {}
        for table in TABLES:
            try:
                counts[table] = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            except sqlite3.OperationalError:
                counts[table] = None
        return {
            "schema_migrations": migrations,
            "max_migration": max(migrations) if migrations else 0,
            "external_effect_columns": columns,
            "budget_events_table": "budget_events" in tables,
            "budget_event_index": bool(conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='index' AND name='idx_budget_events_task'"
            ).fetchone()),
            "effect_key_index": bool(conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='index' AND name='idx_external_effects_key'"
            ).fetchone()),
            "counts": counts,
        }
    finally:
        conn.close()


def _apply(path: Path) -> dict:
    from agent_workbench.storage.database import Database
    from agent_workbench.storage.migrations import apply_migrations
    apply_migrations(Database(path))
    return _snapshot(path)


def main() -> int:
    assert REAL.exists(), REAL
    assert BACKUP.exists(), BACKUP
    before = _snapshot(BACKUP)
    if TRIAL.exists():
        TRIAL.unlink()
    shutil.copy2(BACKUP, TRIAL)
    trial_before = _snapshot(TRIAL)
    trial_after = _apply(TRIAL)
    real_after = _apply(REAL)

    historical_before = None
    historical_after = None
    if HISTORICAL_SRC.exists():
        if HISTORICAL.exists():
            HISTORICAL.unlink()
        shutil.copy2(HISTORICAL_SRC, HISTORICAL)
        historical_before = _snapshot(HISTORICAL)
        historical_after = _apply(HISTORICAL)

    result = {
        "ok": bool(
            trial_before["max_migration"] == 4
            and trial_after["max_migration"] == 5
            and real_after["max_migration"] == 5
            and "policy" in trial_after["external_effect_columns"]
            and "idempotency_scope" in trial_after["external_effect_columns"]
            and "attempt_count" in trial_after["external_effect_columns"]
            and trial_after["budget_events_table"]
            and trial_after["budget_event_index"]
            and trial_after["effect_key_index"]
            and trial_after["counts"] == before["counts"]
            and real_after["counts"] == before["counts"]
            and (
                historical_after is None
                or (
                    historical_before["max_migration"] == 4
                    and historical_before["counts"]["tasks"] == 1
                    and historical_before["counts"]["turns"] == 1
                    and historical_before["counts"]["external_effects"] == 1
                    and historical_after["max_migration"] == 5
                    and historical_after["counts"] == historical_before["counts"]
                )
            )
        ),
        "real_db": str(REAL),
        "backup": {"path": str(BACKUP), "sha256": _sha(BACKUP), "snapshot": before},
        "trial": {"path": str(TRIAL), "before": trial_before, "after": trial_after},
        "real_after": real_after,
        "historical_v4": {
            "source": str(HISTORICAL_SRC),
            "copy": str(HISTORICAL),
            "before": historical_before,
            "after": historical_after,
        },
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
