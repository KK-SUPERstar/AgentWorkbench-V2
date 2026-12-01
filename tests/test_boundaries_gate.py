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
    assert len(fingerprints) >= 1
    assert all("::" in item for item in fingerprints)
    assert payload["sql_sites"] >= len(fingerprints)
    assert payload["note"]


def test_application_layer_owns_no_sql():
    """R2.3: every application-layer statement moved into storage/.

    Locked as a property, not a count: any future inline SQL in application/
    shows up as a fingerprint with that prefix and fails here.
    """
    payload = json.loads(BASELINE.read_text(encoding="utf-8"))
    application = [f for f in payload["sql_fingerprints"] if f.startswith("application/")]
    assert application == []


def test_gate_detects_unregistered_sql(tmp_path: Path):
    """清空指纹的**临时副本**必须报出新增 SQL，证明门禁不是恒真。

    负例只碰 tmp 目录：受跟踪的 docs/audit/gate-baseline.json 全程只读，
    测试被强杀也不会留下脏基线。
    """
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
    baseline["sql_fingerprints"] = []
    probe = tmp_path / "empty-baseline.json"
    probe.write_text(json.dumps(baseline, ensure_ascii=False), encoding="utf-8")

    result = _run("--json", "--baseline", str(probe))

    assert result.returncode == 1
    payload = json.loads(result.stdout)
    assert payload["new_sql"], "空基线应当把现有 SQL 全部视为新增"
    # 受跟踪基线未被触碰
    assert json.loads(BASELINE.read_text(encoding="utf-8"))["sql_fingerprints"]


def test_gate_scan_root_is_injectable(tmp_path: Path):
    """--root 指向临时副本：新增一个 SQL 调用点必须被报出来。"""
    import shutil

    src = REPO / "src" / "agent_workbench"
    copy = tmp_path / "src" / "agent_workbench"
    shutil.copytree(src, copy)
    (copy / "application" / "zz_probe.py").write_text(
        "def probe(conn):\n    conn.execute('INSERT INTO probe (x) VALUES (1)')\n",
        encoding="utf-8",
    )

    result = _run("--json", "--root", str(tmp_path))

    assert result.returncode == 1
    payload = json.loads(result.stdout)
    assert any("zz_probe.py" in item for item in payload["new_sql"])


@pytest.mark.parametrize("rel,cap", [("application/service.py", 400), ("runtime/session_worker.py", 500)])
def test_size_targets_are_documented(rel: str, cap: int):
    import runpy

    namespace = runpy.run_path(str(SCRIPT))
    assert namespace["SIZE_TARGETS"][rel] == cap

