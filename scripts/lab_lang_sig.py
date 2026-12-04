import inspect
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import tree_sitter
print("tree-sitter:", tree_sitter.__version__ if hasattr(tree_sitter, "__version__") else "?")
from tree_sitter import Language

print("Language signature:", inspect.signature(Language.__init__))
try:
    Language(1, 2)
    print("Language(1,2) OK")
except TypeError as exc:
    print("Language(1,2) TypeError:", exc)
try:
    Language(1)
    print("Language(1) OK")
except Exception as exc:
    print("Language(1):", type(exc).__name__, exc)