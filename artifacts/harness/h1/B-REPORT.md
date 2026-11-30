# H1 第一波（模块 B）交付报告：Budget 多维聚合 + Execution Guard

> 范围：只写模块 + Migration 11 + 仓储/服务层只读查询 API + 测试。
> 未改 `runtime/session_worker.py`、`adapters/`、`ui/`、`providers/`（另一波的 errors/retry 除外，非本波产出）。
> 未 `git add/commit/push`。未新增第三方依赖。

## 1. 交付物清单

| 文件 | 性质 | 说明 |
|---|---|---|
| `src/agent_workbench/storage/migrations.py` | 修改（追加） | Migration 11，四张新表；既有列未改 |
| `src/agent_workbench/runtime/budget.py` | 修改（追加） | 保留既有 Task 闸门；新增 `UsageAggregationService` |
| `src/agent_workbench/runtime/guard.py` | 新建 | `GuardConfig` / `ExecutionGuard` / `GuardDecision` |
| `src/agent_workbench/application/service.py` | 修改（追加方法） | H1 只读查询与引擎配置 API；既有方法未改 |
| `tests/test_harness_budget.py` | 新建 | 迁移升级、聚合精确匹配、cost 状态、维度映射 |
| `tests/test_harness_guard.py` | 新建 | 重复/循环/步数/只读拦截、开关、检查点、脱敏 |
| `tests/test_memory_policy.py` | 测试断言更新 | 版本号由硬编码 10 改为取 `MIGRATIONS` 最高版本 |

## 2. Migration 11 表结构

只新增表，不修改既有列；`apply_migrations` 版本推进到 11，重复调用幂等（版本仍 11，不重复建表）。

### 2.1 `harness_budget_usage`（每次调用一行，聚合在查询侧）

| 列 | 类型 | 说明 |
|---|---|---|
| `id` | TEXT PK | `hbu_<hex>` |
| `scope_kind` | TEXT | `session` / `task` / `provider` / `model` |
| `scope_id` | TEXT | 作用域标识 |
| `session_id` | TEXT NULL | 关联会话 |
| `task_id` | TEXT NULL | 关联任务 |
| `provider` | TEXT NULL | 供应商 |
| `model` | TEXT NULL | 模型 |
| `input_tokens` | INTEGER | 缺省 0，缺失记 0，不编造 |
| `output_tokens` | INTEGER | 同上 |
| `cache_read_tokens` | INTEGER | 同上 |
| `cache_write_tokens` | INTEGER | 同上 |
| `cost_usd` | REAL NULL | 仅真实带 cost 时写入；否则 NULL |
| `cost_status` | TEXT | `known` / `unknown`（聚合侧派生 `partial`） |
| `requests` | INTEGER | 模型请求次数，默认 1 |
| `at` | TEXT | UTC 毫秒 ISO |

索引：`(scope_kind, scope_id, at)`、`(provider, at)`。

### 2.2 `harness_guard_events`（每次拦截一条）

| 列 | 类型 | 说明 |
|---|---|---|
| `id` | TEXT PK | `hge_<hex>` |
| `session_id` | TEXT NULL | |
| `turn_id` | TEXT NULL | |
| `kind` | TEXT | `repeat_blocked` / `loop_blocked` / `step_limit` |
| `tool_name` | TEXT NULL | |
| `fingerprint` | TEXT | 工具指纹 |
| `count` | INTEGER | 触发时计数 |
| `detail_json` | TEXT | 落库前过 `utils/redact.py` |
| `at` | TEXT | |

索引：`(session_id, turn_id)`。

### 2.3 `harness_checkpoints`（轮内快照）

| 列 | 类型 | 说明 |
|---|---|---|
| `id` | TEXT PK | `hcp_<hex>` |
| `session_id` | TEXT | |
| `turn_id` | TEXT NULL | |
| `step` | INTEGER | 步数 |
| `state_json` | TEXT | redact 后 ≤64KB；超限截断并标 `truncated` |
| `at` | TEXT | |

索引：`(session_id, turn_id, step)`。

### 2.4 `harness_settings`（H0 §4 统一引擎配置）

| 列 | 类型 | 说明 |
|---|---|---|
| `engine` | TEXT | 引擎名，如 `guard` |
| `key` | TEXT | 配置键，如 `policy` |
| `value_json` | TEXT | JSON 文本 |
| `updated_at` | TEXT | |
| PK | `(engine, key)` | |

## 3. Budget 聚合 API（`runtime/budget.py`）

既有 `BUDGET_KEYS`、Task 硬上限、`budget_blocked`、`force_budget`、`TaskBudgetService.evaluate/record/pause` 全部原样保留；新增 API 不改变现有判定顺序。

### 3.1 `UsageAggregationService(repo)`

```python
def record_usage(
    *, scope_kind: str, scope_id: str,
    session_id: str | None = None, task_id: str | None = None,
    provider: str | None = None, model: str | None = None,
    usage: Any, requests: int = 1,
) -> str
```

- 从真实 usage（pydantic-ai `RunUsage`/`RequestUsage` 对象或 dict）读取：
  - `input_tokens` / `input`
  - `output_tokens` / `output`
  - `cache_read_tokens` / `cache_read_input_tokens`
  - `cache_write_tokens` / `cache_write_input_tokens`
  - 字段缺失、None、非数值 → 记 0；负数钳制为 0。**不编造数值。**
- `cost_usd`：仅当 usage 真实带 `cost`/`cost_usd` 且为非负数值 → `cost_status="known"`；否则 `cost_usd=NULL, cost_status="unknown"`。本仓库不内置价格表，多数供应商不返回 cost，落库即 `unknown`。

```python
def usage_summary(scope_kind, scope_id, *, since: str | None = None) -> dict
def usage_by(scope_kind, scope_id, *, group_by: "provider" | "model", since=None) -> dict[str, dict]
def aggregate_scopes(session_id: str) -> dict
```

`usage_summary` 返回：

```python
{
  "scope_kind", "scope_id",
  "input_tokens", "output_tokens",
  "cache_read_tokens", "cache_write_tokens",
  "cost_usd": float | None,
  "cost_status": "known" | "partial" | "unknown",
  "requests": int,
  "by_provider": { ... }, "by_model": { ... },
}
```

`cost_status` 派生规则：本作用域无记录或全 `unknown` → `unknown`（`cost_usd=None`）；全 `known` → `known`；混合 → `partial`（`cost_usd` 为已知部分之和）。

### 3.2 「project 维度」真实处理方式（按现有实体核对）

当前数据模型**没有独立 Project 实体**。`Session` 仅有 `workspace_path` 与 `session_overrides`。因此 `aggregate_scopes` 实际映射三个真实维度：

- `session`：本会话汇总；
- `by_provider`：按供应商分组；
- `by_model`：按模型分组；
- `project`：`available=False`，`reason` 说明无独立 Project 实体；附 `workspace_digest`（`workspace_path` 归一化后 SHA1 前 12 位）与 `override_project`（`session_overrides.project` / `project_id`）作为未来映射线索。**未造 Project 实体。**

## 4. Execution Guard（`runtime/guard.py`）

纯对象 + 仓储/DB 注入；不依赖 `SessionWorker`、adapter、UI。计时可用注入 `clock` 便于测试。

### 4.1 阈值默认值（`GuardConfig`）

| 字段 | 默认 | 含义 |
|---|---|---|
| `enabled` | `True` | `False` 时所有判定直接放行（回滚开关） |
| `checkpoints_enabled` | `True` | 是否写检查点 |
| `max_steps` | `40` | 单轮步数上限 |
| `repeat_tool_threshold` | `3` | 同指纹窗口内重复次数阈值 |
| `no_progress_turns` | `6` | 连续无进展轮次阈值 |
| `repeat_window` | `12` | 重复指纹滚动窗口（秒，真实 `loop.time()`） |

`GuardConfig.from_params(params)` 读取 `params["guard"]`；非法/缺失回退默认；`enabled` 显式 `false` 关闭守护。

### 4.2 判定顺序（`before_tool`）

1. `enabled=False` → 直接 `allow`；
2. 步数 `> max_steps` → `step_limit`；
3. 同指纹在窗口内出现 ≥ `repeat_tool_threshold` 且**上一次结果无进展** → `repeat_blocked`；
4. 连续无进展 ≥ `no_progress_turns` → `loop_blocked`；
5. 否则 `allow`。

**只读工具同样被拦**（重复读同一文件结果未变化同样浪费额度）；`message_zh` 对只读场景给出「已读过/结果未变化，先核对已有结论或换取证角度」的解释。

### 4.3 核心签名

```python
class GuardDecision:
    allowed: bool
    reason: str
    kind: "allow" | "repeat_blocked" | "loop_blocked" | "step_limit"
    count: int
    message_zh: str

class ExecutionGuard:
    @staticmethod
    def tool_fingerprint(tool_name: str, args: dict) -> str
    def before_tool(tool_name, args, *, side_effect: "read"|"write"|"command"|"unknown") -> GuardDecision
    def note_tool_result(fingerprint, *, progressed: bool, summary: str | None = None) -> None
    def note_turn_progress(progressed: bool, *, summary: str | None = None) -> None
    def write_checkpoint(session_id, turn_id, step, state: dict) -> str
    def latest_checkpoint(session_id, turn_id) -> dict | None
    def clear_checkpoints(session_id, turn_id) -> int
```

### 4.4 Canonical 指纹规则

`fingerprint = sha256(tool_name + "\x1f" + canonical_json(args))`

- `canonical_json`：`sort_keys=True`、`separators=(",", ":")`、`ensure_ascii=False`；
- **剔除易变字段**（键名小写匹配）：`timestamp`、`time`、`now`、`nonce`、`uuid`、`uuid4`、`request_id`、`call_id`、`run_id`、`token`、`cache_buster`、`ms`、`epoch`；
- 其余参数原样参与哈希；参数结构变化即指纹变化。

### 4.5 检查点与脱敏

- 状态先过 `redact_obj` 再序列化；
- 超 64KB（`_CHECKPOINT_MAX_BYTES = 64*1024`）截断，`state_json` 包一层 `{"truncated": True, ...}`，并在 `harness_guard_events` 记一条 `allow` 类型的截断事件；
- 每次拦截写一条 `harness_guard_events`，`detail_json` 含 `reason`、`side_effect`、`steps`，落库前脱敏。

## 5. 服务层只读查询 API（`application/service.py`）

统计/诊断数据，不含记忆正文；`detail_json` 已在落库前脱敏。

```python
def harness_budget_summary(scope_kind, scope_id, *, since=None) -> dict
def harness_usage_by(scope_kind, scope_id, *, group_by="provider", since=None) -> dict[str, dict]
def harness_guard_events(session_id=None, turn_id=None, limit=200) -> list[dict]
def harness_guard_settings() -> dict
def update_harness_guard_settings(**changes) -> dict   # 白名单键
def harness_settings_get(engine: str) -> dict
def harness_settings_set(engine: str, key: str, value: Any) -> None
```

`update_harness_guard_settings` 仅接受白名单键：`enabled`、`checkpoints_enabled`、`max_steps`、`repeat_tool_threshold`、`no_progress_turns`、`repeat_window`；持久化到 `harness_settings(engine="guard", key="policy")`。

## 6. 给下一波接线的钩子清单

下一波在 `SessionWorker` / adapter 链路接线时可直接复用：

1. **用量落库**：一轮结束拿到真实 usage 后，调 `UsageAggregationService.record_usage(...)`，按 `session` / `provider` / `model` 各写一行（`task_id` 可选）。
2. **守护实例**：每轮/每 worker 实例化一个 `ExecutionGuard(db, config=GuardConfig.from_params(params), session_id=..., turn_id=...)`；工具调用前 `before_tool(tool_name, args, side_effect=...)`，返回 `allowed=False` 时按 `kind` 走暂停/提示；工具返回后 `note_tool_result(fingerprint, progressed=...)`。
3. **进展信号**：模型输出/工具结果判定是否有新进展，调 `note_turn_progress(progressed)`；guard 自动累计无进展轮次。
4. **检查点**：关键步骤后 `write_checkpoint(session_id, turn_id, step, state)`；恢复时 `latest_checkpoint(...)`；轮次结束 `clear_checkpoints(...)`。
5. **配置读取**：`GuardConfig.from_params` 已支持从 params 注入；UI/设置侧经 `harness_guard_settings()` / `update_harness_guard_settings()` 读写。
6. **诊断展示**：`harness_budget_summary` / `harness_usage_by` / `harness_guard_events` 为只读，可直接供 H6 Harness 中心调用。

## 7. 验收结果

- 全量 `pytest -q`：**273 passed, 1 skipped, 0 failed**（原始输出见 `artifacts/harness/h1/pytest-B.txt`）。
- 迁移：10 版旧库升级到 11，既有 `secrets` 行不丢；重复 `apply_migrations` 幂等，版本仍 11。
- budget：真实 dict/对象 usage 写入后 totals 与分组精确匹配；无 cost → `unknown`/`NULL`；带 cost → `known`；混合 → `partial`。
- guard：同指纹第 3 次 `repeat_blocked` 且 `count==3`；只读工具同样被拦；`max_steps` 触发 `step_limit`；连续无进展触发 `loop_blocked`；`enabled=False` 全放行；检查点写→读→清除，超 64KB 截断且 `truncated=True`；拦截事件在真实库可查；详情脱敏。
- 断言全部读真实 SQLite，无 mock 充当验收依据。

## 8. 边界与未做事项

- 未接线 `session_worker.py`：guard 判定、用量记录尚未进入运行链路（下一波）。
- 未做 Project 维度实体化；当前仅保留 workspace 摘要线索。
- 不内置价格表；cost 仅透传供应商真实返回，缺失即 `unknown`。
- 未新增第三方依赖；未改既有列；未 git add/commit/push。
