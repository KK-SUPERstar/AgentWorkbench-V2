from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "check_feature_parity.py"
MANIFEST = REPO / "docs" / "audit" / "feature-parity.json"


def _load_gate():
    spec = importlib.util.spec_from_file_location("check_feature_parity_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


gate = _load_gate()


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=REPO,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )


def _copy_tree(tmp_path: Path) -> Path:
    """只用 API 层与 Flutter 源码做副本：负例不该依赖整个后端数据目录。"""
    shutil.copytree(REPO / "src" / "agent_workbench" / "api", tmp_path / "src" / "agent_workbench" / "api")
    shutil.copytree(REPO / "frontend" / "lib", tmp_path / "frontend" / "lib")
    shutil.copy(MANIFEST, tmp_path / "feature-parity.json")
    return tmp_path


def _evaluate(root: Path):
    return gate.evaluate(gate.Layout(root), root / "feature-parity.json")


def _patch_manifest(root: Path, mutate) -> None:
    path = root / "feature-parity.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    mutate(payload)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def _entry(payload: dict, method: str, path: str) -> dict:
    for row in payload["routes"]:
        if row["method"] == method and row["path"] == path:
            return row
    raise AssertionError(f"{method} {path} not in manifest")


# ------------------------------------------------------------------ positive


def test_gate_passes_on_current_tree():
    result = _run("--json")
    assert result.returncode == 0, result.stdout + result.stderr
    payload = json.loads(result.stdout)
    assert payload["passed"] is True
    assert payload["routes"] >= 139
    assert payload["flutter_calls"] >= 120


def test_recovery_effects_is_the_first_enforced_case():
    """R2-G1：uncertain 裁决看不到已执行的外部操作，必须是清单里的第一条 P0 缺口。"""
    result = _run("--json")
    payload = json.loads(result.stdout)
    effects = [item for item in payload["missing_routes"] if "/recovery/{}/effects" in item]
    assert effects, "GET /recovery/{id}/effects 必须出现在缺失入口清单里"
    assert "R2-G1" in effects[0]


def test_manifest_classifies_every_route():
    payload = json.loads(MANIFEST.read_text(encoding="utf-8"))
    kinds = {row["kind"] for row in payload["routes"]}
    assert kinds <= gate.KINDS
    gaps = [row for row in payload["routes"] if row.get("gap")]
    assert payload["max_known_gaps"] == len(gaps), "上限必须等于当前缺口数，否则就是偷偷放宽"
    for row in gaps:
        assert row["stage"] in gate.STAGES, row
        assert len(row["gap_reason"]) >= gate.MIN_REASON, row


def test_exemptions_carry_reason_and_owner():
    payload = json.loads(MANIFEST.read_text(encoding="utf-8"))
    exempt = [row for row in payload["routes"] if row["kind"] in gate.EXEMPT_KINDS]
    assert exempt, "至少要有系统类豁免，否则说明分类缺失"
    for row in exempt:
        assert row["kind"] in gate.EXEMPT_KINDS
        assert row.get("owner"), row
        assert len(row.get("reason") or "") >= gate.MIN_REASON, row


# ------------------------------------------------------------- normalization


@pytest.mark.parametrize(
    "dart,fastapi",
    [
        ("/recovery/$id/effects", "/recovery/{delivery_id}/effects"),
        ("/recovery/${id}/effects", "/recovery/{delivery_id}/effects"),
        ("/agents/${agent['id']}/archive", "/agents/{agent_id}/archive"),
    ],
)
def test_normalize_merges_dart_and_fastapi_params(dart, fastapi):
    assert gate.normalize(dart) == gate.normalize(fastapi)


def test_normalize_keeps_dart_ternary_intact():
    """Dart 的三元 ``?`` 不是 query string：``/agents/$id/${a ? 'x' : 'y'}`` 不能被截断。"""
    raw = "/agents/${agent['id']}/${restore ? 'unarchive' : 'archive'}"
    assert gate.normalize(raw) == "/agents/{}/{}"


def test_template_match_requires_same_segment_count():
    assert gate.template_match(["recovery", "{}", "effects"], ["recovery", "{}", "effects"])
    assert gate.template_match(["recovery", "abc", "effects"], ["recovery", "{}", "effects"])
    assert not gate.template_match(["recovery", "abc"], ["recovery", "{}", "effects"])


# ------------------------------------------------------------------ negative


def _inject_route(root: Path, snippet: str, file_name: str = "system.py") -> None:
    path = root / "src" / "agent_workbench" / "api" / "routers" / file_name
    path.write_text(path.read_text(encoding="utf-8-sig") + "\n\n" + snippet, encoding="utf-8")


def test_unclassified_route_fails(tmp_path: Path):
    root = _copy_tree(tmp_path)
    _inject_route(
        root,
        '@router.get("/internal-parity-probe")\nasync def parity_probe() -> dict:\n    return {}\n',
    )
    report = _evaluate(root)
    assert not report.passed
    assert any("unclassified route" in item and "parity-probe" in item for item in report.violations)


def test_interactive_route_without_flutter_entry_fails(tmp_path: Path):
    """后端加了用户动作、前端没入口：这正是门禁存在的理由。"""
    root = _copy_tree(tmp_path)
    _inject_route(
        root,
        '@router.post("/parity-action-probe")\nasync def parity_action() -> dict:\n    return {}\n',
        file_name="tasks.py",
    )
    _patch_manifest(
        root,
        lambda payload: payload["routes"].append(
            {"method": "POST", "path": "/parity-action-probe", "kind": "user_action"}
        ),
    )
    report = _evaluate(root)
    assert not report.passed
    assert any("no Flutter entry" in item and "parity-action-probe" in item for item in report.violations)


def test_wrong_http_method_fails(tmp_path: Path):
    """把 GET 写成 POST：既要报未分类，也要报清单条目没有对应后端路由。"""
    root = _copy_tree(tmp_path)
    _patch_manifest(
        root,
        lambda payload: _entry(payload, "GET", "/recovery/{}/effects").update({"method": "POST"}),
    )
    report = _evaluate(root)
    assert not report.passed
    assert any("unclassified route: GET /recovery/{}/effects" in item for item in report.violations)
    assert any("manifest entry has no backend route: POST /recovery/{}/effects" in item for item in report.violations)


def test_ui_file_missing_fails(tmp_path: Path):
    root = _copy_tree(tmp_path)
    _patch_manifest(
        root,
        lambda payload: _entry(payload, "GET", "/tasks").update({"ui": "frontend/lib/ui/pages/not_there.dart"}),
    )
    report = _evaluate(root)
    assert not report.passed
    assert any("ui file missing" in item for item in report.violations)


def test_ui_file_without_call_fails(tmp_path: Path):
    """填一个真实但不相关的页面，同样不算入口。"""
    root = _copy_tree(tmp_path)
    _patch_manifest(
        root,
        lambda payload: _entry(payload, "GET", "/tasks").update({"ui": "frontend/lib/ui/pages/memory_page.dart"}),
    )
    report = _evaluate(root)
    assert not report.passed
    assert any("has no call" in item for item in report.violations)


def test_interactive_route_must_bind_a_ui_file(tmp_path: Path):
    root = _copy_tree(tmp_path)
    _patch_manifest(
        root,
        lambda payload: _entry(payload, "POST", "/sessions/{}/stop").update({"ui": "frontend/lib/core/app_store.dart"}),
    )
    report = _evaluate(root)
    assert not report.passed
    assert any("must bind a page/dialog" in item for item in report.violations)


# --------------------------------------------------------------- bypass paths


def test_exemption_without_reason_fails(tmp_path: Path):
    root = _copy_tree(tmp_path)
    _patch_manifest(
        root,
        lambda payload: _entry(payload, "GET", "/").update({"reason": ""}),
    )
    report = _evaluate(root)
    assert not report.passed
    assert any("exemption without reason: GET /" in item for item in report.violations)


def test_user_route_cannot_be_reclassified_as_internal(tmp_path: Path):
    """禁止绕过：把 /recovery/{id}/effects 标成 internal，就会被路径守卫挡下。"""
    root = _copy_tree(tmp_path)
    _patch_manifest(
        root,
        lambda payload: _entry(payload, "GET", "/recovery/{}/effects").update(
            {"kind": "internal", "owner": "runtime", "reason": "假装内部接口"}
        ),
    )
    report = _evaluate(root)
    assert not report.passed
    assert any("does not fit path" in item for item in report.violations)


def test_known_gap_growth_fails(tmp_path: Path):
    root = _copy_tree(tmp_path)

    def shrink(payload: dict) -> None:
        payload["max_known_gaps"] = 1

    _patch_manifest(root, shrink)
    report = _evaluate(root)
    assert not report.passed
    assert any("known gaps grew" in item for item in report.violations)


def test_gap_without_stage_fails(tmp_path: Path):
    root = _copy_tree(tmp_path)
    _patch_manifest(
        root,
        lambda payload: _entry(payload, "GET", "/recovery/{}/effects").update({"stage": "someday"}),
    )
    report = _evaluate(root)
    assert not report.passed
    assert any("invalid stage" in item for item in report.violations)


def test_missing_event_consumer_fails(tmp_path: Path):
    root = _copy_tree(tmp_path)

    def drop(payload: dict) -> None:
        payload["events"] = [item for item in payload["events"] if item["kind"] != "turn_finished"]

    _patch_manifest(root, drop)
    report = _evaluate(root)
    assert not report.passed
    assert any("turn_finished" in item for item in report.violations)


def test_dynamic_call_must_be_declared(tmp_path: Path):
    root = _copy_tree(tmp_path)
    _patch_manifest(root, lambda payload: payload.update({"dynamic_calls": []}))
    report = _evaluate(root)
    assert not report.passed
    assert any("flutter call not mapped" in item for item in report.violations)


def test_report_lists_exemptions_for_audit():
    result = _run()
    assert result.returncode == 0, result.stdout
    assert "-- EXEMPTION" in result.stdout
    assert "-- KNOWN GAP" in result.stdout
    assert "GET /recovery/{}/effects" in result.stdout
