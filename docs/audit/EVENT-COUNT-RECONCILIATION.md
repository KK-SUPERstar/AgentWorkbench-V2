# 事件口径对账：52 / 42 / 38 分别是什麼

> 日期：2026-12-01　背景：R0 重校记录 52 种 kind，R1 目录登记 42 种，门禁静态扫描 38 种。
> 三个数字都对，但**不是同一个口径**。本文把差异逐条落到名字和文件行号，避免 R2–R4 误读。

## 1. 三个口径的定义

| 数字 | 口径 | 扫描方式 | 用途 |
|---|---|---|---|
| **52** | 审计快照：源码里所有 `emit("字面量")` 的出现（不区分接收者） | 正则 `emit\(\s*"([a-z_]+)"`，覆盖 `src/agent_workbench` 全树 | R0 的"现状盘点"，含适配器内部流事件 |
| **42** | **EventBus 事件目录**（`events/catalog.py`）：真正进入事件总线、可被订阅/落库的 kind | 人工登记 + AST 校验 | R1 之后唯一权威口径；`critical` / `recovery` / `owner` 都以它为准 |
| **38** | 门禁静态扫描：`event_bus.emit("<字面量>")` 直接调用点去重后的 kind 数 | AST，只认方法名 `emit` | 防"新事件不登记"的自动护栏 |

关系：**42 = 38 + 4**，**52 = 42 + 10**。

## 2. 52 → 42：多出来的 10 个是适配器流事件，不是 EventBus 事件

这 10 个名字全部出现在 `adapters/` 内部，调用的是适配器自己的 `self._emit(...)`（把增量/状态回吐给上层 UI 流的回调），接收者不是 `EventBus`：

| kind | 位置（代表） | 性质 |
|---|---|---|
| `cancelled` | `adapters/codex_native.py:307`、`adapters/pydantic_ai.py:152`、`adapters/web_agent.py:115`、`adapters/web_playwright.py:335` | 适配器流状态 |
| `completed` | `adapters/codex_native.py:368`、`adapters/pydantic_ai.py:252`、`adapters/web_playwright.py:295` | 同上 |
| `status` | `adapters/codex_native.py:333`、`adapters/pydantic_ai.py:202` | 同上 |
| `text_delta` | `adapters/codex_native.py:446`、`adapters/pydantic_ai.py:214`、`:220` | 同上（token 增量） |
| `thread_status` | `adapters/codex_native.py:495` | Codex 线程状态 |
| `turn_completed` | `adapters/codex_native.py:460` | Codex 单轮完成 |
| `approval` | `adapters/codex_native.py:626` | Codex 审批记录 |
| `warning` | `adapters/codex_native.py:473`、`adapters/web_agent.py:190` | 适配器告警 |
| `dom` | `adapters/web_playwright.py:71` | Playwright DOM 快照事件 |
| `login_required` | `adapters/web_playwright.py:132` | 网页需要登录 |

> 这 10 个名字没有、也不应该进 EventBus：它们描述的是"适配器内部流"，落库语义由 `assistant_delta` / `turn_error` / `session_connection` 等真正的总线事件承担。若哪天有代码把它们发给 `EventBus`，门禁会以"未登记事件"直接 FAIL。

## 3. 42 → 38：差 4 个是 `harness_index_*` 的间接发送

`runtime/index_builder.py` 用私有 `_emit(kind, ...)` 统一包了一层异常隔离（`:141`），调用点是字面量：

```
:95   self._emit("harness_index_started", ...)
:126  self._emit("harness_index_completed", ...)
:132  self._emit("harness_index_failed", ...)      # 多行 dict 参数
:139  self._emit("harness_index_progress", ...)
```

门禁的 AST 只把方法名 `emit` 当作总线调用，所以这 4 个在"直接 emit"统计里看不到；它们通过白名单 `ALLOWED_DYNAMIC_EMIT = {("runtime/index_builder.py", "_emit")}` 被承认，并已在目录中登记为可丢的观测事件（`critical=False`）。

## 4. 复现

```powershell
# 42：目录
.\.venv\Scripts\python.exe -c "from agent_workbench.events.catalog import CATALOG; print(len(CATALOG))"

# 38 + 动态白名单 + 未登记检查
.\.venv\Scripts\python.exe scripts\check_boundaries.py

# 52：旧审计快照（只读产物）
Get-Content artifacts\audit\event_kinds.json
```

当前输出：

```
SQL sites: 42  fingerprints: 22
event kinds: 38  unregistered: 0
cycles: 0
RESULT: PASS
```

## 5. 结论与后续规则

- **对外只引用 42**（EventBus 目录）；52 只作历史快照，38 只作门禁扫描值。
- 新增总线事件 → 必须先登记 `events/catalog.py`，否则门禁 FAIL。
- 新增适配器流事件 → 不进目录；若将来需要落库，必须换成已有的总线事件或新登记一个总线 kind，禁止复用适配器名字。
- R2 拆分时若移动 `index_builder` 或 `adapters`，`ALLOWED_DYNAMIC_EMIT` 的路径键必须同步更新（门禁会以 `DYNAMIC EVENT` 报错提醒）。
