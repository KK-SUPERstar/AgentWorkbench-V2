#!/usr/bin/env python
"""R3 准入检查（B 线验收流水线）。

在**提交快照**上跑，不在活的开发树上跑 —— 避免"边跑边被改"导致的假失败
（R2.6 验收时同一个 commit 连跑三次得到 3 / 6 / 11 个不同失败就是这个原因）。

用法::

    python scripts/check_admission.py --ref HEAD --fast
    python scripts/check_admission.py --ref <hash> --full
    python scripts/check_admission.py --ref <hash> --full --skip-build

分级：
  --fast   规模+能力对齐门禁、提交卫生、前端 analyze（约 10-20s）
  --full   追加后端 pytest、flutter test、Windows Release 构建

结论只有 PASS / FAIL / SKIP，任何 SKIP 都会在报告里写明原因，不当作通过。
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PY = REPO / ".venv" / "Scripts" / "python.exe"
FLUTTER = REPO / ".tools" / "flutter" / "bin" / "flutter.bat"
HYGIENE_BAD_DIRS = ("artifacts/", ".tmp-", ".acceptance/")
HYGIENE_BAD_FILES = ("requirements-web-p0.lock",)

# 与代码无关的产物目录：既不进提交，也不影响"主树是否等同 HEAD"的判断
IGNORED_DIRS = (
    "artifacts/",
    ".tmp-",
    ".acceptance/",
    ".venv/",
    ".tools/",
    "frontend/build/",
    "frontend/.dart_tool/",
    "node_modules/",
    ".git/",
)
IGNORED_SUFFIX = (".log", ".jsonl")


def run(cmd: list[str], cwd: Path, env: dict | None = None, timeout: int = 1800):
    started = time.time()
    proc = subprocess.run(
        cmd,
        cwd=str(cwd),
        env={**os.environ, **(env or {})},
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    return {
        "cmd": " ".join(cmd),
        "returncode": proc.returncode,
        "stdout": proc.stdout,
        "stderr": proc.stderr,
        "seconds": round(time.time() - started, 1),
    }


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=str(REPO), capture_output=True, text=True, encoding="utf-8"
    ).stdout


def dirty_tracked() -> list[str]:
    """只看**代码**是否与 HEAD 一致；产物目录（build/artifacts/.venv）不算脏。"""
    out = git("status", "--porcelain", "--untracked-files=all")
    rows = []
    for line in out.splitlines():
        path = line[3:].strip().strip('"').replace("\\", "/")
        if not path:
            continue
        if path.startswith(IGNORED_DIRS) or path.endswith(IGNORED_SUFFIX):
            continue
        rows.append(line.strip())
    return rows


def export_snapshot(ref: str) -> Path:
    tree = Path(tempfile.mkdtemp(prefix=f"aw-admission-{ref[:8]}-"))
    tar = tree / "_snapshot.tar"
    proc = subprocess.run(
        ["git", "archive", "--format=tar", "-o", str(tar), ref],
        cwd=str(REPO),
        capture_output=True,
    )
    if proc.returncode != 0:
        raise SystemExit(f"git archive 失败: {proc.stderr.decode('utf-8', 'replace')}")
    with tarfile.open(tar) as handle:
        try:
            handle.extractall(tree, filter="data")
        except TypeError:  # Python < 3.12 不支持 filter
            handle.extractall(tree)
    tar.unlink()
    return tree


def check_gate(snapshot: Path) -> dict:
    res = run([str(PY), "scripts/check_boundaries.py", "--strict-size"], cwd=snapshot)
    parity = ""
    for line in res["stdout"].splitlines():
        if "feature parity" in line:
            parity = line.strip()
    ok = res["returncode"] == 0 and "RESULT: PASS" in res["stdout"]
    return {"name": "gate", "status": "PASS" if ok else "FAIL", "detail": parity or res["stdout"][-400:], **res}


def check_hygiene(ref: str) -> dict:
    files = [f for f in git("show", "--name-only", "--format=", ref).splitlines() if f.strip()]
    bad = [
        f
        for f in files
        if any(f.startswith(d) for d in HYGIENE_BAD_DIRS) or Path(f).name in HYGIENE_BAD_FILES
    ]
    return {
        "name": "hygiene",
        "status": "PASS" if not bad else "FAIL",
        "detail": f"{len(files)} files, bad={bad[:8]}" if bad else f"{len(files)} files",
        "stdout": "",
        "stderr": "",
        "returncode": 0 if not bad else 1,
        "seconds": 0,
    }


def check_pytest(snapshot: Path) -> dict:
    data_dir = Path(tempfile.mkdtemp(prefix="aw-admission-data-"))
    res = run(
        [str(PY), "-m", "pytest", "-q"],
        cwd=snapshot,
        env={
            "PYTHONPATH": str(snapshot / "src"),
            "AGENT_WORKBENCH_DATA_DIR": str(data_dir),
        },
    )
    tail = [ln for ln in res["stdout"].splitlines() if "passed" in ln or "failed" in ln]
    ok = res["returncode"] == 0
    return {
        "name": "pytest",
        "status": "PASS" if ok else "FAIL",
        "detail": tail[-1] if tail else res["stdout"][-300:],
        **res,
    }


def flutter_available() -> bool:
    return FLUTTER.exists()


def check_flutter(kind: str, snapshot: Path, ref: str) -> dict:
    """前端检查在主树跑：快照里没有 .dart_tool，重新 pub get 成本高。

    因此只在 ref 等于当前 HEAD 且主树没有未提交改动时执行，否则 SKIP 并写原因，
    绝不把"没跑"写成通过。
    """
    if not flutter_available():
        return {"name": kind, "status": "SKIP", "detail": "flutter 未安装", "returncode": 0,
                "stdout": "", "stderr": "", "seconds": 0}
    head = git("rev-parse", "HEAD").strip()
    full_ref = git("rev-parse", ref).strip()
    dirty = dirty_tracked()
    if head != full_ref or dirty:
        return {
            "name": kind,
            "status": "SKIP",
            "detail": f"ref!=HEAD 或主树有改动（head={head[:8]} ref={full_ref[:8]} dirty={len(dirty)}），"
            "为避免用主树代码冒充快照，跳过",
            "returncode": 0,
            "stdout": "",
            "stderr": "",
            "seconds": 0,
        }
    cmd = [str(FLUTTER), "analyze"] if kind == "flutter-analyze" else [str(FLUTTER), "test"]
    res = run(cmd, cwd=REPO / "frontend")
    ok = res["returncode"] == 0
    detail = res["stdout"].strip().splitlines()[-1] if res["stdout"].strip() else res["stderr"][-300:]
    return {"name": kind, "status": "PASS" if ok else "FAIL", "detail": detail, **res}


def check_build(snapshot: Path, ref: str) -> dict:
    if not flutter_available():
        return {"name": "release-build", "status": "SKIP", "detail": "flutter 未安装",
                "returncode": 0, "stdout": "", "stderr": "", "seconds": 0}
    head = git("rev-parse", "HEAD").strip()
    full_ref = git("rev-parse", ref).strip()
    if head != full_ref or dirty_tracked():
        return {"name": "release-build", "status": "SKIP",
                "detail": "ref!=HEAD 或主树有改动，跳过构建以免把主树产物当快照产物",
                "returncode": 0, "stdout": "", "stderr": "", "seconds": 0}
    res = run([str(FLUTTER), "build", "windows", "--release"], cwd=REPO / "frontend")
    exe = REPO / "frontend" / "build" / "windows" / "x64" / "runner" / "Release" / "agent_workbench_ui.exe"
    ok = res["returncode"] == 0 and exe.exists()
    return {
        "name": "release-build",
        "status": "PASS" if ok else "FAIL",
        "detail": f"exe={exe.stat().st_size}B" if exe.exists() else "exe 缺失",
        **res,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--ref", default="HEAD")
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--fast", action="store_true")
    parser.add_argument("--skip-build", action="store_true")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    ref = git("rev-parse", "--short", args.ref).strip()
    if not ref:
        print(f"无法解析 ref: {args.ref}")
        return 2
    full_ref = git("rev-parse", args.ref).strip()

    print(f"=== admission: ref={ref} mode={'full' if args.full else 'fast'} ===")
    if dirty_tracked():
        print(f"! 主树有 {len(dirty_tracked())} 处未提交改动（不阻断检查，但前端检查会 SKIP）")

    snapshot = export_snapshot(full_ref)
    results = [check_hygiene(full_ref), check_gate(snapshot)]

    if args.full:
        results.append(check_pytest(snapshot))

    results.append(check_flutter("flutter-analyze", snapshot, full_ref))
    if args.full:
        results.append(check_flutter("flutter-test", snapshot, full_ref))
        if not args.skip_build:
            results.append(check_build(snapshot, full_ref))

    print()
    for item in results:
        print(f"[{item['status']:4}] {item['name']:14} {item['seconds']:>7}s  {item['detail'][:120]}")
        if item["status"] == "FAIL":
            tail = (item.get("stdout") or "")[-1500:] + (item.get("stderr") or "")[-800:]
            print(f"    --- 失败原文 ---\n{tail}")

    failed = [r for r in results if r["status"] == "FAIL"]
    skipped = [r for r in results if r["status"] == "SKIP"]
    verdict = "FAIL" if failed else "PASS"
    print(f"\nRESULT: {verdict}  (checks={len(results)} failed={len(failed)} skipped={len(skipped)})")
    if skipped:
        print("注意：以下检查被跳过，不计入通过 —— " + ", ".join(r["name"] for r in skipped))

    out = Path(args.out) if args.out else REPO / "artifacts" / "audit" / f"admission-{ref}-{int(time.time())}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(
            {
                "ref": full_ref,
                "mode": "full" if args.full else "fast",
                "verdict": verdict,
                "checks": [{k: v for k, v in r.items() if k not in ("stdout", "stderr")} for r in results],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"evidence: {out}")
    print(f"snapshot: {snapshot}")
    return 0 if verdict == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
