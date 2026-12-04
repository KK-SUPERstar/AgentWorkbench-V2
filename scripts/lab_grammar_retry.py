"""Retry tree_sitter_language_pack download (transient timeout?) with cache inspection."""
from __future__ import annotations

import sys
import time
import traceback

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

for attempt in range(3):
    try:
        from tree_sitter_language_pack import get_language

        lang = get_language("python")
        print(f"attempt {attempt}: OK {lang}")
        break
    except Exception as exc:
        print(f"attempt {attempt}: {type(exc).__name__}: {exc}")
        time.sleep(3)
else:
    print("all attempts failed")

print("\n== cache dirs ==")
import os

for var in ("TSLP_CACHE", "TREE_SITTER_LANGUAGE_PACK_CACHE", "XDG_CACHE_HOME"):
    print(var, os.environ.get(var))
home = os.path.expanduser("~")
for candidate in (
    os.path.join(home, ".cache", "tree-sitter-language-pack"),
    os.path.join(home, ".tree_sitter_language_pack"),
):
    print(candidate, os.path.isdir(candidate))

try:
    import tree_sitter_language_pack.utils as utils
    import inspect

    print("\nget_language source file:", inspect.getsourcefile(get_language))
except Exception:
    traceback.print_exc()