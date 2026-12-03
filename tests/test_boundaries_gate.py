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
    assert payload["state_writes"] == []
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


def _repo_copy_with_probe(tmp_path: Path) -> Path:
    import shutil

    copy = tmp_path / "src" / "agent_workbench"
    shutil.copytree(REPO / "src" / "agent_workbench", copy)
    (copy / "application" / "zz_probe.py").write_text(
        "def probe(conn):\n    conn.execute('INSERT INTO probe (x) VALUES (1)')\n",
        encoding="utf-8",
    )
    return tmp_path


def test_write_baseline_refuses_expansion(tmp_path: Path):
    """重建白名单不能顺手把新 SQL 洗成合法：必须显式 --allow-expand。"""
    root = _repo_copy_with_probe(tmp_path)
    baseline = tmp_path / "baseline.json"
    baseline.write_text(BASELINE.read_text(encoding="utf-8"), encoding="utf-8")
    before = json.loads(baseline.read_text(encoding="utf-8"))["sql_fingerprints"]

    result = _run("--write-baseline", "--root", str(root), "--baseline", str(baseline))

    assert result.returncode == 1
    assert "zz_probe.py" in result.stdout
    after = json.loads(baseline.read_text(encoding="utf-8"))["sql_fingerprints"]
    assert after == before, "被拒绝时基线必须原样不动"
    assert json.loads(BASELINE.read_text(encoding="utf-8"))["sql_fingerprints"] == before


def test_write_baseline_allows_expansion_with_flag(tmp_path: Path):
    root = _repo_copy_with_probe(tmp_path)
    baseline = tmp_path / "baseline.json"
    baseline.write_text(BASELINE.read_text(encoding="utf-8"), encoding="utf-8")

    result = _run(
        "--write-baseline", "--allow-expand", "--root", str(root), "--baseline", str(baseline)
    )

    assert result.returncode == 0, result.stdout + result.stderr
    payload = json.loads(baseline.read_text(encoding="utf-8"))
    assert any("zz_probe.py" in item for item in payload["sql_fingerprints"])


def test_write_baseline_keeps_size_reference(tmp_path: Path):
    """体积基线回答的是「R1 时多大」，不随当前树漂移；目标由 SIZE_TARGETS 判。"""
    baseline = tmp_path / "baseline.json"
    payload = json.loads(BASELINE.read_text(encoding="utf-8"))
    payload["size_baseline"] = {"application/service.py": 9999}
    baseline.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    result = _run("--write-baseline", "--baseline", str(baseline))

    assert result.returncode == 0, result.stdout + result.stderr
    sizes = json.loads(baseline.read_text(encoding="utf-8"))["size_baseline"]
    assert sizes["application/service.py"] == 9999, "重建基线不得把参考值下调成当前值"


def test_application_facade_within_r2_target():
    """R2.3 的交付物不能回涨：门面必须留在 400 行以内。"""
    result = _run("--json")
    assert result.returncode == 0, result.stdout + result.stderr
    payload = json.loads(result.stdout)
    assert payload["sizes"]["application/service.py"] <= 400


def test_gate_detects_pipeline_state_write(tmp_path: Path):
    """R2.4：执行管线一旦直接写 turn/session 状态，门禁必须失败。

    这条规则不能只写在计划文档里——否则「单一写入者」就是一句没有执行力的口号。
    """
    import shutil

    root = tmp_path / "src" / "agent_workbench"
    shutil.copytree(REPO / "src" / "agent_workbench", root)
    pipeline = root / "runtime" / "execution_pipeline.py"
    pipeline.write_text(
        pipeline.read_text(encoding="utf-8")
        + "\n\ndef _leak(host):\n    host.repo.turns.finish('t1', 'completed')\n",
        encoding="utf-8",
    )

    result = _run("--json", "--root", str(tmp_path))

    assert result.returncode == 1
    payload = json.loads(result.stdout)
    assert any("execution_pipeline.py" in item for item in payload["state_writes"])
    assert "turns.finish" in payload["state_writes"][0]


def test_lifecycle_keeps_state_write_ownership():
    """状态写入留在 lifecycle：管线只准调 lifecycle，worker 不再直写。"""
    prelude = (REPO / "src" / "agent_workbench" / "runtime" / "turn_lifecycle.py").read_text(
        encoding="utf-8"
    )
    assert "turns.finish" in prelude
    worker = (REPO / "src" / "agent_workbench" / "runtime" / "session_worker.py").read_text(
        encoding="utf-8"
    )
    assert "repo.turns.finish" not in worker
    assert "repo.sessions.set_status" not in worker


def test_group_state_write_ownership_is_gated(tmp_path):
    """A11：执行层直写群组 / 协作 / Task 状态必须被门禁拦住。"""
    import shutil

    root = tmp_path / "src" / "agent_workbench"
    shutil.copytree(REPO / "src" / "agent_workbench", root)
    worker = root / "runtime" / "session_worker.py"
    worker.write_text(
        worker.read_text(encoding="utf-8")
        + "\n\ndef _leak(repo, group_id):\n    repo.groups.update(group_id)\n",
        encoding="utf-8",
    )

    result = _run("--json", "--root", str(tmp_path))

    assert result.returncode == 1
    payload = json.loads(result.stdout)
    assert any(
        "group-state-owner" in item and "session_worker.py" in item
        for item in payload["state_writes"]
    ), payload["state_writes"]

