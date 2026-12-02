from __future__ import annotations

import pytest

from agent_workbench.runtime.budget import UsageAggregationService
from agent_workbench.storage.database import Database
from agent_workbench.storage.migrations import MIGRATIONS, apply_migrations, current_version
from agent_workbench.storage.repositories import Repository


@pytest.fixture()
def repo(tmp_path):
    db = Database(tmp_path / "test.db")
    apply_migrations(db)
    return Repository(db)


def _usage_dict(
    *, input_tokens=0, output_tokens=0, cache_read=0, cache_write=0, cost=None, requests=1,
) -> dict:
    return {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "cache_read_tokens": cache_read,
        "cache_write_tokens": cache_write,
        "cost": cost,
        "requests": requests,
    }


def test_migration_is_version_18_and_idempotent(repo):
    latest = max(version for version, _ in MIGRATIONS)
    assert current_version(repo.db) == latest
    # Re-applying does not bump the version or duplicate tables.
    result = apply_migrations(repo.db)
    assert result.applied == []
    assert current_version(repo.db) == latest
    for table in (
        "harness_budget_usage", "harness_guard_events",
        "harness_checkpoints", "harness_settings", "turn_errors",
        "agent_groups", "group_members", "group_interjections",
    ):
        row = repo.db.query_one(
            "SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,),
        )
        assert row is not None, table
    # G1/G2：轮次与验收列必须随迁移就位。
    columns = {
        row["name"] for row in repo.db.query("PRAGMA table_info(agent_groups)")
    }
    for column in ("round_no", "verdict", "verdict_reason", "retry_limit", "retry_count"):
        assert column in columns, column


def test_record_usage_summary_matches_exact_totals(repo):
    svc = UsageAggregationService(repo)
    svc.record_usage(
        scope_kind="session", scope_id="s1", session_id="s1",
        provider="deepseek", model="v4", usage=_usage_dict(
            input_tokens=100, output_tokens=40, cache_read=10, cache_write=5, requests=2,
        ),
    )
    svc.record_usage(
        scope_kind="session", scope_id="s1", session_id="s1",
        provider="deepseek", model="v4", usage=_usage_dict(
            input_tokens=50, output_tokens=20, cache_read=0, cache_write=0, requests=1,
        ),
    )
    svc.record_usage(
        scope_kind="session", scope_id="s1", session_id="s1",
        provider="openai", model="gpt-x", usage=_usage_dict(
            input_tokens=20, output_tokens=10, cache_read=3, cache_write=0, requests=1,
        ),
    )

    summary = svc.usage_summary("session", "s1")
    assert summary["input_tokens"] == 170
    assert summary["output_tokens"] == 70
    assert summary["cache_read_tokens"] == 13
    assert summary["cache_write_tokens"] == 5
    assert summary["requests"] == 3
    # No cost anywhere -> unknown and NULL.
    assert summary["cost_status"] == "unknown"
    assert summary["cost_usd"] is None

    by_provider = svc.usage_by("session", "s1", group_by="provider")
    assert by_provider["deepseek"]["input_tokens"] == 150
    assert by_provider["deepseek"]["output_tokens"] == 60
    assert by_provider["openai"]["input_tokens"] == 20
    by_model = svc.usage_by("session", "s1", group_by="model")
    assert by_model["gpt-x"]["output_tokens"] == 10


def test_cost_status_unknown_when_no_cost_known_when_provided(repo):
    svc = UsageAggregationService(repo)
    svc.record_usage(
        scope_kind="session", scope_id="s2", session_id="s2",
        provider="p", model="m", usage=_usage_dict(input_tokens=10, cost=None),
    )
    row = repo.db.query_one(
        "SELECT cost_usd, cost_status FROM harness_budget_usage WHERE scope_id=?", ("s2",),
    )
    assert row["cost_usd"] is None
    assert row["cost_status"] == "unknown"

    svc.record_usage(
        scope_kind="session", scope_id="s3", session_id="s3",
        provider="p", model="m", usage=_usage_dict(input_tokens=10, cost=0.125),
    )
    summary = svc.usage_summary("session", "s3")
    assert summary["cost_status"] == "known"
    assert summary["cost_usd"] == pytest.approx(0.125)


def test_mixed_cost_rows_report_partial(repo):
    svc = UsageAggregationService(repo)
    svc.record_usage(
        scope_kind="session", scope_id="s4", session_id="s4",
        usage=_usage_dict(input_tokens=10, cost=0.5),
    )
    svc.record_usage(
        scope_kind="session", scope_id="s4", session_id="s4",
        usage=_usage_dict(input_tokens=10, cost=None),
    )
    summary = svc.usage_summary("session", "s4")
    assert summary["cost_status"] == "partial"
    assert summary["cost_usd"] == pytest.approx(0.5)


def test_aggregate_scopes_maps_session_provider_model_and_marks_project_absent(repo):
    svc = UsageAggregationService(repo)
    svc.record_usage(
        scope_kind="session", scope_id="s5", session_id="s5",
        provider="deepseek", model="v4", usage=_usage_dict(input_tokens=30, output_tokens=5),
    )
    aggregated = svc.aggregate_scopes("s5")
    assert aggregated["session"]["input_tokens"] == 30
    assert "deepseek" in aggregated["by_provider"]
    assert "v4" in aggregated["by_model"]
    # No standalone Project entity in the current model.
    assert aggregated["project"]["available"] is False
    assert aggregated["project"]["workspace_digest"] is None


def test_missing_usage_fields_default_to_zero_without_invention(repo):
    svc = UsageAggregationService(repo)
    svc.record_usage(scope_kind="session", scope_id="s6", session_id="s6", usage={})
    summary = svc.usage_summary("session", "s6")
    assert summary["input_tokens"] == 0
    assert summary["output_tokens"] == 0
    assert summary["cache_read_tokens"] == 0
    assert summary["cache_write_tokens"] == 0
    assert summary["cost_status"] == "unknown"


def test_upgrade_from_version_10_preserves_data_and_is_idempotent(tmp_path):
    """A DB already at migration 10 upgrades to 11; existing rows survive."""
    from agent_workbench.storage import migrations as migrations_mod

    db_path = tmp_path / "legacy.db"
    # Build a version-10 database by applying migrations 1..10 only.
    db = Database(db_path)
    legacy = [item for item in MIGRATIONS if item[0] <= 10]
    for version, script in legacy:
        with db.transaction() as conn:
            conn.executescript(script)
            conn.execute(
                "INSERT INTO schema_migrations(version, applied_at) VALUES (?, datetime('now'))",
                (version,),
            )
    assert current_version(db) == 10

    # Seed a row into an existing legacy table so we can prove it survives.
    db.execute(
        "INSERT INTO secrets(id, ciphertext, created_at) VALUES (?, ?, ?)",
        ("sec-legacy", b"blob", "2026-01-01T00:00:00"),
    )

    result = apply_migrations(db)
    assert result.from_version == 10
    latest = max(version for version, _ in MIGRATIONS)
    assert result.to_version == latest
    assert result.applied == list(range(11, latest + 1))

    # Legacy data still present.
    row = db.query_one("SELECT id, ciphertext FROM secrets WHERE id=?", ("sec-legacy",))
    assert row is not None and bytes(row["ciphertext"]) == b"blob"

    # New tables exist and the schema version is the latest.
    assert current_version(db) == latest
    for table in (
        "harness_budget_usage", "harness_guard_events",
        "harness_checkpoints", "harness_settings", "turn_errors",
        "agent_groups", "group_members",
    ):
        assert db.query_one(
            "SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,),
        ) is not None

    # Re-applying migrations is a no-op.
    second = apply_migrations(db)
    assert second.applied == []
    assert current_version(db) == latest
