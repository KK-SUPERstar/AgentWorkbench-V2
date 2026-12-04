"""Inspect CGC tree_sitter_manager + language pack package layout."""
from __future__ import annotations

import inspect
import os
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from codegraphcontext.utils import tree_sitter_manager as m

print("== tree_sitter_manager.py ==")
src = inspect.getsource(m)
# print the dependency-loading and language resolution parts
lines = src.splitlines()
for i, line in enumerate(lines, 1):
    if any(k in line for k in ("_load_tree_sitter_dependencies", "get_language_safe",
                              "TSLP_CACHE", "cache", "pack_name", "import", "def ")):
        print(f"{i}: {line[:130]}")

print("\n== language pack package layout ==")
import tree_sitter_language_pack as tsp

print("pkg dir:", os.path.dirname(tsp.__file__))
for name in sorted(os.listdir(os.path.dirname(tsp.__file__))):
    print("  ", name)

print("\n== get_language signature ==")
from tree_sitter_language_pack import get_language

print(inspect.signature(get_language))
print(inspect.getsource(get_language)[:800])