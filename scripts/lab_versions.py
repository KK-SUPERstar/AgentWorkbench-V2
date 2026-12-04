import importlib.metadata as md
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

for pkg in ("tree-sitter", "tree-sitter-languages", "tree-sitter-language-pack",
            "codegraphcontext", "kuzu", "ladybug"):
    try:
        print(pkg, md.version(pkg))
    except Exception as exc:
        print(pkg, "missing")

print()
for pkg in ("tree-sitter-languages", "tree-sitter-language-pack"):
    try:
        reqs = md.requires(pkg) or []
        print(pkg, "requires:", [r for r in reqs if "tree-sitter" in r.lower()])
    except Exception as exc:
        print(pkg, "no requires")