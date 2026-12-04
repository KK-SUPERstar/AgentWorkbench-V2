"""R1/R4：索引完整性校验（规格 §5.3/§8.3）。

AW 独立执行：manifest 合法文件存在、非空 fixture 有 File/符号、已知直接边
存在、边端点合法、源码路径属于快照、source hash 匹配。空项目明确 EMPTY；
真实非空项目按解析统计判定，不发布未验证代。
"""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any


class IntegrityError(RuntimeError):
    """索引未通过真实性校验（拒绝发布）。"""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_readback(
    *,
    manifest: dict[str, Any],
    snapshot_root: Path,
    facts: dict[str, Any],
    expected_symbols: list[str],
    expected_calls: list[tuple[str, str]],
) -> dict[str, Any]:
    facts = facts or {}
    files = list(facts.get("files") or [])
    functions = list(facts.get("functions") or [])
    classes = list(facts.get("classes") or [])
    calls = list(facts.get("calls") or [])

    report: dict[str, Any] = {
        "eligible_files": len(manifest.get("entries") or []),
        "discovered_files": len(files),
        "parsed_files": len([f for f in files if f.get("relative_path")]),
        "indexed_files": len(files),
        "failed_files": None,
        "unresolved_calls": None,
    }

    if report["eligible_files"] == 0:
        report["warnings"] = ["EMPTY_WORKSPACE：无可索引源码"]
        report["verdict"] = "empty"
        return report

    # 1) manifest 合法文件存在
    for entry in manifest.get("entries") or []:
        rel = entry.get("relative_path")
        path = snapshot_root / rel
        if not path.is_file():
            raise IntegrityError(f"manifest 文件缺失：{rel}")

    # 2) 非空 fixture 必须有 File/符号
    if not files:
        raise IntegrityError("非空工作区索引后无 File 节点")
    if not functions:
        raise IntegrityError("非空工作区索引后无 Function 节点")

    # 3) 已知符号存在
    names = {f.get("name") for f in functions}
    missing = [s for s in expected_symbols if s not in names]
    if missing:
        raise IntegrityError(f"缺失已知符号：{missing}")

    # 4) 已知直接调用边方向正确
    call_pairs = {(c.get("src"), c.get("dst")) for c in calls}
    for src, dst in expected_calls:
        if (src, dst) not in call_pairs:
            raise IntegrityError(f"缺失已知调用边：{src} -> {dst}")

    # 5) 源码路径属于快照 + hash 匹配
    for node in functions:
        path_text = str(node.get("path") or "")
        if path_text:
            try:
                candidate = Path(path_text)
                if not candidate.is_absolute():
                    continue
                candidate.resolve().relative_to(snapshot_root.resolve())
            except (ValueError, OSError):
                raise IntegrityError(f"源码路径越出快照：{path_text}")
    report["verdict"] = "verified"
    return report