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
    """只用 API 层、Flutter 与 React 源码做副本：负例不该依赖整个后端数据目录。

    A12 之后 React Web 是发布界面，清单里的 ui 条目可能指向 web/src/**，
    副本必须带上它，否则"文件缺失"会被误判成缺口。
    """
    shutil.copytree(REPO / "src" / "agent_workbench" / "api", tmp_path / "src" / "agent_workbench" / "api")
    shutil.copytree(REPO / "frontend" / "lib", tmp_path / "frontend" / "lib")
    if (REPO / "web" / "src").exists():
        shutil.copytree(REPO / "web" / "src", tmp_path / "web" / "src")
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


def test_recovery_effects_stops_being_a_gap_once_bound():
    """R2-G1 已接入：接口不能再出现在缺失清单里，且必须绑定到真实页面。

    这条断言反过来跑，是因为缺口一旦补上就应该永远消失；留着旧断言等于
    允许它悄悄退回缺口状态。
    """
    result = _run("--json")
    payload = json.loads(result.stdout)
    assert not [item for item in payload["missing_routes"] if "/recovery/{}/effects" in item]

    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    entry = _entry(manifest, "GET", "/recovery/{}/effects")
    assert not entry.get("gap")
    assert entry["ui"] == "frontend/lib/ui/pages/tasks_page.dart"
    assert any(
        item["method"] == "GET" and item["path"] == "/recovery/{}/effects"
        for item in manifest["known_gaps"]
    ) is False, "修好的缺口必须从白名单删除"


def test_manifest_classifies_every_route():
    payload = json.loads(MANIFEST.read_text(encoding="utf-8"))
    kinds = {row["kind"] for row in payload["routes"]}
    assert kinds <= gate.KINDS
    gaps = [row for row in payload["routes"] if row.get("gap")]
    whitelist = {(item["method"], item["path"]) for item in payload["known_gaps"]}
    assert whitelist == {(row["method"], row["path"]) for row in gaps}, "缺口白名单必须与清单一一对应"
    assert len(whitelist) == len(payload["known_gaps"]), "白名单不能有重复指纹"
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
    """后端加了用户动作、前端没入口：这正是门禁存在的理由（React 或 Flutter 皆算入口）。"""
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
    assert any("no UI entry" in item and "parity-action-probe" in item for item in report.violations)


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
    assert any("must bind a page under web/src/" in item for item in report.violations)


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


def test_new_gap_fails(tmp_path: Path):
    """新增一条缺口（即使别的都合规），白名单里没有这个指纹就必须失败。"""
    root = _copy_tree(tmp_path)
    _patch_manifest(
        root,
        lambda payload: _entry(payload, "GET", "/tasks").update(
            {"gap": "R2-G99", "stage": "H3", "gap_reason": "手工登记一条新缺口试试"}
        ),
    )
    report = _evaluate(root)
    assert not report.passed
    assert any("new capability gap: GET /tasks" in item for item in report.violations)


def test_equal_size_replacement_fails(tmp_path: Path):
    """等量替换：删一条白名单、加一条新缺口，总数不变也必须失败。"""
    root = _copy_tree(tmp_path)
    path = _install_probe_route(root)

    def register(payload: dict) -> None:
        payload["routes"].append(
            {
                "method": "GET",
                "path": path,
                "kind": "status",
                "gap": "R2-G94",
                "stage": "H3",
                "gap_reason": "负例专用：作为被顶替掉的那条缺口",
            }
        )
        payload["known_gaps"].append(
            {
                "method": "GET",
                "path": path,
                "gap": "R2-G94",
                "stage": "H3",
                "reason": "负例专用：作为被顶替掉的那条缺口",
            }
        )

    _patch_manifest(root, register)
    assert _evaluate(root).passed, "登记齐全时应该通过，否则等量替换没有起点"

    def swap(payload: dict) -> None:
        payload["known_gaps"] = [
            item for item in payload["known_gaps"] if item["path"] != path
        ]
        _entry(payload, "GET", "/tasks").update(
            {"gap": "R2-G98", "stage": "H3", "gap_reason": "用一条新缺口顶替被删掉的登记"}
        )

    _patch_manifest(root, swap)
    report = _evaluate(root)
    assert not report.passed
    assert any("new capability gap: GET /tasks" in item for item in report.violations)
    assert any(f"new capability gap: GET {path}" in item for item in report.violations)


def _install_probe_route(root: Path) -> str:
    """在副本里塞一条假路由：负例不依赖「真实缺口刚好还没补」。

    否则每补一个缺口就得改一遍测试，最后测试只能跟着实现漂移。
    """
    routers = root / "src" / "agent_workbench" / "api" / "routers"
    (routers / "probe_gap.py").write_text(
        'from fastapi import APIRouter\n\n'
        'router = APIRouter(prefix="/probe")\n\n\n'
        '@router.get("/gap")\n'
        "async def probe_gap() -> dict:\n"
        "    return {}\n",
        encoding="utf-8",
    )
    return "/probe/gap"


def test_fixed_gap_reappearing_fails(tmp_path: Path):
    """「修好了」不能靠删白名单实现：路由还是缺口时删掉登记，就等于让回归隐形。"""
    root = _copy_tree(tmp_path)
    path = _install_probe_route(root)

    def register_then_drop(payload: dict) -> None:
        payload["routes"].append(
            {
                "method": "GET",
                "path": path,
                "kind": "status",
                "gap": "R2-G96",
                "stage": "H3",
                "gap_reason": "负例专用：登记为缺口后立刻删掉白名单",
            }
        )
        payload["known_gaps"].append(
            {
                "method": "GET",
                "path": path,
                "gap": "R2-G96",
                "stage": "H3",
                "reason": "负例专用：登记为缺口后立刻删掉白名单",
            }
        )

    _patch_manifest(root, register_then_drop)
    assert _evaluate(root).passed, "登记齐全时应该通过，否则负例没有起点"

    _patch_manifest(
        root,
        lambda payload: payload.update(
            {"known_gaps": [item for item in payload["known_gaps"] if item["path"] != path]}
        ),
    )
    report = _evaluate(root)
    assert not report.passed
    assert any(f"new capability gap: GET {path}" in item for item in report.violations)


def test_stale_whitelist_entry_fails(tmp_path: Path):
    """白名单里的缺口已经不存在，说明修好了但没清理；留着会让下次回归看不出来。"""
    root = _copy_tree(tmp_path)
    _patch_manifest(
        root,
        lambda payload: payload["known_gaps"].append(
            {
                "method": "GET",
                "path": "/this-gap-was-fixed",
                "gap": "R2-G97",
                "stage": "H3",
                "reason": "已经修掉的假条目",
            }
        ),
    )
    report = _evaluate(root)
    assert not report.passed
    assert any("baseline gap no longer detected" in item for item in report.violations)


def test_gap_without_stage_fails(tmp_path: Path):
    root = _copy_tree(tmp_path)
    path = _install_probe_route(root)

    def register(payload: dict) -> None:
        payload["routes"].append(
            {
                "method": "GET",
                "path": path,
                "kind": "status",
                "gap": "R2-G95",
                "stage": "someday",
                "gap_reason": "负例专用：阶段写成一个不存在的阶段名",
            }
        )
        payload["known_gaps"].append(
            {
                "method": "GET",
                "path": path,
                "gap": "R2-G95",
                "stage": "someday",
                "reason": "负例专用：阶段写成一个不存在的阶段名",
            }
        )

    _patch_manifest(root, register)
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
    assert any("ui call not mapped" in item for item in report.violations)


def test_report_lists_exemptions_for_audit():
    result = _run()
    assert result.returncode == 0, result.stdout
    assert "-- EXEMPTION" in result.stdout

    gaps = json.loads(MANIFEST.read_text(encoding="utf-8"))["known_gaps"]
    # 白名单被真的读进报告：数量必须与清单一致（清空后应为 0 / 0）。
    assert f"known gaps: {len(gaps)} detected / {len(gaps)} registered" in result.stdout
    for item in gaps:
        assert item["path"] in result.stdout, "人读摘要必须列出白名单里的每一条缺口"
    # 空清单不该打出空的 KNOWN GAP 段落。
    if not gaps:
        assert "-- KNOWN GAP" not in result.stdout


def test_empty_whitelist_still_rejects_new_gap(tmp_path: Path):
    """白名单清零后，把一条已接入路由降级成"缺口"必须立刻 FAIL。

    缺口只由 manifest 显式 `gap` 字段声明，所以"新增缺口"的真实形状是
    把一条本来有 UI 绑定的路由改写成 gap 登记。这条用例防的是
    "白名单空了所以没东西可比，于是门禁形同虚设"。
    """
    root = _copy_tree(tmp_path)

    def degrade_one_route(payload):
        payload["known_gaps"] = []
        victim = next(item for item in payload["routes"] if item.get("ui") and not item.get("via"))
        victim.pop("ui")
        victim["gap"] = "R2-G99"
        victim["stage"] = "H3"
        victim["gap_reason"] = "负例：人为把已接入路由降级为缺口"

    _patch_manifest(root, degrade_one_route)
    report = _evaluate(root)
    assert not report.passed
    assert any("new capability gap" in item for item in report.violations), report.violations
