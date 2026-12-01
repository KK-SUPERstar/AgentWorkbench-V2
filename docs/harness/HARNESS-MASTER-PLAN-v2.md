# AgentWorkbench Harness Engine 统一开发总纲 v2

> 版本：v2.0　编制日期：2026-12-01
> 基线：分支 `feature/flutter-migration`，HEAD `25cd5de`（H2 收尾片）
> 取代：`docs/harness/H0-AUDIT-AND-PLAN.md`（v1，基线 `dde077b`）。v1 保留为历史，不再作为执行依据。
> 关联输入：`docs/harness/STATUS-20261130.md`（H1 冻结）、`docs/harness/H2-STATUS-20261201.md`（H2 交付与证据）、`docs/audit/BACKEND-ARCHITECTURE-AUDIT-2026-12-01.md`（后端架构审计）、`docs/migration/*`（Flutter 迁移）。

## 0. 总纲定位与三条不可动摇的约束

本文件是八大引擎建设的**唯一执行纲领**。八大引擎完整范围与 `H0–H7` 阶段编号**全部保留、不得缩减**；v2 只做三件事：把前端基线从 PySide6 改为 Flutter、在 H2 与 H3 之间插入 `R1–R4` 后端架构治理、把平台级 Hook System 从"暂缓项"提升为统一基础设施。

沿用 v1 的三条硬约束：

1. **不允许第二套调度/状态机**：所有新能力挂在 `SessionWorker → Adapter → Tool` 既有链路上。
2. **不允许模拟数据充当前端指标**：无真实数据源一律显示「未知」并注明原因。
3. **外部 Adapter 不可控项必须标「不支持」**，不得给出假开关。

新增三条（v2）：
4. **单一所有权**：每个能力只有一个"所有者模块"，其余模块只能调用，不得平行实现（见 §2）。
5. **能力保真**：H1、H2 已交付的行为（§9 清单）在 R 阶段与后续阶段不得退化，任何退化视为阻断性缺陷。
6. **前后端同步交付**：任何面向用户的能力，必须同时具备后端逻辑、API、WebSocket 推送、Flutter 状态管理、可操作界面与真实运行验收；**前端未接入的能力不得判定为已交付**（细则见 §0.1）。

## 0.1 前后端同步建设与功能可达性（v2.1 新增，强制）

过去 H1、H2 出现过"后端能力已上线、前端仍无入口"的偏差（如 Harness 预算总览、引擎级设置、副作用明细）。从 R2 起，这类偏差按**缺陷**处理，不再按"下一阶段补 UI"处理。

**六项同步要求（缺一不可）**：

| # | 层面 | 判定标准 |
|---|---|---|
| 1 | 后端逻辑 | 能力有唯一所有者模块，含失败/边界分支与单元测试 |
| 2 | API | 路由已注册、请求/响应有契约测试；无 SQL 直接泄漏到路由 |
| 3 | WebSocket | 状态变化有事件推送（或明确"仅轮询"并在文档登记原因）；Flutter 侧有 `case` 处理 |
| 4 | Flutter 状态管理 | `AppStore` 有对应字段/方法，断线重连后能自愈（不是一次性 push） |
| 5 | 交互界面 | 有真实入口（页面/弹窗/状态条）、加载态、空态、错误态；**禁止占位页面与模拟指标** |
| 6 | 真实运行验收 | 在真实后端 + 真实桌面上完成一次端到端操作，并留存事件序列证据 |

**五态标记**（每阶段必须更新能力矩阵，取值只有这五个）：

- `已接入`：六项全满足。
- `部分接入`：有入口但缺只读/写回/异常反馈之一。
- `无入口`：后端可用，前端没有任何可操作入口。
- `仅内部基础设施`：本就不面向用户（如事件目录、SQL 门禁），**不要求**建页面。
- `外部 Adapter 不支持`：能力受第三方限制（见 §4），前端必须显示"不支持"而非假开关。

**硬规则**：

1. 阶段冻结门禁新增 **F15 前后端可达性**：本阶段新增/变更的每个能力，必须在能力矩阵里标 `已接入` 或被显式判定为 `仅内部基础设施` / `外部 Adapter 不支持`；出现 `无入口` 即阻断冻结。
2. **前端未接入 = 未交付**：不得在状态文档、验收报告、里程碑里写成"已完成"。
3. **禁止占位与假数据**：无数据源显示「未知」+ 原因；不得用 mock 数字、假进度条、空壳页面充数。
4. **R1–R4 例外边界**：架构治理阶段不强制为纯内部重构新增页面，但**必须保证现有前端功能不退化**（`flutter analyze` 0 error/0 warning、`flutter test` 全绿、F13 全绿）；若重构改变了前端可见行为，必须同步改 UI 并验收。
5. **H6 重新定义**（见 §5.2）：H6 不再是"首次开发前端"，而是**统一整合、交互优化、设计规范统一、完整联调**。八大引擎的导航结构与各引擎真实功能，随引擎开发逐段建设，H6 只做收口。

**统一 Harness 管理中心导航（提前规划，随引擎生长）**：

```
Harness 管理中心
├─ 总览（性能/请求/成本/异常聚合）          ← 已有数据即可先建真实总览
├─ 工具引擎（能力矩阵 / 权限 / 调用账本）    ← H2 已有，R2 后补入口
├─ 文件智能（索引状态 / 读取建议 / 范围）    ← H2 已有，状态栏之外补详情页
├─ 执行保障（守卫策略 / 阻断事件 / 恢复）    ← H1 已有，设置页已有部分
├─ 预算（四类上限 / 用量 / 触发记录）        ← H1 已有，缺总览
├─ 上下文（窗口占用 / 压缩记录）             ← H3 建设时同生
├─ 缓存（命中率 / 失效原因 / 稳定前缀）      ← H3 建设时同生
├─ 规划（DAG / 节点状态 / 接管）             ← H4 建设时同生
└─ 模型路由（注册 / 健康 / 匹配 / 故障转移） ← H5 建设时同生
```

规则：**每个分区在该引擎交付的同一次提交里必须有真实入口**；未建设的引擎在导航中不出现（或显示"未启用"+ 原因），不得先放空壳页。

## 1. v1 → v2 变更清单

| # | 变更 | v1 描述 | v2 描述 | 依据 |
|---|---|---|---|---|
| 1 | 前端技术栈 | H6「Harness 管理中心（PySide6）」 | **H6「Harness 管理中心（Flutter）」**；H1 四层错误卡、H2 状态栏/设置页均已在 Flutter 落地 | `bc14190` 删除旧 PySide6 GUI；`frontend/` 为唯一前端；`flutter build windows --release` 通过 |
| 2 | 独立会话窗口 | v1 在 H6 要求「主窗口与 FocusWindow」 | **标记为延期项**，交付阶段 `D1`（见 §7）；当前 Flutter 为单窗口 + 侧栏 + Inspector | FocusWindow 随 PySide6 一并删除（`bc14190`），Flutter 多窗口能力未启用 |
| 3 | 架构治理 | 无独立阶段，仅在 v1 §6 提到「与 R1/R2 重叠」 | **在 H2 冻结与 H3 之间插入 R1–R4**，作为 H3 的前置门禁 | 审计报告 §9：R1 是其余三段前置，且 `application/service.py`、`runtime/session_worker.py` 已是 H3/H4 的最大阻力 |
| 4 | Hook System | v1 §4 未列；H2 只有官方 `Hooks.after_tool_execute` 观察位 | **纳入统一基础设施**：R3 落骨架（注册表 + 执行点 + 隔离 + 审计），H3–H5 逐引擎接线 | 审计报告 §6.6「Hook System 事实澄清：不存在」；H2 已验证官方 Hooks 可拦截 `read_file` 且不改返回值 |
| 5 | 延期项归属 | 分散在 H2/H6 段落 | 统一登记为 §7，每项给出**阶段 / 依赖 / 验收 / 回滚点** | 防止"暂缓"变成"遗忘"或"重复立项" |
| 6 | 防退化 | 无 | 新增 §9 能力保真清单 + 每阶段回归门禁 | H1/H2 已有 305+10 条测试，重构期必须常绿 |
| 7 | 前后端可达性 | 只要求"有后端能力"，前端常在后续阶段补 | **新增 §0.1 强制约束 + F15 门禁 + 能力矩阵五态标记**；H6 改为整合阶段 | H1/H2 存在 `.harness/budget`、`/harness/settings/{engine}`、`/recovery/{id}/effects` 等无入口能力 |

**范围声明**：v2 不删除八大引擎的任何能力项，只调整交付顺序与实现载体。MCP 实际执行、Skills 运行时、tree-sitter、独立会话窗口四项仍属正式交付范围，只是排在 R 阶段之后，见 §7。

## 2. 两条主线与所有权边界（防重复建设）

当前存在两条并行主线，必须显式分工，否则必然重复建设：

| 主线 | 目标 | 载体 | 允许改动 |
|---|---|---|---|
| **A. Harness 八引擎** | 新增能力（预算、守卫、索引、上下文、缓存、规划、路由、管理中心） | `tools/`、`runtime/`（新增模块）、`providers/`、`frontend/` | 只能**新增**模块与在既定扩展点接线 |
| **B. 后端架构治理 R1–R4** | 拆门面、收敛状态写入、事件目录、调度显式化、记忆/配置单源 | `application/`、`runtime/`、`events/`、`ports/`、`storage/` | 只能**搬移与等价重构**，不得新增业务能力 |

**扩展点（A 只能从这里进，B 负责把这些点做干净）：**

| 扩展点 | 现状 | 所有者 |
|---|---|---|
| 工具装配 | `tools/registry.py` `for_session()` | A（H2 已交付） |
| 工具执行钩子 | `tools/middleware.py` `ToolMiddleware.after` + 官方 `pydantic_ai.capabilities.Hooks` | A（H2）+ 基础设施（R3 扩展） |
| 事件发射 | `runtime/events.py` → `EventBus.emit` | B（R1 目录、R3 异步管道） |
| 预算结算 | `runtime/budget.py` `evaluate/record` | A（H1） |
| 执行守卫 | `runtime/guard.py` `before_tool/note_tool_result` | A（H1） |
| 索引构建 | `runtime/index_builder.py` `IndexBuildCoordinator` | A（H2） |
| 会话执行 | `runtime/session_worker.py` | B（R2 拆 `TurnLifecycle` / `ExecutionPipeline`） |
| 应用门面 | `application/service.py` | B（R2 拆 6 服务 + 组合根） |

**冲突裁决规则：**

1. 同一行为若 A 需要新写一遍，先在 §2 扩展点表登记；登记不到扩展点，说明该能力应并入 B 的结构改造，A 不得私自加钩子。
2. B 重构期间 A 暂停对同一文件的并行改动；以 `git log -- <file>` 与在途分支为准，先合者赢，后合者 rebase。
3. 任何"顺手重构"越界即视为违规提交，必须拆分。

## 3. 八大引擎能力矩阵（2026-12-01 现状逐项核对）

图例：✅ 已实现　🟡 部分实现　❌ 未实现　⚠️ 外部 Adapter 不可控　🚫 已冻结延后（见 §7）

### 3.1 Context Engine（所有者：`runtime/agent_builder.py` + `runtime/conversation.py`；阶段 H3）

| 能力 | v1 | 现状 | 证据 | 归属 |
|---|---|---|---|---|
| 上下文窗口识别 | ✅ | ✅ | `ModelConfig.context_limit`、`providers/specs.py` | — |
| 历史压缩 | ✅ | ✅ | `TieredCompaction(...)` in `runtime/agent_builder.py` | — |
| 上下文持久化 | ✅ | ✅ | `runtime/conversation.py`（官方 `SqliteConversationStore`） | — |
| Token 统计（请求前本地估算） | ❌ | ❌ | 仅透传 usage | H3 |
| 请求前预算闸门 | ❌ | ❌ | 无「预计 token > 窗口」拦截 | H3 |
| 滚动摘要层 | 🟡 | 🟡 | 只有压缩时汇总 | H3 |
| 任务状态保留 | 🟡 | 🟡 | `deps.memory_context` 注入 | H4（结构化交接） |
| 按需加载 | ❌ | ❌ | 无按需取证层 | H3 |
| 工作空间隔离 | ✅ | ✅ | 会话级 deps + 工作区根校验 | — |
| 断点恢复 | 🟡 | 🟡 | `mark_interrupted`；无上下文快照 | H3 |
| 发送视图 / 完整历史分离 | ❌ | ❌ | 单一 ConversationStore | H3 |

### 3.2 Tool Engine（所有者：`tools/registry.py`；阶段 H2 已交付主体）

| 能力 | v1 | 现状 | 证据 | 归属 |
|---|---|---|---|---|
| 工具注册表 | 🟡 | ✅ | `ToolSpec`（permission/side_effect/cacheable/timeout_s/parallel_safe/capability/source/executable/boundary）+ `for_session()` | — |
| 能力发现 | ❌ | ✅ | `GET /harness/tools`：`counts{registered, executable, local_executable, sources, unavailable_sources}` | — |
| 参数校验 | ✅ | ✅ | pydantic-ai schema | — |
| 权限检查 | ✅ | ✅ | 工具内判 `deps.permissions` + `for_session` 门控 | — |
| 按需加载 | ❌ | 🟡 | `for_session` 按会话权限/协作角色裁剪，仍未按任务动态加载 | H4 |
| 安全并行 | ⚠️ | ✅ | 进程级 `Semaphore(DEFAULT_MAX_PARALLEL_TOOLS=4)`，`parallel_safe=False` 串行 | — |
| 统一超时取消 | 🟡 | ✅ | `ToolSpec.timeout_s` + `build_callable()` 包装 | — |
| 结构化结果 | ✅ | ✅ | 统一 JSON | — |
| 日志精简 + 原始结果附件 | ✅ | ✅ | `_truncate` + `_save_attachment` + `_prune_attachments(keep=20/工具)` | — |
| 调用审计 | ✅ | ✅ | `tool_calls` + `execution_events` | — |
| 异常恢复分类 | 🟡 | ✅ | `providers/errors.py`（≥21 类）+ `runtime/guard.py` | — |
| MCP 统一管理 | ⚠️ | 🟡 | `mcp:agent-workbench` **已登记**（stdio，`read_file(max_bytes)`），未接入实际执行 → §7 D3 | D3 |
| Skills 统一管理 | ⚠️ | 🚫 | `skills` 来源 `executable=false`、"仓库内尚无运行时" → §7 D4 | D4 |
| 重复读取检测 | ❌ | ✅ | `tools/middleware.py` + `file_reads` 账本 + `harness_file_read_advice`（默认仅提示） | — |

### 3.3 File Intelligence（所有者：`tools/file_index.py` + `file_tools.py`；阶段 H2 已交付主体）

| 能力 | v1 | 现状 | 证据 | 归属 |
|---|---|---|---|---|
| 文件读写/列目录/搜索 | ✅ | ✅ | 官方 `FileSystem` + `WindowsWorkspace` | — |
| 项目文件索引 | ❌ | ✅ | SQLite FTS5 + bm25 + snippet；实测 559 文件 / 6177 符号 / 4.7s | — |
| 增量更新 / 版本检测 / Hash | 🟡 | ✅ | `mtime_ns + size` 判定，`文件头 hash = sha256(bytes)[:12]`；同字节长度修改仍 `updated==1` | — |
| 代码符号索引 | ❌ | 🟡 | 正则提取（`parser="regex"`）；tree-sitter → §7 D5 | D5 |
| 函数级读取 | ❌ | ✅ | `read_symbol`（含越界/权限拒绝） | — |
| 依赖分析 | ❌ | ❌ | 未做 | H7 评估（非必需） |
| Git Diff | 🟡 | ✅ | `git_diff`：`_SAFE_REF` 白名单、拒 `-` 前缀、限工作区、30s 超时、截断+附件 | — |
| 重复读取检测 | ❌ | ✅ | 见 3.2 | — |
| SQLite FTS5 | ❌ | ✅ | `fts5: true`，中文兜底 | — |
| 后台构建与进度 | — | ✅ | `IndexBuildCoordinator`：按工作区去重、600s 冷却、1s 节流、`started/progress/completed/failed`、`cancelled` 状态 | — |
| 索引规模上限 | — | ✅ | 账本 `max_read_rows=50_000` 按 `last_at` 裁剪 | — |

### 3.4 Cache Manager（所有者：`runtime/side_effects.py`；阶段 H3）

| 能力 | v1 | 现状 | 证据 | 归属 |
|---|---|---|---|---|
| 只读工具结果复用 | ✅ | ✅ | `local_cache` + 复用前重校验 | — |
| 缓存失效 | ✅ | ✅ | 内容变化 `prepare_retry` | — |
| 容量管理 / LRU | ❌ | ❌ | 无上限无淘汰 | H3 |
| 命中率 / 节省量统计 | ❌ | ❌ | 无 | H3 |
| 供应商前缀缓存适配 | ❌ | ❌ | 无；须逐 Provider 核实，不支持标 unknown | H3 |
| 稳定提示词管理 | 🟡 | 🟡 | system prompt 固定拼接 | H3 |
| 索引缓存 | ❌ | ✅ | 索引本身即缓存（`file_index`），但未纳入 Cache Manager 统计 | H3 归口 |
| 权限边界 | ✅ | ✅ | 缓存键含 scope | — |

### 3.5 Execution Guard（所有者：`runtime/guard.py` + `providers/{errors,retry}.py`；H1 已交付）

| 能力 | v1 | 现状 | 证据 | 归属 |
|---|---|---|---|---|
| 预算闸门 | ✅ | ✅ | `runtime/budget.py` 四类上限 + 轮内/工具后双检 | — |
| 幂等保护 | ✅ | ✅ | `side_effects` + `uncertain` | — |
| 重复失败告警 | 🟡 | ✅ | `supervisor.repeated_failure` | — |
| 重复调用检测 | ❌ | ✅ | `tool_fingerprint`（tool+canonical args） | — |
| 无效循环检测 | ❌ | 🟡 | `note_turn_progress(progressed)` 有进展标记，阈值策略待 H4 收紧 | H4 |
| 步数/轮次上限 | ❌ | ✅ | `GuardConfig` + `max_tool_calls` 预算 | — |
| 任务时间限制 | ✅ | ✅ | `max_wall_seconds` | — |
| 异常分类 / 中文说明 | ❌ | ✅ | `providers/errors.py` CATALOG + 四层错误卡（Flutter） | — |
| 网络中断恢复 / 限流退避 | ❌ | ✅ | `providers/retry.py` 指数退避+抖动+令牌桶 | — |
| 补丁冲突检测 | ✅ | ✅ | `apply_unified_diff` 精确匹配 | — |
| 检查点 / 断点恢复 | 🟡 | 🟡 | `write_checkpoint/latest_checkpoint/clear_checkpoints` 已存在，轮内恢复未闭环 | H4 |

### 3.6 Task Planner（所有者：`runtime/manager.py` + 新增 `task_nodes`；阶段 H4）

| 能力 | v1 | 现状 | 证据 | 归属 |
|---|---|---|---|---|
| Task / Turn / Delivery 实体 | ✅ | ✅ | Migration + `runtime/manager.py` | — |
| 协作（relay / active） | ✅ | ✅ | `collaboration_members/edges` + `signal_hub.py` | — |
| 订阅 / 唤醒 | ✅ | ✅ | `runtime/subscriptions.py` + `wake_ledger` | — |
| 任务拆分 | ❌ | ❌ | 无拆分产物 | H4 |
| 依赖 / DAG 调度 | ❌ | ❌ | 无（审计 §6.3 已澄清"Task Planner 事实不存在"） | H4 |
| 并行编排 | 🟡 | 🟡 | 多 Session 独立 Worker，无编排器 | H4 |
| 条件分支 | ❌ | ❌ | 无 | H4 |
| Agent 角色分配 | ✅ | ✅ | `AgentProfile.role` | — |
| 结构化交接 | 🟡 | 🟡 | `append_task_handoff` 文本 | H4 |
| 审查测试闭环 | 🟡 | 🟡 | Supervisor 规则告警 | H4 |
| 失败接管 / 进度恢复 | 🟡 | 🟡 | `recovery_required` + 人工入口 | H4 |

### 3.7 Budget Manager（所有者：`runtime/budget.py`；H1 已交付多维聚合）

| 能力 | v1 | 现状 | 证据 | 归属 |
|---|---|---|---|---|
| Token/模型/工具/墙钟四类 | ✅ | ✅ | `BUDGET_KEYS` | — |
| 轮内强制 | ✅ | ✅ | `_check_mid_turn_budget` | — |
| 阻止与恢复 | ✅ | ✅ | `budget_blocked` + `force_budget` | — |
| 多维预算（session/task/provider/model） | 🟡 | ✅ | Migration 11 `budget_scope_usage`，`scope_kind ∈ {session, task, provider, model}` | 余下 project/workgroup 维度 → H4 |
| 费用统计 | ❌ | 🟡 | `usage.cost` 透传 + 聚合；无价格表，缺价标 unknown | H5（价格策略） |
| 缓存 Token 统计 | ❌ | 🟡 | usage 字段透传，未单独聚合 | H3 |
| API 余额 / 订阅额度 | ❌ | ❌ | 供应商多不提供 → 保持 unknown | H5 |
| GPU 算力成本 | ❌ | ❌ | 无 | H5 |
| 预警 / 成本对比 / 历史 | ❌ | ❌ | 无 | H6 |

### 3.8 Model Router（所有者：`adapters/registry.py` + `providers/probe.py`；阶段 H5）

| 能力 | v1 | 现状 | 证据 | 归属 |
|---|---|---|---|---|
| 模型注册 | ✅ | ✅ | `model_configs` + 六条已配置真实模型 | — |
| 路线注册 | ✅ | ✅ | pydantic_ai / codex / web_playwright（a2a 预留） | — |
| 能力识别 | 🟡 | 🟡 | `capabilities_json` 存在，未参与路由 | H5 |
| 健康检测 | 🟡 | 🟡 | `providers/probe.py` 三项探针，手动触发 | H5 |
| 任务匹配 / 并发调度 | ❌ | 🟡 | per-session `inference_semaphore`；统一 Scheduler 属 R3 | R3 + H5 |
| 价格策略 / 额度感知 | ❌ | ❌ | 无 | H5 |
| 故障转移 | ❌ | ❌ | 无，且**默认禁止未授权切换** | H5 |
| A2A / 私有 GPU 注册 | ❌ | ❌ | A2A 未接执行 | H5 |

## 4. Adapter 能力限制矩阵（不可控项，前端不得给假开关）

| 能力 | API Agent（pydantic-ai） | Native（codex-app-server） | Web Agent（Playwright） | A2A |
|---|---|---|---|---|
| 控制模型请求 / 重试 | ✅ `providers/retry.py` | ⚠️ 由 Codex 进程控制 | ⚠️ 由网页控制 | ⚠️ 由远端控制 |
| 读取真实 token 计费 | ✅ usage | ⚠️ 仅适配器可见部分 | ❌ | ⚠️ 取决于对端 |
| 控制内部上下文压缩 | ✅ | ❌ | ❌ | ❌ |
| 注入本地工具 | ✅ 注册表装配 | ⚠️ 仅官方开放项 | ✅ 本地工具回路（`web_tool_loop.py`） | ⚠️ 对端声明 |
| 强制本地权限 | ✅ | ⚠️ 受 Codex 沙箱限制 | ✅ | ⚠️ 仅本地入口 |
| 应用 Hook System | ✅ | ❌（进程外，只能观察入口/出口） | 🟡 仅工具回路边界 | ❌ |

**展示规则**：⚠️/❌ 项在 H6 管理中心与 Flutter 设置页一律显示"该路线不可控 + 原因"，不提供配置开关。`/harness/tools` 已返回 `boundary`/`note` 字段承载该语义，前端按 `executable` 渲染"可执行 / 仅登记"。

## 5. 阶段路线（H0–H7 编号保留，R1–R4 插入）

```
H0 审计与计划（已完成，v1 → v2 由本文档取代）
 └─ H1 预算扩展 + 执行保障 + 连接恢复（已完成，冻结 2e892b1）
     └─ H2 Tool Engine 统一 + File Intelligence（已完成，冻结候选 25cd5de）
         └─ R1 护栏与目录   ┐
             R2 拆门面与运行时 ├ 后端架构治理（H3 前置门禁，不可跳阶）
             R3 事件与调度 + Hook System 骨架 │
             R4 记忆与配置收敛 ┘
                 └─ H3 Context Engine + Cache Manager
                     └─ H4 Task Planner（含 H2.1/H2.2 增量：MCP 执行 / Skills 运行时）
                         └─ H5 Model Router
                             └─ H6 Harness 管理中心（Flutter）
                                 └─ H7 全系统集成与验收
                                     └─ D1 独立会话窗口（延期项，见 §7）
```

### 5.1 R1–R4（插入阶段，来源：审计报告 §9）

| 阶段 | 内容 | 退出标准 | Git 回滚点 |
|---|---|---|---|
| **R1** | `events/catalog.py` 登记与校验；四状态字段合法迁移表（初期只告警）；边界门禁脚本（**SQL 调用点指纹白名单**，不是行数统计）；抽 `TurnFinalizer` 合并三条尾路径 | pytest ≥305 全绿 + 门禁 0 失败 + 事件 kind 100% 覆盖 | 每阶段独立 commit，`git revert` 即回滚；R1 不改行为 |
| **R2** | `AppService` 拆 6 个域服务 + `HarnessService`（第 7 个）+ 组合根；`SessionWorker` 拆 `TurnLifecycle`（唯一状态写入者）/ `ExecutionPipeline`；分批 R2.0–R2.6 见 `docs/harness/R2-PLAN-20261201.md` | `service.py` ≤400 行、`session_worker.py` ≤500 行、路由层零改动、无新增 SQL 指纹、F1–F15 全绿 | 同上；保留 `AppService` 兼容门面，路由层零改动 |
| **R3** | emit 入队 + 单 dispatcher；统一 `runtime/scheduler.py`；**Hook System 骨架**（注册表 + before/after/on_error 执行点 + 异常隔离 + 审计事件） | token 级事件不再同步写库；Web 路线并发受配置约束；事件丢失率 0；无 hook 注册时行为等价 | 同上；Hook 骨架默认空注册，配置可关闭 |
| **R4** | 记忆收敛为 M2/M3 单源；Supervisor/harness 配置迁表 | 记忆读写只走一套 API；删除会话无孤儿配置；`supervisors` 无 SQL | 同上；旧 `runtime/memory.py` 降级为只读兼容层 |

> R1 是 R2–R4 的前置；**R1–R4 期间 H3 不得开工**，但允许 H2 缺陷修复（走独立 hotfix 提交）。

### 5.1.1 R1 执行口径（2026-11-30 冻结，R2–R4 复用）

R1 开工前把六处口径写死，避免后续阶段各自解释：

| 口径 | 冻结结论 | 落点 |
|---|---|---|
| **服务数量** | R2 拆 6 个域服务，再加 `HarnessService` 为第 7 个（`harness_tool_capabilities()` / `harness_index_status()` 的归属），`AppService` 退化为组合根 + 兼容门面 | 本文 §5.1 R2 行 |
| **行数阈值** | `service.py` ≤400、`session_worker.py` ≤500 是 **R2 退出标准**，不是 R1 阻断项；`manager.py` 698 行不强制拆。R1 只报告（`SIZE_TARGETS` / `SIZE_SOFT`），超基线不阻断 | `scripts/check_boundaries.py` |
| **延期能力** | D3 MCP 执行、D4 Skills 运行时都归 H4 的 H2.1/H2.2 增量；D5 tree-sitter 在 H4 之后可选；D1 独立会话窗口在 H7 之后 | 本文 §7 |
| **CRITICAL 事件语义** | `critical=True` 的事件必须 **journal 同步落库（`accepts()` 真且 `append()` 返回 seq）后才分发**；落库失败即丢弃分发并在 stderr 留痕。恢复时按 `recovery` 字段降级（`source_of_truth` / `mark_interrupted` / `mark_uncertain` / `requeue_or_uncertain` / `blocking_prompt` / `recompute_on_start`），**禁止把已执行的外部调用当未执行重放** | `events/catalog.py`、`storage/event_log.py` |
| **Hook 失败策略** | 安全类 **Fail-closed**：`before_turn`、`before_tool` 的权限/门控钩子异常即拒绝执行；观察类 **Fail-open**：`after_tool`、`after_turn`、`on_error`、`on_context_build` 异常只记 `harness_hook_failed` 并继续轮次 | 本文 §6.1，R3 落骨架 |
| **SQL 门禁** | 从"行数统计"升级为 **调用点指纹白名单** `relpath::func::method::op`（`op ∈ select/insert/update/delete/ddl/raw`）；基线 `docs/audit/gate-baseline.json` 入库；新增指纹即失败，删除只提示 | `scripts/check_boundaries.py` |

**R1 不做的事**：状态迁移校验初期只告警（`warn_transition` 永不抛错，接入点留到 R2）；`TurnFinalizer` 只合并路径，取消/异常/失败/预算/恢复语义必须逐字保持；不新增业务能力；不提前进入 R2 或 H3。

### 5.2 H3–H7（原样保留，载体改为 Flutter）

| 阶段 | 交付 | 验收标准 | 回滚点 |
|---|---|---|---|
| **H3** | Token 估算（标 `estimated`）、请求前闸门、发送视图分离、滚动摘要；Cache 容量/LRU/命中率/稳定前缀 | 超窗请求 0 次直发；压缩/裁剪有记录；缓存命中率来自真实计数；跨 scope 不命中 | 新模块开关可关；DB 只新增表 |
| **H4** | `task_nodes`/`task_node_edges` DAG、条件分支、结构化交接契约、失败接管；含 **D3 MCP 执行**、**D4 Skills 运行时** | DAG 串/并/条件各 1 例；交接契约 schema 校验；失败节点可接管；MCP 工具真实执行且权限映射正确；Skills 仅暴露已授权工具 | 新表独立；未启用 DAG 走单 Turn 路径；MCP/Skills 默认关闭 |
| **H5** | 资源注册中心、周期性健康检测、能力匹配、价格/额度感知、**授权内**故障转移 | 无价标 unknown；转移需显式授权并二次确认；关闭即回落单模型 | 路由策略纯配置 |
| **H6** | **前端统一整合阶段（不是首次开发）**：把 H1–H5 已逐段建成的入口收口为统一 Harness 管理中心（九区导航）、统一交互与设计规范、跨页状态一致性、完整联调与可访问性；补齐仍为 `无入口` 的存量能力 | 九区每区可追溯到真实 API 与真实指标；无占位页、无模拟数字；主流程（建会话→执行→工具→中断→恢复→预算→缓存→规划→路由）连续可用；设计规范文档 + 组件清单落地 | 导航入口可隐藏，后端不受影响 |
| **H7** | 同模型/同仓库/同任务/同权限对照实验；指标：输入/输出/缓存 token、工具调用数与重复读取数、请求数、耗时、成功率、实际成本 | 场景矩阵全过；产出架构文档+测试报告+对比数据+提交记录 | 冻结 tag |

## 6. 统一基础设施（含平台级 Hook System）

| 设施 | 现状 | v2 方案 | 阶段 |
|---|---|---|---|
| 事件 | `runtime/events.py` + `EventBus.emit` 同步落库 | `events/catalog.py` 登记 + 入队 + 单 dispatcher；`harness_*` 前缀统一 | R1 / R3 |
| **Hook System** | 仅 `tools/middleware.py` 的 `after` 观察位 + 官方 `Hooks.after_tool_execute`（H2 验证可用） | 见 §6.1 | R3 骨架，H3–H5 接线 |
| 配置 | `harness_settings` 未落地；Supervisor 配置在 settings JSON | `ConfigStore` 端口 + 表；权限类只读展示 | R4 |
| 持久化 | Migration 12 为当前最高 | 新表走 Migration；只新增不改列 | 各阶段 |
| 指标 | 无 `harness_metrics` | 统一表 + 真实计数，前端只读 | H3 起 |
| 权限 | `permission_grants` + 记忆授权 | 引擎不得绕过；Hook 不得提权 | 全程 |
| 前端 | Flutter 单窗口 | 状态栏/Harness 区/设置页承载指标；D1 再谈多窗口 | H6 |

### 6.1 Hook System 设计约束（纳入基础设施，不再是"暂缓项"）

**执行点（v1 只做这六个，不做插件市场）：**

| 钩子 | 时机 | 允许 | 禁止 |
|---|---|---|---|
| `before_turn` | 轮次创建后、模型调用前 | 读取上下文、拒绝轮次（带原因） | 修改历史消息 |
| `before_tool` | 工具参数校验后、执行前 | 拒绝、改参数（需审计）、加超时 | 绕过权限 |
| `after_tool` | 工具返回后 | 观察、脱敏、写账本（H2 用法） | 改写结果内容（H2 已验证只观察） |
| `after_turn` | 轮次收尾 | 统计、事件、成本汇总 | 改 Turn 终态 |
| `on_error` | 异常分类后 | 补充诊断、决定是否重试 | 吞掉错误 |
| `on_context_build` | 上下文装配后、发送前 | 裁剪、注入摘要（H3 用） | 超窗静默发送 |

**四条硬规则：**

1. **默认空实现**：无注册时行为与当前逐字节等价（R3 退出标准）。
2. **失败隔离（按安全等级分流）**：安全类钩子 **Fail-closed** —— `before_turn`（拒绝轮次）与 `before_tool`（权限/门控）抛异常时视为拒绝，工具不得执行，写 `harness_hook_failed` 并让轮次按"被拒绝"路径收尾；观察类钩子 **Fail-open** —— `after_tool` / `after_turn` / `on_error` / `on_context_build` 抛异常只记录 `harness_hook_failed` 并降级，绝不中断轮次（H2 已验证"坏观察者不破坏 read_file"）。
3. **顺序与幂等**：同点按 `priority` 排序，注册需声明 `idempotent`；非幂等钩子在重试路径不重复执行。
4. **审计**：每次触发写 `execution_events`（`kind=harness_hook_*`，含 hook_id、耗时、结果），可在 Flutter Inspector 查看。

> 与官方 `pydantic_ai.capabilities.Hooks` 的关系：官方 Hooks 只能在 pydantic-ai 路线内生效，本地 Hook System 是跨 Adapter 的统一层；两者不互相替代，官方 Hooks 作为 `after_tool` 的一个内置实现保留。

## 7. 延期项登记（阶段 / 依赖 / 验收 / 回滚）

| ID | 延期项 | 交付阶段 | 依赖 | 验收标准 | Git 回滚点 |
|---|---|---|---|---|---|
| **D1** | 独立会话窗口（Flutter 多窗口/置顶浮窗） | H7 之后（D1 增量） | Flutter Windows 多窗口或 `window_manager` 方案落地；会话级窗口状态持久化；H6 导航定稿 | 同一会话可在独立窗口打开且状态与主窗同步；关闭主窗不影响执行；重启恢复窗口布局 | 独立 feature 分支；`git revert` 即回到单窗口，后端零改动 |
| **D2** | 平台级 Hook System **之外的**插件发现/加载 | 不排期（观察） | Hook System 稳定运行 ≥1 个阶段 | 仅在明确需求出现时立项 | 不涉及现有代码 |
| **D3** | MCP 实际执行接入 | H4（H2.1 增量） | `mcp:agent-workbench` 登记已就绪；权限映射（`AW_MCP_PERMS`）与 `for_session` 对齐；stdio 生命周期管理 | 真实调用 `read_file(max_bytes)` 成功且权限生效；与本地同名工具在 UI 上区分；MCP 进程崩溃可恢复 | 注册表 `executable` 置回 false 即关闭；无 DB 变更 |
| **D4** | Skills 运行时（发现 + 授权 + 工具暴露） | H4（H2.2 增量） | Tool Engine 按需加载（H4）；权限模型扩展；Skills 目录规范 | 仅暴露已授权技能工具；未授权技能不进入 prompt；能力矩阵显示"可执行"且可追溯到 Skills 源 | Skills 源 `executable=false` 即回退 |
| **D5** | tree-sitter 符号解析 | H4 之后（可选增强） | Windows wheel 可用性与包体评估；`parser` 字段已预留（当前 `regex`） | 至少 Python/Dart 两语言符号精度优于正则基线；缺失时自动降级 `regex` 不报错 | 依赖可选安装，未装即走正则；无 DB schema 变更 |
| **D6** | A2A 执行接入 | H5 | `adapters/registry.py` a2a 槽位；对端能力声明 | 能按对端声明降级；不可控项标 ⚠️ | 路线开关关闭即回落 |
| **D7** | 供应商价格/余额真实数据 | H5 / H7 | 供应商 API 是否提供 | 有真实数据才展示，否则 `unknown` | 纯展示层，无回滚风险 |

**统一规则**：任何延期项在启动前必须先在本表更新"交付阶段 + 依赖"，否则不得进入开发。

## 8. 里程碑与依赖（相对量级，不是承诺）

| 里程碑 | 内容 | 前置 | 判定 |
|---|---|---|---|
| M1 | H2 冻结（tag `h2-freeze-20261201`） | 独立验收通过 | 后端 305+ / Flutter 10+ 全绿 |
| M2 | R1 完成（tag `r1-freeze-YYYYMMDD`） | M1 | 门禁脚本 + 事件目录 100% + SQL 指纹白名单入库 |
| M3 | R2 完成 | M2 | `service.py`≤400、`session_worker.py`≤500、7 个服务（6 域 + Harness） |
| M4 | R3 完成（含 Hook 骨架） | M3 | 异步事件 + 调度统一 + 空 hook 等价 |
| M5 | R4 完成 | M4 | 记忆/配置单源 |
| M6 | H3 完成 | M5 | 请求前闸门 + 缓存统计 |
| M7 | H4 完成（含 D3/D4） | M6 | DAG + MCP + Skills |
| M8 | H5 完成 | M7 | 路由与授权转移 |
| M9 | H6 完成（Flutter） | M8 | 九区可见、真实数据 |
| M10 | H7 完成 | M9 | 对照实验报告 |
| M11 | D1（独立会话窗口） | M10 | 见 §7 |

## 9. 能力保真清单（防退化门禁，每阶段必须全绿）

以下为 H1/H2 已交付且**不得退化**的行为，任何阶段回归失败即阻断合并：

| # | 保真项 | 判定方式 |
|---|---|---|
| F1 | 预算四类上限 + 轮内/工具后双检 | `test_budget*` 全绿 |
| F2 | 幂等与 `uncertain` 语义（禁止盲重放非幂等） | `test_side_effects*`、崩溃恢复用例 |
| F3 | 七类连接错误 + 退避 + 令牌桶 + 中文四层错误卡 | `test_provider_errors*`、`test_error_card*` |
| F4 | 中断保文本、Turn 标 `interrupted` | `test_interrupt*` |
| F5 | 工具注册表 + 权限门控 + 并行上限 + 统一超时 | `test_tool_registry.py` |
| F6 | 索引增量（mtime+size）、同字节长度修改可识别、FTS5、跳过规则 | `test_file_index.py` |
| F7 | 读取账本（session/path/version/window/agent/turn）+ 重复提示仅提示不阻断 | `test_tool_middleware.py`、`test_h2_hardening.py` |
| F8 | 官方 `read_file` 返回格式 4 变体兼容 + 漂移降级不报错 | `test_h2_hardening.py` |
| F9 | 索引后台构建：进度事件、去重冷却、取消与线程退出、`close()` 幂等、WAL 清理 | `test_index_runtime.py`、`test_h2_hardening.py` |
| F10 | `git_diff` 路径安全（白名单/拒 `-`/限工作区/超时/截断） | `test_git_diff.py` |
| F11 | 账本容量裁剪（保留最新窗口）、附件按工具保留 20 | `test_h2_hardening.py` |
| F12 | 能力面：registered 与 executable 严格区分；无工作区显式不可用 | `test_harness_surface.py` |
| F13 | Flutter：索引 chip 四态、读取提示 chip、能力矩阵卡 | `status_bar_test.dart` + widget tests |
| F14 | `/harness/tools`、`/harness/index/{id}` 响应字段不删改 | 路由契约 smoke |
| **F15** | **前后端可达性**：本阶段新增/变更能力无 `无入口`；现有页面不退化；无占位页与模拟指标 | 能力矩阵五态复核 + `flutter analyze`/`flutter test` + 真实桌面走查（§0.1） |

**门禁执行**：每阶段合并前跑 `pytest -q`（≥356）+ `flutter analyze`（0 error/0 warning）+ `flutter test`（≥10）+ 能力矩阵复核（F15）；F1–F15 任一失败不得打 tag。R 阶段的 F15 判据是"不退化"，H 阶段的判据是"新增能力全部可达"。

## 10. 立即行动（当前状态）

1. ~~H2 独立验收 → `h2-freeze-20261201`~~：已完成（`25cd5de`）。
2. ~~R1 落地与验收~~：已完成，`r1-freeze-20261201` → `44a70b0`，独立验收 PASS-WITH-NOTES。
3. **R2.0 前置加固**：门禁负例改临时副本、Worker 层收尾语义测试、事件口径对账（见 `docs/audit/EVENT-COUNT-RECONCILIATION.md`）。
4. **前后端能力矩阵**：按 `docs/harness/FRONTEND-CAPABILITY-MATRIX-20261201.md` 补齐存量 `无入口` 项；R2 期间只保证不退化，H3 起新增能力必须同批带入口。
5. R2 按 `docs/harness/R2-PLAN-20261201.md` 分批执行；R1–R4 期间 H3 不得开工，H2 仅接受 hotfix。
