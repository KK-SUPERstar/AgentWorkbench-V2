import json
import re
from collections import Counter
from pathlib import Path

SRC = Path(r"G:\AgentWorkbench\src\agent_workbench")
kinds: Counter[str] = Counter()
sites: dict[str, list[str]] = {}
for p in SRC.rglob("*.py"):
    if "__pycache__" in p.parts:
        continue
    text = p.read_text(encoding="utf-8-sig", errors="replace")
    for m in re.finditer(r'emit\(\s*"([a-z_]+)"', text):
        kind = m.group(1)
        kinds[kind] += 1
        sites.setdefault(kind, []).append(f"{p.relative_to(SRC)}:{text[:m.start()].count(chr(10)) + 1}")
print(len(kinds), "kinds,", sum(kinds.values()), "emit sites")
print(" ".join(sorted(kinds)))
Path(r"G:\AgentWorkbench\artifacts\audit\event_kinds.json").write_text(
    json.dumps({"kinds": dict(sorted(kinds.items())), "sites": sites}, ensure_ascii=False, indent=2),
    encoding="utf-8",
)
