"""受控源码快照（规格 §5.2）。

AW 已授权 workspace_root 内建立隔离快照：拒绝 symlink/junction、按扩展名与
排除规则过滤、计算 manifest（排序相对路径 + 内容 SHA-256）。扫描期间工作树
变化由调用方重新核验或标记 stale。
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

# 只纳入受支持的文本源码扩展名（V1 上限由调用方控制）。
SOURCE_EXTENSIONS = {
    ".py", ".ts", ".tsx", ".js", ".jsx", ".java", ".go", ".rs", ".cs",
    ".c", ".cpp", ".h", ".hpp", ".md", ".json", ".yaml", ".yml", ".toml",
}

# 强制排除（规格 §5.2）：秘密、凭证、数据库、构建产物、缓存、依赖。
EXCLUDE_DIRS = {
    ".git", ".env", "node_modules", "vendor", "__pycache__", ".venv",
    ".tools", "build", "dist", ".pytest_cache", ".mypy_cache", ".ruff_cache",
    "artifacts", ".acceptance", ".codegraphcontext",
}
EXCLUDE_FILE_PATTERNS = ("*.db", "*.db-wal", "*.db-shm", "*.log", "*.env",
                        "*.pem", "*.key", "id_rsa*", "*.pfx", "*.pyc")
MANIFEST_SCHEMA = "aw-snapshot/1"


def _is_link(path: Path) -> bool:
    try:
        return path.is_symlink() or bool(os.path.islink(path))
    except OSError:
        return True


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_manifest(root: Path, *, scan_policy: str = "v1") -> dict:
    """扫描并计算 manifest；条目按相对路径排序，哈希用实际字节。"""
    root = root.resolve()
    entries: list[dict] = []
    for path in sorted(root.rglob("*")):
        try:
            if path.is_dir():
                continue
            if _is_link(path):
                continue
            rel = path.relative_to(root).as_posix()
        except (OSError, ValueError):
            continue
        if any(part in EXCLUDE_DIRS for part in rel.split("/")):
            continue
        if path.suffix.lower() not in SOURCE_EXTENSIONS:
            continue
        if path.name.startswith(".") and path.suffix.lower() not in (".py", ".md", ".json", ".toml", ".yaml", ".yml"):
            continue
        if any(path.name.endswith(pat) or path.name == pat.lstrip("*") for pat in EXCLUDE_FILE_PATTERNS):
            continue
        try:
            size = path.stat().st_size
        except OSError:
            continue
        if size > 2 * 1024 * 1024:
            continue
        entries.append({
            "relative_path": rel,
            "size": size,
            "sha256": _sha256(path),
        })
    return {
        "schema": MANIFEST_SCHEMA,
        "scan_policy": scan_policy,
        "root": str(root),
        "file_count": len(entries),
        "entries": entries,
        "manifest_hash": hashlib.sha256(
            "\n".join(f"{e['relative_path']}:{e['sha256']}" for e in entries).encode()
        ).hexdigest(),
    }


def create_snapshot(root: Path, dest: Path) -> dict:
    """复制到 dest（同一文件系统目录树）；返回 manifest。"""
    root = root.resolve()
    dest = dest.resolve()
    if _is_link(root) or not root.is_dir():
        raise ValueError("快照源必须是真实目录")
    dest.mkdir(parents=True, exist_ok=True)
    manifest = build_manifest(root)
    for entry in manifest["entries"]:
        src = root / entry["relative_path"]
        dst = dest / entry["relative_path"]
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(src.read_bytes())
    return manifest
