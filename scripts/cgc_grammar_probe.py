"""CGC grammar 启动前兼容性探针（T5）：python/typescript/tsx 三 grammar 可加载。"""
from __future__ import annotations

import sys


def main() -> int:
    try:
        from codegraphcontext.tools.tree_sitter_parser import TreeSitterParser
    except Exception as exc:  # noqa: BLE001
        print(f"import TreeSitterParser failed: {exc}")
        return 2
    for lang in ("python", "typescript", "tsx"):
        try:
            TreeSitterParser(lang)
            print(f"grammar {lang}: OK")
        except Exception as exc:  # noqa: BLE001
            print(f"grammar {lang}: FAIL ({exc})")
            return 2
    print("grammar probe: READY")
    return 0


if __name__ == "__main__":
    sys.exit(main())