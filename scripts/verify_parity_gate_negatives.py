"""独立复核：用真实 CLI 验证 feature parity 门禁的负例确实会失败。

这个脚本刻意不复用 pytest 的夹具，也不 import 门禁模块——它模拟一个外部审计者：
拿真实命令、真实临时副本、真实退出码，逐条确认门禁不是「只会 PASS」。

用法::

    python scripts/verify_parity_gate_negatives.py            # 人类可读
    python scripts/verify_parity_gate_negatives.py --json     # 机器可读
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
GATE = REPO / "scripts" / "check_feature_parity.py"
MANIFEST = REPO / "docs" / "audit" / "feature-parity.json"


def _copy(root: Path) -> Path:
    shutil.copytree(REPO / "src" / "agent_workbench" / "api", root / "src" / "agent_workbench" / "api")
    shutil.copytree(REPO / "frontend" / "lib", root / "frontend" / "lib")
    shutil.copy(MANIFEST, root / "manifest.json")
    return root


def _run(root: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(GATE), "--root", str(root), "--manifest", str(root / "manifest.json"), "--json"],
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )


def _patch(root: Path, mutate) -> None:
    path = root / "manifest.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    mutate(payload)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def _entry(payload: dict, method: str, path: str) -> dict:
    for row in payload["routes"]:
        if row["method"] == method and row["path"] == path:
            return row
    raise KeyError(f"{method} {path}")


def _inject_route(root: Path, snippet: str) -> None:
    path = root / "src" / "agent_workbench" / "api" / "routers" / "tasks.py"
    path.write_text(path.read_text(encoding="utf-8-sig") + "\n\n" + snippet, encoding="utf-8")


CASES = [
    (
        "baseline passes",
        lambda root: None,
        0,
        None,
    ),
    (
        "unclassified route",
        lambda root: _inject_route(
            root, '@router.get("/audit-probe")\nasync def audit_probe() -> dict:\n    return {}\n'
        ),
        1,
        "unclassified route",
    ),
    (
        "user action without Flutter entry",
        lambda root: (
            _inject_route(root, '@router.post("/audit-action")\nasync def audit_action() -> dict:\n    return {}\n'),
            _patch(root, lambda payload: payload["routes"].append(
                {"method": "POST", "path": "/audit-action", "kind": "user_action"}
            )),
        ),
        1,
        "no Flutter entry",
    ),
    (
        "wrong http method",
        lambda root: _patch(root, lambda payload: _entry(payload, "GET", "/recovery/{}/effects").update({"method": "POST"})),
        1,
        "manifest entry has no backend route",
    ),
    (
        "exemption without reason",
        lambda root: _patch(root, lambda payload: _entry(payload, "GET", "/").update({"reason": ""})),
        1,
        "exemption without reason",
    ),
    (
        "user route disguised as internal",
        lambda root: _patch(
            root,
            lambda payload: _entry(payload, "GET", "/recovery/{}/effects").update(
                {"kind": "internal", "owner": "runtime", "reason": "假装内部接口"}
            ),
        ),
        1,
        "does not fit path",
    ),
    (
        "new gap not in whitelist",
        lambda root: _patch(
            root,
            lambda payload: _entry(payload, "GET", "/tasks").update(
                {"gap": "R2-G99", "stage": "H3", "gap_reason": "审计用：新增一条缺口"}
            ),
        ),
        1,
        "new capability gap",
    ),
    (
        "equal-size gap replacement",
        lambda root: _patch(
            root,
            lambda payload: (
                payload.update(
                    {
                        "known_gaps": [
                            item for item in payload["known_gaps"] if item["path"] != "/web-accounts/{}/busy"
                        ]
                    }
                ),
                _entry(payload, "GET", "/tasks").update(
                    {"gap": "R2-G98", "stage": "H3", "gap_reason": "审计用：用新缺口顶替旧登记"}
                ),
            ),
        ),
        1,
        "new capability gap",
    ),
    (
        "fixed gap reappears via whitelist deletion",
        lambda root: (
            _inject_route(
                root, '@router.get("/audit-fixed")\nasync def audit_fixed() -> dict:\n    return {}\n'
            ),
            _patch(
                root,
                lambda payload: payload["routes"].append(
                    {
                        "method": "GET",
                        "path": "/audit-fixed",
                        "kind": "status",
                        "gap": "R2-G96",
                        "stage": "H3",
                        "gap_reason": "审计用：缺口又回来了，但白名单已经清理",
                    }
                ),
            ),
        ),
        1,
        "new capability gap: GET /audit-fixed",
    ),
    (
        "stale whitelist entry",
        lambda root: _patch(
            root,
            lambda payload: payload["known_gaps"].append(
                {
                    "method": "GET",
                    "path": "/this-gap-was-fixed",
                    "gap": "R2-G97",
                    "stage": "H3",
                    "reason": "审计用：已修掉的假条目",
                }
            ),
        ),
        1,
        "baseline gap no longer detected",
    ),
    (
        "ui file without call",
        lambda root: _patch(
            root,
            lambda payload: _entry(payload, "GET", "/tasks").update({"ui": "frontend/lib/ui/pages/memory_page.dart"}),
        ),
        1,
        "has no call",
    ),
    (
        "critical event without consumer",
        lambda root: _patch(
            root, lambda payload: payload.update({"events": []})
        ),
        1,
        "critical ws event has no consumer",
    ),
]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Independent negative-case verification for the parity gate")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    results = []
    ok = True
    for name, mutate, expected_code, needle in CASES:
        with tempfile.TemporaryDirectory(prefix="parity-verify-") as tmp:
            root = _copy(Path(tmp))
            mutate(root)
            proc = _run(root)
            blob = ""
            try:
                blob = json.dumps(json.loads(proc.stdout), ensure_ascii=False)
            except Exception:  # noqa: BLE001
                blob = proc.stdout + proc.stderr
            matched = (needle is None) or (needle in blob)
            passed = proc.returncode == expected_code and matched
            ok = ok and passed
            results.append(
                {
                    "case": name,
                    "expected_exit": expected_code,
                    "actual_exit": proc.returncode,
                    "expected_marker": needle,
                    "marker_found": matched,
                    "passed": passed,
                }
            )

    if args.json:
        print(json.dumps({"passed": ok, "cases": results}, ensure_ascii=False, indent=1))
    else:
        for item in results:
            mark = "PASS" if item["passed"] else "FAIL"
            print(
                f"[{mark}] {item['case']:38s} exit={item['actual_exit']} (want {item['expected_exit']}) "
                f"marker={item['expected_marker'] or '-'} found={item['marker_found']}"
            )
        print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
