"""A12：生成发布构建元数据（commit / 迁移版本 / 前端构建版本 / 依赖哈希）。

产物 ``build-metadata.json`` 由后端 ``/system/info`` 读取并展示，用于回答
"当前运行的是哪一版"——防止源码已修但线上仍是旧 EXE / 旧服务。

用法::

    python scripts/build_metadata.py [--write]

不带 ``--write`` 时只打印，不落盘。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "build-metadata.json"


def _git(*args: str) -> str:
    try:
        return subprocess.run(
            ["git", *args], cwd=REPO, capture_output=True, text=True, check=True,
            encoding="utf-8", errors="replace",
        ).stdout.strip()
    except Exception:  # noqa: BLE001 - 无 git 或不在仓库里时留空
        return ""


def _sha256(path: Path) -> str | None:
    if not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _migration_version() -> int | None:
    sys.path.insert(0, str(REPO / "src"))
    try:
        from agent_workbench.storage.migrations import MIGRATIONS

        return max(version for version, _ in MIGRATIONS)
    except Exception:  # noqa: BLE001
        return None


def collect() -> dict:
    web_dist = REPO / "web" / "dist"
    return {
        "commit": _git("rev-parse", "HEAD"),
        "branch": _git("rev-parse", "--abbrev-ref", "HEAD"),
        "dirty": bool(_git("status", "--porcelain")),
        "migration_version": _migration_version(),
        "web_build": {
            "present": web_dist.is_dir(),
            "index": _sha256(web_dist / "index.html"),
            "assets": sorted(
                p.name for p in (web_dist / "assets").glob("*")
            )[:50] if (web_dist / "assets").is_dir() else [],
        },
        "requirements_lock_sha256": _sha256(REPO / "requirements.lock"),
        "generated_by": "scripts/build_metadata.py",
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true", help="写入 build-metadata.json")
    args = parser.parse_args()
    data = collect()
    text = json.dumps(data, ensure_ascii=False, indent=2)
    if args.write:
        OUT.write_text(text + "\n", encoding="utf-8")
        print(f"wrote {OUT}")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())