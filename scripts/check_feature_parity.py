"""前后端能力对齐门禁（Feature Parity Gate）。

规则（R2-G 门槛，独立于 SQL 门禁，由 ``check_boundaries.py`` 一并调用）：

1. **后端每个路由必须有分类**：``user_action`` / ``configuration`` / ``status`` /
   ``internal`` / ``webhook`` / ``health``。未分类的路由直接失败——默认放行等于没有门禁。
2. **面向用户的分类必须有真实 Flutter 入口**：``user_action`` / ``configuration``
   需要 UI 文件，且该文件里真的存在对应调用；``status`` 至少要有消费方。
3. **豁免只对 ``internal`` / ``webhook`` / ``health`` 开放**，且必须写理由与归属人；
   把 ``/recovery/{id}/effects`` 标成 ``internal`` 会被路径守卫拒绝。
4. **WebSocket 关键事件必须有前端订阅与消费位置**。
5. **已知缺口是身份白名单，不是数量上限**：每条缺口的 ``METHOD /path`` 指纹必须
   出现在 ``known_gaps`` 里；新增缺口、等量替换（删一条登记、加一条新缺口）、
   已修复缺口回归都会失败。修好一条要从白名单里删掉，否则白名单立刻变成陈旧名单。

为什么不做「覆盖率百分比」：覆盖率好看不代表用户点得到。规则只认「这条路由在哪个
Dart 文件里被谁调用」，所以它挡得住「后端加了接口、前端没入口」这种最典型的漂移。

用法::

    python scripts/check_feature_parity.py            # 检查
    python scripts/check_feature_parity.py --json     # 机器可读
    python scripts/check_feature_parity.py --suggest  # 生成初稿（人工审阅后再入库）
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
MANIFEST_REL = Path("docs/audit/feature-parity.json")

KINDS = {"user_action", "configuration", "status", "internal", "webhook", "health"}
INTERACTIVE = {"user_action", "configuration"}
EXEMPT_KINDS = {"internal", "webhook", "health"}
STAGES = {"R2.6", "R3", "R4", "H3", "H4", "H6"}
HTTP_METHODS = {"get", "post", "put", "patch", "delete", "head", "options"}
MIN_REASON = 8

# 路径守卫：把面向用户的接口硬标成 internal 是最常见的绕过手法，这里按路径语义挡。
HEALTH_PATHS = {"/health", "/system/health"}
INTERNAL_PREFIXES = ("/system/", "/internal/", "/events")
WEBHOOK_HINTS = ("/webhook",)


# ---------------------------------------------------------------- data structures


def normalize(path: str) -> str:
    """FastAPI 的 ``{param}`` 与 Dart 的 ``$id`` / ``${id}`` 归一到同一个键。

    路径参数归一化不是装饰：``/recovery/{delivery_id}/effects`` 与
    ``/recovery/${id}/effects`` 必须能被认成同一件事。
    """
    path = path.strip()
    if "?" in path:
        # Dart 的三元表达式也写 ``?``：只有 ``?a=b`` 才当 query 截断。
        head, tail = path.split("?", 1)
        if "=" in tail:
            path = head
    path = re.sub(r"\$\{[^}]*\}", "{}", path)
    path = re.sub(r"\$[A-Za-z_][A-Za-z0-9_]*", "{}", path)
    path = re.sub(r"\{[^}]*\}", "{}", path)
    path = re.sub(r"/+", "/", path)
    if len(path) > 1:
        path = path.rstrip("/")
    return path or "/"


def segments(path: str) -> list[str]:
    return [part for part in normalize(path).split("/") if part]


def template_match(call_segs: list[str], route_segs: list[str]) -> bool:
    """段数相同，每段要么相等，要么任意一侧是 ``{}``。"""
    if len(call_segs) != len(route_segs):
        return False
    return all(c == r or c == "{}" or r == "{}" for c, r in zip(call_segs, route_segs))


@dataclass(frozen=True)
class Route:
    method: str
    path: str
    file: str
    line: int

    @property
    def normalized_key(self) -> str:
        return normalize(self.path)

    @property
    def key(self) -> tuple[str, str]:
        return (self.method, self.normalized_key)

    @property
    def label(self) -> str:
        return f"{self.method} {self.normalized_key}"


@dataclass(frozen=True)
class Call:
    method: str
    raw_path: str
    file: str
    line: int

    @property
    def normalized(self) -> str:
        return normalize(self.raw_path)

    @property
    def key(self) -> tuple[str, str]:
        return (self.method, self.normalized)

    @property
    def label(self) -> str:
        return f"{self.method} {self.normalized}"


@dataclass
class Report:
    routes: list[Route] = field(default_factory=list)
    calls: list[Call] = field(default_factory=list)
    violations: list[str] = field(default_factory=list)
    missing_routes: list[str] = field(default_factory=list)
    missing_pages: list[str] = field(default_factory=list)
    missing_events: list[str] = field(default_factory=list)
    exemptions: list[str] = field(default_factory=list)
    gaps: list[str] = field(default_factory=list)
    new_gaps: list[str] = field(default_factory=list)
    stale_gaps: list[str] = field(default_factory=list)
    known_gap_count: int = 0
    registered_gap_count: int = 0

    @property
    def covered(self) -> int:
        return len(self.routes) - len([item for item in self.missing_routes if not item.startswith("R")])

    @property
    def passed(self) -> bool:
        return not self.violations


# ---------------------------------------------------------------------- scanning


class Layout:
    def __init__(self, root: Path) -> None:
        self.root = Path(root).resolve()
        self.routers = self.root / "src" / "agent_workbench" / "api" / "routers"
        self.app_file = self.root / "src" / "agent_workbench" / "api" / "app.py"
        # Flutter 是历史兼容证据（A12）；当前发布界面是 React Web。
        self.flutter = self.root / "frontend" / "lib"
        self.api_client = self.flutter / "core" / "api_client.dart"
        self.web = self.root / "web" / "src"
        self.web_endpoints = self.web / "api" / "endpoints.ts"

    def rel(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix()


def _router_prefixes(layout: Layout) -> dict[tuple[str, str], str]:
    out: dict[tuple[str, str], str] = {}
    if not layout.routers.exists():
        return out
    for path in sorted(layout.routers.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        for node in tree.body:
            if not isinstance(node, ast.Assign) or not isinstance(node.value, ast.Call):
                continue
            func = node.value.func
            name = getattr(func, "id", None) or getattr(func, "attr", None)
            if name != "APIRouter":
                continue
            prefix = ""
            for kw in node.value.keywords:
                if kw.arg == "prefix" and isinstance(kw.value, ast.Constant):
                    prefix = str(kw.value.value)
            for target in node.targets:
                if isinstance(target, ast.Name):
                    out[(path.stem, target.id)] = prefix
    return out


def _decorated_routes(tree: ast.AST, owner: str, prefix: str, rel: str) -> list[Route]:
    rows: list[Route] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for dec in node.decorator_list:
            if not isinstance(dec, ast.Call) or not isinstance(dec.func, ast.Attribute):
                continue
            method = dec.func.attr
            if method not in HTTP_METHODS and method != "websocket":
                continue
            if getattr(dec.func.value, "id", "") != owner:
                continue
            if not dec.args or not isinstance(dec.args[0], ast.Constant):
                continue
            full = (prefix + str(dec.args[0].value)) or "/"
            rows.append(Route(method.upper(), full, rel, node.lineno))
    return rows


def scan_backend(layout: Layout) -> list[Route]:
    """静态解析路由与 prefix，速度足够快且可注入临时目录做负例。"""
    prefixes = _router_prefixes(layout)
    routes: list[Route] = []
    if layout.routers.exists():
        for path in sorted(layout.routers.glob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8-sig"))
            rel = layout.rel(path)
            for (stem, var), prefix in prefixes.items():
                if stem == path.stem:
                    routes.extend(_decorated_routes(tree, var, prefix, rel))
    if layout.app_file.exists():
        tree = ast.parse(layout.app_file.read_text(encoding="utf-8-sig"))
        routes.extend(_decorated_routes(tree, "app", "", layout.rel(layout.app_file)))
    return sorted(set(routes), key=lambda r: (r.normalized_key, r.method))


CALL_HEAD = re.compile(r"\b(get|post|patch|put|delete)\(")


def _read_dart_literal(line: str, start: int) -> str | None:
    """读一个 Dart 单引号字符串，允许 ``${...}`` 里出现引号与三元表达式。"""
    if start >= len(line) or line[start] != "'":
        return None
    out: list[str] = []
    depth = 0
    i = start + 1
    while i < len(line):
        ch = line[i]
        if depth == 0 and ch == "'":
            return "".join(out)
        if ch == "$" and i + 1 < len(line) and line[i + 1] == "{":
            depth += 1
            out.append("${")
            i += 2
            continue
        if depth > 0:
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
        out.append(ch)
        i += 1
    return None


def dart_literals(text: str) -> list[str]:
    out: list[str] = []
    for line in text.splitlines():
        index = 0
        while True:
            start = line.find("'", index)
            if start < 0:
                break
            literal = _read_dart_literal(line, start)
            if literal is None:
                index = start + 1
                continue
            out.append(literal)
            index = start + len(literal) + 2
    return out


def scan_flutter(layout: Layout) -> list[Call]:
    calls: list[Call] = []
    if not layout.flutter.exists():
        return calls
    for path in sorted(layout.flutter.rglob("*.dart")):
        text = path.read_text(encoding="utf-8-sig")
        rel = layout.rel(path)
        for lineno, line in enumerate(text.splitlines(), 1):
            if line.strip().startswith("//"):
                continue
            for match in CALL_HEAD.finditer(line):
                pos = match.end()
                while pos < len(line) and line[pos] == " ":
                    pos += 1
                literal = _read_dart_literal(line, pos)
                if literal is None or not literal.startswith("/"):
                    continue
                calls.append(Call(match.group(1).upper(), literal, rel, lineno))
    return calls


METHOD_DECL = re.compile(r"(?:Future|Stream)<.+?>\s+(\w+)\s*\(")


TS_CALL_HEAD = re.compile(r"\b(?:api)?(?:get|post|patch|put|delete)\s*\(")


def _read_ts_literal(line: str, start: int) -> str | None:
    """读一个 TS 字符串字面量（单引号 / 双引号 / 反引号）。"""
    if start >= len(line) or line[start] not in "'\"`":
        return None
    quote = line[start]
    out: list[str] = []
    i = start + 1
    while i < len(line):
        ch = line[i]
        if ch == "\\" and i + 1 < len(line):
            out.append(line[i + 1])
            i += 2
            continue
        if ch == quote:
            return "".join(out)
        out.append(ch)
        i += 1
    return None


def ts_literals(text: str) -> list[str]:
    out: list[str] = []
    for line in text.splitlines():
        index = 0
        while True:
            positions = [line.find(q, index) for q in "'\"`"]
            positions = [p for p in positions if p >= 0]
            if not positions:
                break
            start = min(positions)
            literal = _read_ts_literal(line, start)
            if literal is None:
                index = start + 1
                continue
            out.append(literal)
            index = start + len(literal) + 2
    return out


def scan_react(layout: Layout) -> list[Call]:
    """A12：React Web 是当前发布界面，页面/查询里的路由调用同样算真实入口。"""
    calls: list[Call] = []
    if not layout.web.exists():
        return calls
    for path in sorted(layout.web.rglob("*.ts*")):
        if path.name.endswith(".test.ts") or path.name.endswith(".test.tsx"):
            continue
        text = path.read_text(encoding="utf-8-sig")
        rel = layout.rel(path)
        for lineno, line in enumerate(text.splitlines(), 1):
            if line.strip().startswith("//"):
                continue
            for match in TS_CALL_HEAD.finditer(line):
                pos = match.end()
                while pos < len(line) and line[pos] == " ":
                    pos += 1
                literal = _read_ts_literal(line, pos)
                if literal is None or not literal.startswith("/"):
                    continue
                calls.append(Call(match.group(0).split("(")[0].upper(), literal, rel, lineno))
    return calls


def scan_web_api_methods(layout: Layout) -> dict[str, tuple[str, str]]:
    """``web/src/api/endpoints.ts`` 的导出函数/对象方法 → (verb, normalized path)。"""
    if not layout.web_endpoints.exists():
        return {}
    text = layout.web_endpoints.read_text(encoding="utf-8-sig")
    out: dict[str, tuple[str, str]] = {}
    # export function name(...) { ... http.verb('path') ... }
    pattern = re.compile(
        r"export\s+(?:async\s+)?function\s+(\w+)\s*\([^)]*\)[^{]*\{([\s\S]{0,400}?)\n\}",
    )
    for match in pattern.finditer(text):
        name, body = match.group(1), match.group(2)
        verb_match = re.search(r"\b(get|post|patch|put|delete)\s*\(", body, re.IGNORECASE)
        path_match = re.search(r"['\"`]([^'\"`]*)['\"`]", body)
        if verb_match and path_match:
            out[name] = (verb_match.group(1).upper(), normalize(path_match.group(1)))
    # 对象字面量方法：name: (args) => http.verb<T>(... 'path' ...)（泛型里可能含 >，
    # 且参数与路径可能分行；用非贪婪匹配到动词后的第一个字符串字面量）。
    arrow = re.compile(
        r"\b(\w+):\s*(?:async\s*)?\([^)]*\)\s*=>\s*http\.(get|post|patch|put|del|delete)[^'\"`]*['\"`]([^'\"`]*)['\"`]",
    )
    for match in arrow.finditer(text):
        name, verb, path = match.group(1), match.group(2).upper(), match.group(3)
        if verb == "DEL":
            verb = "DELETE"
        if name not in out:
            out[name] = (verb, normalize(path))
    return out


def scan_api_client_methods(layout: Layout) -> dict[str, tuple[str, str]]:
    """``ApiClient`` 方法名 → (verb, normalized path)。

    页面通常调 ``api.tasks()`` 而不是直接拼路径；没有这层映射，「有没有入口」
    就只能靠人肉判断。
    """
    if not layout.api_client.exists():
        return {}
    text = layout.api_client.read_text(encoding="utf-8-sig")
    decls = [(m.start(), m.group(1)) for m in METHOD_DECL.finditer(text)]
    out: dict[str, tuple[str, str]] = {}
    for index, (start, name) in enumerate(decls):
        end = decls[index + 1][0] if index + 1 < len(decls) else len(text)
        match = re.search(r"\b(get|post|patch|put|delete)\(\s*'([^']*)'", text[start:end])
        if match:
            out[name] = (match.group(1).upper(), normalize(match.group(2)))
    return out


# ---------------------------------------------------------------------- manifest


def load_manifest(path: Path) -> dict:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _entry_key(entry: dict) -> tuple[str, str]:
    return (str(entry.get("method", "")).upper(), normalize(str(entry.get("path", ""))))


def _reason_ok(entry: dict, name: str = "reason") -> bool:
    return len(str(entry.get(name) or "").strip()) >= MIN_REASON


def _kind_allowed_for_path(kind: str, path: str) -> bool:
    path = normalize(path)
    if kind == "health":
        return path in HEALTH_PATHS or path.endswith("/health")
    if kind == "webhook":
        return any(hint in path for hint in WEBHOOK_HINTS)
    if kind == "internal":
        return any(path == prefix.rstrip("/") or path.startswith(prefix) for prefix in INTERNAL_PREFIXES)
    return True


# --------------------------------------------------------------------- evaluation


def _route_called_in(text: str, route: Route, api_methods: dict[str, tuple[str, str]]) -> bool:
    """文本里是否出现这条路由：写了路径字面量，或调了映射到它的封装方法。"""
    if not text:
        return False
    route_segs = segments(route.path)
    for name, (verb, path) in api_methods.items():
        if verb == route.method and template_match(segments(path), route_segs):
            if re.search(rf"\b{re.escape(name)}\s*\(", text):
                return True
    for literal in dart_literals(text) + ts_literals(text):
        if not literal.startswith("/"):
            continue
        if template_match(segments(literal), route_segs):
            return True
    return False


METHOD_BODY = re.compile(r"(?:Future|Stream|void|String|bool|int|double|Map|List)[^\n]*?\b{name}\s*\(")


def _method_bodies(files: dict[str, str], name: str) -> list[str]:
    pattern = re.compile(METHOD_BODY.pattern.replace("{name}", re.escape(name)))
    bodies: list[str] = []
    for text in files.values():
        for match in pattern.finditer(text):
            tail = text[match.end():]
            nxt = re.search(r"\n  (?:Future|Stream|void|String|bool|int|double|Map|List)\S*[^\n]*\(", tail)
            bodies.append(tail[: nxt.start()] if nxt else tail)
    return bodies


def _bridge_ok(layout: Layout, route: Route, via: str, api_methods: dict[str, tuple[str, str]]) -> bool:
    """``via`` 证据链：页面调 store 方法，store 方法里确实打了这条路由。

    没有这一层，「ui 文件里随便写个方法名」就能把缺口洗成已接入。
    """
    if not via:
        return False
    texts = {
        layout.rel(path): path.read_text(encoding="utf-8-sig")
        for path in list((layout.flutter / "core").rglob("*.dart")) + list((layout.flutter / "ui").rglob("*.dart"))
    }
    bodies = _method_bodies(texts, via)
    return any(_route_called_in(body, route, api_methods) for body in bodies)


def evaluate(layout: Layout, manifest_path: Path) -> Report:
    report = Report()
    report.routes = scan_backend(layout)
    # A12：Flutter 调用是历史兼容证据，React Web 调用是当前发布界面的真实入口。
    report.calls = scan_flutter(layout) + scan_react(layout)
    manifest = load_manifest(manifest_path)
    if not manifest:
        report.violations.append(f"manifest missing: {manifest_path}")
        return report

    entries = list(manifest.get("routes") or []) + list(manifest.get("exemptions") or [])
    by_key = {_entry_key(entry): entry for entry in entries}
    registered: dict[tuple[str, str], dict] = {
        _entry_key(item): item for item in (manifest.get("known_gaps") or [])
    }
    report.registered_gap_count = len(registered)

    api_methods = dict(scan_api_client_methods(layout))
    api_methods.update(scan_web_api_methods(layout))
    text_cache: dict[str, str] = {}

    def file_text(rel: str) -> str:
        if rel not in text_cache:
            path = layout.root / rel
            text_cache[rel] = path.read_text(encoding="utf-8-sig") if path.exists() else ""
        return text_cache[rel]

    seen: set[tuple[str, str]] = set()
    detected: dict[tuple[str, str], str] = {}

    for route in report.routes:
        seen.add(route.key)
        entry = by_key.get(route.key)
        if entry is None:
            report.violations.append(f"unclassified route: {route.label} ({route.file}:{route.line})")
            continue

        kind = str(entry.get("kind") or "").strip()
        if kind not in KINDS:
            report.violations.append(f"unknown kind '{kind}' for {route.label}")
            continue

        forced = str(entry.get("forced_kind_reason") or "").strip()
        if kind in EXEMPT_KINDS and not _kind_allowed_for_path(kind, route.path) and len(forced) < MIN_REASON:
            report.violations.append(
                f"kind '{kind}' does not fit path {route.label}; a forced_kind_reason is required"
            )

        gap = str(entry.get("gap") or "").strip()
        if gap:
            detected[route.key] = gap
            stage = str(entry.get("stage") or "").strip()
            if stage not in STAGES:
                report.violations.append(f"gap {gap} on {route.label} has invalid stage '{stage}'")
            reason = str(entry.get("gap_reason") or entry.get("reason") or "").strip()
            if len(reason) < MIN_REASON:
                report.violations.append(f"gap {gap} on {route.label} has no reason")
            report.gaps.append(f"{gap:8s} {route.label:52s} {stage:5s} {reason}")
            if str(entry.get("ui") or "").strip():
                report.violations.append(f"{route.label} is a known gap but also claims a ui entry")
            report.missing_routes.append(f"{gap:8s} {kind:12s} {route.label}")
            continue

        if kind in EXEMPT_KINDS:
            if not _reason_ok(entry):
                report.violations.append(f"exemption without reason: {route.label}")
            if not str(entry.get("owner") or "").strip():
                report.violations.append(f"exemption without owner: {route.label}")
            report.exemptions.append(
                f"{kind:9s} {route.label:52s} {str(entry.get('owner') or ''):16s} {entry.get('reason') or ''}"
            )
            continue

        ui = str(entry.get("ui") or "").strip()
        if not ui:
            report.violations.append(f"{kind} route has no UI entry: {route.label} ({route.file}:{route.line})")
            report.missing_routes.append(f"{'-':8s} {kind:12s} {route.label}")
            continue
        # A12：发布界面是 React Web（web/src/**）；frontend/lib/ui/ 作为历史兼容证据保留。
        if kind in INTERACTIVE and not (
            ui.startswith("frontend/lib/ui/") or ui.startswith("web/src/")
        ):
            report.violations.append(
                f"{kind} route must bind a page under web/src/ (or legacy frontend/lib/ui/): "
                f"{route.label} -> {ui}"
            )
            report.missing_pages.append(f"{route.label} -> {ui} (not a UI file)")
            continue
        if not (layout.root / ui).exists():
            report.violations.append(f"ui file missing for {route.label}: {ui}")
            report.missing_pages.append(f"{route.label} -> {ui} (file not found)")
            continue
        via = str(entry.get("via") or "").strip()
        direct = _route_called_in(file_text(ui), route, api_methods)
        if not direct and via:
            direct = re.search(rf"\.{re.escape(via)}\s*\(", file_text(ui)) is not None and _bridge_ok(
                layout, route, via, api_methods
            )
        if not direct:
            report.violations.append(f"ui file has no call for {route.label}: {ui}")
            report.missing_pages.append(f"{route.label} -> {ui} (no call)")

    for key, entry in by_key.items():
        if key not in seen:
            report.violations.append(f"manifest entry has no backend route: {key[0]} {key[1]}")

    # WebSocket 关键事件：订阅与消费位置都要落在一个真实文件里。
    critical = [str(item) for item in manifest.get("critical_events") or []]
    event_entries = {str(item.get("kind")): item for item in manifest.get("events") or []}
    for kind in critical:
        entry = event_entries.get(kind)
        if not entry:
            report.missing_events.append(f"{kind} (no consumer declared)")
            report.violations.append(f"critical ws event has no consumer: {kind}")
            continue
        consumer = str(entry.get("consumer") or "").strip()
        if not consumer or not (layout.root / consumer).exists():
            report.missing_events.append(f"{kind} -> {consumer or 'empty'}")
            report.violations.append(f"critical ws event consumer missing: {kind} -> {consumer or 'empty'}")
            continue
        if kind not in file_text(consumer):
            report.missing_events.append(f"{kind} -> {consumer} (not handled)")
            report.violations.append(f"critical ws event not handled in {consumer}: {kind}")

    # 动态调用：静态解析不出唯一路径的前端调用，必须显式登记映射。
    dynamic = manifest.get("dynamic_calls") or []
    declared = {str(item.get("call") or "").strip() for item in dynamic}
    declared_routes = {normalize(str(r)) for item in dynamic for r in (item.get("routes") or [])}
    route_by_key = {route.key: route for route in report.routes}
    known_routes = {route.normalized_key for route in report.routes}

    for call in report.calls:
        exact = [route for route in report.routes if route.method == call.method and route.key == call.key]
        hits = exact or [
            route
            for route in report.routes
            if route.method == call.method and template_match(segments(call.raw_path), segments(route.path))
        ]
        if len(hits) == 1:
            # 精确命中优先；唯一命中一条模板也算已解析（前端也用占位符是正常的）。
            continue
        key = f"{call.method} {call.normalized}"
        if key in declared or call.label in declared:
            continue
        detail = ", ".join(route.label for route in hits) or "no backend route"
        report.violations.append(f"ui call not mapped: {key} ({call.file}:{call.line}) -> {detail}")

    for item in dynamic:
        for raw in item.get("routes") or []:
            if normalize(str(raw)) not in known_routes:
                report.violations.append(f"dynamic_calls points at unknown route: {raw}")

    # 缺口身份白名单：指纹集合必须与当前缺口一一对应。
    report.known_gap_count = len(detected)
    if not registered and detected:
        report.violations.append(
            "known_gaps whitelist is missing: every existing gap must be registered by identity"
        )
    for key in sorted(detected):
        label = f"{key[0]} {key[1]}"
        if key not in registered:
            report.new_gaps.append(label)
            report.violations.append(
                f"new capability gap: {label} (fix it, or register the exact fingerprint after review)"
            )
            continue
        declared_id = str(registered[key].get("gap") or "").strip()
        if declared_id and declared_id != detected[key]:
            report.violations.append(
                f"gap id mismatch for {label}: route says {detected[key]}, whitelist says {declared_id}"
            )
    for key in sorted(set(registered) - set(detected)):
        label = f"{key[0]} {key[1]}"
        report.stale_gaps.append(label)
        report.violations.append(
            f"baseline gap no longer detected: {label} — remove it from known_gaps, "
            "otherwise a future regression would be indistinguishable from the fix"
        )

    del route_by_key, declared_routes
    return report


# ------------------------------------------------------------------------ output


def render(report: Report) -> str:
    lines = [
        f"routes: {len(report.routes)}  ui calls: {len(report.calls)}  "
        f"known gaps: {report.known_gap_count} detected / {report.registered_gap_count} registered",
        f"missing routes: {len(report.missing_routes)}  missing pages: {len(report.missing_pages)}  "
        f"missing event consumers: {len(report.missing_events)}  exemptions: {len(report.exemptions)}",
    ]
    for title, items in (
        ("MISSING ROUTE (no UI entry)", report.missing_routes),
        ("MISSING PAGE", report.missing_pages),
        ("MISSING EVENT CONSUMER", report.missing_events),
        ("EXEMPTION", report.exemptions),
        ("KNOWN GAP", report.gaps),
        ("NEW GAP (not in whitelist)", report.new_gaps),
        ("STALE WHITELIST ENTRY", report.stale_gaps),
        ("VIOLATION", report.violations),
    ):
        if not items:
            continue
        lines.append(f"  -- {title}")
        lines.extend(f"    {item}" for item in items)
    lines.append("RESULT: " + ("PASS" if report.passed else f"FAIL ({len(report.violations)} violations)"))
    return "\n".join(lines)


def to_json(report: Report) -> dict:
    return {
        "routes": len(report.routes),
        "flutter_calls": len(report.calls),
        "known_gaps": report.known_gap_count,
        "registered_gaps": report.registered_gap_count,
        "new_gaps": report.new_gaps,
        "stale_gaps": report.stale_gaps,
        "missing_routes": report.missing_routes,
        "missing_pages": report.missing_pages,
        "missing_event_consumers": report.missing_events,
        "exemptions": report.exemptions,
        "gaps": report.gaps,
        "violations": report.violations,
        "passed": report.passed,
    }


# ----------------------------------------------------------------------- suggest


def suggest_kind(method: str, path: str) -> str:
    path = normalize(path)
    if path.endswith("/health"):
        return "health"
    if "/webhook" in path:
        return "webhook"
    if method == "GET":
        return "status"
    if any(
        token in path
        for token in (
            "/settings",
            "/accounts",
            "/agents",
            "/models",
            "/subscriptions",
            "/grants",
            "/members",
            "/inherit",
            "/prune",
        )
    ):
        return "configuration"
    return "user_action"


def suggest(layout: Layout) -> dict:
    """生成初稿：只给分类与是否已有调用，缺口编号留空待人工登记。"""
    routes = scan_backend(layout)
    calls = scan_flutter(layout)
    api_methods = scan_api_client_methods(layout)
    api_paths = [(verb, path, name) for name, (verb, path) in api_methods.items()]
    rows = []
    for route in routes:
        hit = any(
            verb == route.method and template_match(segments(path), segments(route.path))
            for verb, path, _ in api_paths
        )
        entry: dict = {
            "method": route.method,
            "path": route.normalized_key,
            "kind": suggest_kind(route.method, route.path),
        }
        if hit:
            entry["ui"] = ""
            entry["ui_method"] = next(
                (name for verb, path, name in api_paths if verb == route.method and template_match(segments(path), segments(route.path))),
                "",
            )
        rows.append(entry)
    return {"route_count": len(routes), "flutter_calls": len(calls), "routes": rows}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Feature parity gate (backend routes vs Flutter entries)")
    parser.add_argument("--root", type=Path, default=None)
    parser.add_argument("--manifest", type=Path, default=None)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--suggest", action="store_true")
    args = parser.parse_args(argv)

    layout = Layout(args.root or REPO)
    manifest_path = args.manifest or (layout.root / MANIFEST_REL)

    if args.suggest:
        print(json.dumps(suggest(layout), ensure_ascii=False, indent=1))
        return 0

    report = evaluate(layout, manifest_path)
    if args.json:
        print(json.dumps(to_json(report), ensure_ascii=False, indent=1))
    else:
        print(render(report))
    return 0 if report.passed else 1


if __name__ == "__main__":
    sys.exit(main())
