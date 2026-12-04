"""查 language-pack 的缓存路径逻辑。"""
from __future__ import annotations

import inspect
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import tree_sitter_language_pack.api as api

src = inspect.getsource(api)
lines = src.splitlines()
for i, line in enumerate(lines, 1):
    if any(k in line for k in ("cache", "CACHE", "download", "def get_language",
                              "TGZ", "TAR", "zst", "home", "expanduser")):
        print(f"{i}: {line.strip()[:140]}")