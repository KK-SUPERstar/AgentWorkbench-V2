import inspect
import sys
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
from codegraphcontext.tools.tree_sitter_parser import TreeSitterParser
print("init sig:", inspect.signature(TreeSitterParser.__init__))
print("methods:", [m for m in dir(TreeSitterParser) if not m.startswith("_")][:20])