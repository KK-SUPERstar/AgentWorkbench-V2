"""CGC fixture：两个语言的小仓库 + 两个工作区同名函数隔离（G0 真实索引验证）。

fixture 写入 ``artifacts/acceptance/canvas/fixtures``（不入 Git，运行时生成）；
测试与验收脚本调用本模块，不提交源码 fixture。
"""
import sys
from pathlib import Path

if len(sys.argv) > 1:
    FIXTURES = Path(sys.argv[1]).resolve()
else:
    FIXTURES = Path(__file__).resolve().parents[1] / "artifacts" / "acceptance" / "canvas" / "fixtures"

PY_SNIPPET = '''"""tiny service module."""


def handler_a():
    """Handle incoming request."""
    return helper_b("x")


def helper_b(payload):
    return {"ok": payload}


class TinyService:
    def __init__(self):
        self.helper_b = helper_b

    def run(self):
        return handler_a()
'''

TS_SNIPPET = '''// tiny gateway module
export function entryPoint() {
  return routeTo("api");
}

function routeTo(target: string) {
  return { target };
}

export class Gateway {
  constructor() {
    this.routeTo = routeTo;
  }
}
'''

MAIN = '''# fixture main
print("hello")
'''


def build_py_workspace(name: str) -> Path:
    root = FIXTURES / name
    root.mkdir(parents=True, exist_ok=True)
    (root / "app.py").write_text(PY_SNIPPET, encoding="utf-8")
    (root / "main.py").write_text(MAIN, encoding="utf-8")
    return root


def build_ts_workspace(name: str) -> Path:
    root = FIXTURES / name
    root.mkdir(parents=True, exist_ok=True)
    (root / "src" / "gateway.ts").parent.mkdir(parents=True, exist_ok=True)
    (root / "src" / "gateway.ts").write_text(TS_SNIPPET, encoding="utf-8")
    (root / "index.ts").write_text('import { entryPoint } from "./src/gateway";\\nentryPoint();\\n', encoding="utf-8")
    return root


if __name__ == "__main__":
    py = build_py_workspace("ws-python")
    ts = build_ts_workspace("ws-typescript")
    print("py:", py)
    print("ts:", ts)