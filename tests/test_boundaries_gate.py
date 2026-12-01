from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "check_boundaries.py"
BASELINE = REPO / "docs" / "audit" / "gate-baseline.json"


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=REPO,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )


def test_gate_script_exists_and_is_committed_tooling():
    assert SCRIPT.exists(), "门禁脚本必须随仓库分发，不能只存在于本机脚本目录"
    assert BASELINE.exists(), "白名单基线必须入库，否则门禁无法复现"


def test_gate_passes_on_current_tree():
    result = _run("--json")
    assert result.returncode == 0, result.stdout + result.stderr
    payload = json.loads(result.stdout)
    assert payload["new_sql"] == []
    assert payload["unknown_events"] == []
    assert payload["dynamic_emits"] == []
    assert payload["cycles"] == []
    assert payload["event_kinds"] >= 38


def test_baseline_shape_is_usable():
    payload = json.loads(BASELINE.read_text(encoding="utf-8"))
    fingerprints = payload["sql_fingerprints"]
    assert len(fingerprints) >= 20
    assert all("::" in item for item in fingerprints)
    assert payload["sql_sites"] >= len(fingerprints)
    assert payload["note"]


def test_gate_detects_unregistered_sql(tmp_path: Path):
    """把基线换成空集后必须报出新增 SQL，证明门禁不是恒真。"""
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
    empties = dict(baseline)
    empties["sql_fingerprints"] = []
    original = BASELINE.read_text(encoding="utf-8")
    try:
        BASELINE.write_text(json.dumps(empties, ensure_ascii=False), encoding="utf-8")
        result = _run("--json")
        assert result.returncode == 1
        payload = json.loads(result.stdout)
        assert payload["new_sql"], "空基线应当把现有 SQL 全部视为新增"
    finally:
        BASELINE.write_text(original, encoding="utf-8")


@pytest.mark.parametrize("rel,cap", [("application/service.py", 400), ("runtime/session_worker.py", 500)])
def test_size_targets_are_documented(rel: str, cap: int):
    import runpy

    namespace = runpy.run_path(str(SCRIPT))
    assert namespace["SIZE_TARGETS"][rel] == cap
