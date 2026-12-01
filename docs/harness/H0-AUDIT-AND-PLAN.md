# H0 审计与总体实施计划（Harness Engine）

> **已被 `docs/harness/HARNESS-MASTER-PLAN-v2.md` 取代（2026-12-01）。** 本文保留为历史审计记录，不再作为执行依据：v2 保留八大引擎范围与 H0–H7 编号，前端载体改为 Flutter，H2 与 H3 之间插入 R1–R4 架构治理，平台级 Hook System 纳入统一基础设施。
>
> 版本：H0-v1　基线提交：`dde077b`　审计日期：2026-11-30
> 审计方式：只读源码核对；行号以审计时工作树为准，后续改动需按「类名+方法名+代码摘录」重新锚定。

## 0. 结论摘要

八个引擎中，**没有一个是零基础**：Budget、Cache（局部）、Tool（事实上的）、Context（压缩部分）、Planner（业务实体）已有可复用的真实实现；**File Intelligence 基本为零**，**Model Router 只有静态注册**，**Execution Guard 只有预算闸门**，**Cache 只有副作用幂等缓存**。

因此本工程的性质是**补齐 + 统一**，不是重写。Session-Centric Runtime、Task/Turn/Delivery 实体、EventBus、幂等边界全部保留。

三条硬约束贯穿所有阶段：

1. 不允许出现第二套调度/状态机；新能力挂在现有 `SessionWorker → Adapter → Tool` 链路上。
2. 不允许用模拟数据充当前端指标；没有真实数据源的指标必须显示「未知」并说明原因。
3. 外部 Adapter（Native / Web / A2A）无法控制的内部行为（其 Harness、模型历史、计费）必须在能力矩阵里标为「不支持」，不得假装可控。

## 1. 八大引擎能力矩阵

图例：✅ 已实现　🟡 部分实现　❌ 未实现　⚠️ 外部 Adapter 不支持

### 1.1 Context Engine

| 能力 | 状态 | 证据 / 说明 |
|---|---|---|
| 上下文窗口识别 | ✅ | `ModelConfig.context_limit`（`domain/entities.py:21`，默认 128k）；`providers/specs.py` 逐家给出窗口 |
| 历史压缩 | ✅ | `runtime/agent_builder.py:64-70` `TieredCompaction(ClearToolResults(keep_pairs=3), SummarizingCompaction(keep_messages=12, preserve_first_user_message=True))`，`target_fraction=0.75` |
| 上下文持久化 | ✅ | `runtime/conversation.py` 封装官方 `SqliteConversationStore` |
| Token 统计 | ❌ | 只有模型返回的 usage；无请求前本地估算 |
| 请求前预算检查 | ❌ | 无「预计 token > 窗口」的前置拦截 |
| 滚动摘要 | 🟡 | 只有压缩时的汇总，无独立滚动摘要层 |
| 任务状态保留 | 🟡 | `deps.memory_context` + system prompt 注入，非结构化状态 |
| 按需加载 | ❌ | 无「按需取证」的上下文装配层 |
| 工作空间隔离 | ✅ | 会话级 deps + 工作区根校验 |
| 断点恢复 | 🟡 | 对话历史可恢复；运行中断的 Turn 由 `mark_interrupted` 处理，但上下文重建无显式快照 |
| 完整历史 vs 实际发送分离 | ❌ | 目前只有 ConversationStore 一份，无「发送视图」 |

### 1.2 Tool Engine

| 能力 | 状态 | 证据 / 说明 |
|---|---|---|
| 工具注册 | 🟡 | `tools/__init__.py` 为空；工具在 `agent_builder.py:100-117` 手工 `append`，无注册表 |
| 能力发现 | ❌ | 无 `list_tools` / 能力描述输出 |
| 参数校验 | ✅ | 依赖 pydantic-ai 的 schema 校验 |
| 权限检查 | ✅ | 工具内部逐个判 `deps.permissions`（`workspace_tools.py:174/236/311/344`） |
| 按需加载 | ❌ | 每轮全量装配 |
| 安全并行 | ⚠️ | 依赖 pydantic-ai 的并行工具；无本地并发上限 |
| 超时取消 | 🟡 | `run_command` 有 timeout；无统一工具级超时 |
| 结构化结果 | ✅ | 统一 JSON（status/stdout/stderr/exit_code/duration_ms） |
| 日志精简 + 原始结果存储 | ✅ | `_truncate` + `_save_attachment` |
| 调用审计 | ✅ | `tool_calls` 表 + `execution_events` |
| 异常恢复 | 🟡 | 失败有记录，无分类与恢复策略（见 Execution Guard） |
| MCP / Skills 统一管理 | ⚠️ | `mcp_client.py` 仅 Web Agent 内部使用；Skills 未纳入 |

### 1.3 File Intelligence

| 能力 | 状态 | 证据 / 说明 |
|---|---|---|
| 文件读写/列目录/搜索 | ✅ | 官方 `FileSystem` + `WindowsWorkspace` |
| 项目文件索引 | ❌ | 无 |
| 增量更新 / 版本检测 / Hash | 🟡 | 仅 `apply_patch` 的 `post_sha256` |
| 代码符号索引 / 定义引用 | ❌ | 无 tree-sitter / LSP |
| 函数级读取 | ❌ | 无 |
| 依赖分析 | ❌ | 无 |
| Git Diff | 🟡 | 只有 `git_status`，无 diff |
| 重复读取检测 | ❌ | 无 |
| SQLite FTS5 | ❌ | 未使用 |

**结论：这是缺口最大的引擎，需要独立设计，不能靠 prompt 糊。**

### 1.4 Cache Manager

| 能力 | 状态 | 证据 / 说明 |
|---|---|---|
| 只读工具结果复用 | ✅ | `runtime/side_effects.py`：`local_cache` 仅对 `write_file`/`apply_patch`/只读命令，且复用前重校验（`workspace_tools.py:185-197`） |
| 缓存失效 | ✅ | 内容变化时 `prepare_retry`，不返回陈旧成功 |
| 容量管理 | ❌ | 无上限、无淘汰 |
| 命中率统计 / 成本分析 | ❌ | 无 |
| 供应商前缀缓存适配 | ❌ | 无（需按 Provider 核实是否支持） |
| 稳定提示词管理 | 🟡 | system prompt 固定拼接，无前缀稳定性优化 |
| 索引缓存 | ❌ | 依赖 File Intelligence |
| 权限边界 | ✅ | 缓存键含 scope；但无跨空间校验（当前 scope 单会话为主） |

### 1.5 Execution Guard

| 能力 | 状态 | 证据 / 说明 |
|---|---|---|
| 预算闸门 | ✅ | `runtime/budget.py` 四类上限；`session_worker.py` 轮内与工具后双重检查 |
| 幂等保护 | ✅ | `side_effects` + `uncertain` 标记（`_finalize_failed` 有工具即 `mark_uncertain`） |
| 重复失败告警 | 🟡 | `supervisor.py:182` `repeated_failure` 规则 |
| 重复调用检测 | ❌ | 无 |
| 无效循环检测 | ❌ | 无（目前只靠预算兜底） |
| 执行步数限制 | ❌ | 只有 `max_tool_calls` 预算 |
| 任务时间限制 | ✅ | `max_wall_seconds` |
| 异常分类 / 中文说明 | ❌ | 现为原始异常链直接入笔记 |
| 网络中断恢复 / 限流退避 | ❌ | 全仓库无重试 |
| 补丁冲突检测 | ✅ | `apply_unified_diff` 精确匹配失败即中止 |
| 检查点 / 断点恢复 | 🟡 | Turn 级 `interrupted` 恢复；无轮内检查点 |

### 1.6 Task Planner

| 能力 | 状态 | 证据 / 说明 |
|---|---|---|
| Task / Turn / Delivery 实体 | ✅ | Migration 内已建，`runtime/manager.py` 驱动 |
| 协作（relay / active） | ✅ | `collaboration_members/edges` + `signal_hub.py` |
| 订阅 / 唤醒 | ✅ | `runtime/subscriptions.py` + `wake_ledger` |
| 任务拆分 | ❌ | 无显式拆分产物 |
| 依赖 / DAG 调度 | ❌ | 无 |
| 并行编排 | 🟡 | 多 Session 并行靠独立 Worker，无编排器 |
| 条件分支 | ❌ | 无 |
| Agent 角色分配 | ✅ | AgentProfile 有 `role` |
| 结构化交接 | 🟡 | `append_task_handoff` 写任务记忆，无结构化契约 |
| 审查测试闭环 | 🟡 | Supervisor 规则告警，非闭环 |
| 失败接管 / 进度恢复 | 🟡 | 有 `recovery_required` 标记与人工入口 |

### 1.7 Budget Manager

| 能力 | 状态 | 证据 / 说明 |
|---|---|---|
| Token / 模型调用 / 工具调用 / 墙钟 | ✅ | `budget.py:12` `BUDGET_KEYS` |
| 轮内强制 | ✅ | `session_worker` `_check_mid_turn_budget` |
| 阻止与恢复 | ✅ | `budget_blocked` + `force_budget` |
| 费用统计 | ❌ | 只有 `usage.cost` 透传，无汇总 |
| 缓存 Token 统计 | ❌ | 无 |
| API 余额 / 订阅额度 | ❌ | 无（多数供应商不提供，须标「未知」） |
| GPU 算力成本 | ❌ | 无 |
| 多维预算（Session/Task/Project/WorkGroup/Provider/Account/Model） | 🟡 | 仅 Task 级 |
| 预警 / 成本对比 / 历史统计 | ❌ | 无 |

### 1.8 Model Router

| 能力 | 状态 | 证据 / 说明 |
|---|---|---|
| 模型注册 | ✅ | `model_configs` 表 + `providers/specs.py` 五家 |
| 路线注册 | ✅ | `adapters/registry.py`：pydantic_ai / codex / web_playwright（a2a 预留不可用） |
| 能力识别 | 🟡 | `capabilities_json` 字段存在，未参与路由 |
| 健康检测 | 🟡 | `providers/probe.py` 三项探针，手动触发 |
| 任务匹配 / 并发调度 | ❌ | 只有 per-session `inference_semaphore` |
| 价格策略 / 额度感知 | ❌ | 无 |
| 故障转移 | ❌ | 无，且**默认禁止未经授权切换** |
| A2A / 私有 GPU 注册 | ❌ | A2A 未接入执行 |

## 2. 关键缺口（按影响排序）

1. **无重试、无异常分类** → 一次网络抖动就整轮失败，且用户看到英文堆栈。直接拉低成功率与可恢复性。
2. **中断丢已生成内容** → 流式中断时 assistant 文本不落库（`session_worker` 仅成功时写入）。
3. **File Intelligence 为零** → 大仓库里每轮靠模型盲读，token 成本和重复读取代价高，这是「降低综合成本」的最大杠杆。
4. **无 token 预估与请求前闸门** → 长任务靠 compaction 事后补救，容易触发 400 或昂贵重试。
5. **预算只有 Task 维度** → 无法回答「这个项目/这家供应商花了多少」。
6. **无循环检测** → 只能靠预算兜底，浪费额度。
7. **前端无 Harness 中心** → 所有指标不可见，无法做优化前后对照。

## 3. 阶段计划（依赖顺序，不得跳阶）

### H1　Budget Manager 扩展 + Execution Guard（含连接恢复与异常目录）

**为什么排第一**：它决定「成功率」和「成本上限」，也是其余引擎的安全底座；且与已排队的 R1/R2 完全重合，合并实施避免二次改动。

- 扩展 `budget.py`：新增缓存 token、费用汇总（有真实价格才计，否则标 `unknown`）、Session/Project/Provider/Model 维度聚合（表 `budget_scope_usage`）。
- 新建 `runtime/guard.py`：重复调用指纹（tool+canonical args）、无效循环检测（同指纹 N 次 / 无进展轮次）、步数上限、检查点写入。
- 新建 `providers/errors.py`：ErrorCatalog + 标准异常对象（分类、中文、原始英文、Request ID、异常链、可重试性、恢复动作）。
- 新建 `providers/retry.py` + per-provider 令牌桶：退避抖动、Retry-After、重试前副作用判定。
- 中断语义：`TurnStatus.INTERRUPTED` + 已生成文本落库。
- 验收：七类连接错误 + 429/500 + 半包 + 工具已执行场景；断言不丢历史、不重复执行、状态正确。中文卡片四层展示。
- 回滚：新模块独立，`guard`/`retry` 可由配置关闭；DB 变更只新增表，不改进既有列。

### H2　Tool Engine 统一 + File Intelligence

- `tools/registry.py`：单一注册表（名称、schema、权限、超时、是否副作用、是否可缓存），`agent_builder` 改为从注册表装配；MCP/Skills 通过适配器登记，能力边界显式标注。
- 统一工具级超时与取消；并行上限。
- File Intelligence：SQLite FTS5 索引（路径/符号/摘要），增量更新（mtime+size+hash），符号提取优先 tree-sitter（按语言可选），无解析器的语言降级为正则 + 全文。重复读取检测复用索引。
- 索引必须遵守工作区边界，索引文件存于应用数据目录，不进项目。
- 回滚：索引库可删重建；注册表保留旧装配路径的兼容开关。

### H3　Context Engine + Cache Manager

- Token 估算（按 Provider 分词近似，标 `estimated`）、请求前闸门（超窗先压缩/裁剪并记录）、发送视图与完整历史分离。
- 滚动摘要层（复用 SummarizingCompaction，增加跨轮摘要存储）。
- 缓存：容量上限 + LRU、命中率与节省量统计、稳定前缀（system prompt 分段固定）、按 Provider 核实前缀缓存支持情况（不支持就标未知）。
- 权限：缓存键含 `scope`（session/project/workgroup），跨 scope 一律不命中。

### H4　Task Planner

- 复用 Task/Turn/Delivery/Collaboration：新增 `task_nodes`（DAG 节点：任务、依赖、角色、状态、产物）与 `task_node_edges`，调度器在现有 Worker 上排队，不新建第二套执行器。
- 串行/并行/条件分支；结构化交接契约（JSON：目标、输入、产物、验收项）。
- 失败接管与进度恢复复用 `recovery_required`。
- 回滚：新表独立；未启用 DAG 时走现有单 Turn 路径。

### H5　Model Router

- 资源注册中心（Provider/Model/Account/本地 GPU/A2A）。
- 健康检测复用 `probe.py`，加周期性与退避；能力匹配 + 价格/额度感知（无真实价格标未知）。
- 故障转移**默认关闭**，必须用户显式开启且限定允许的目标供应商；跨供应商转移需二次确认（防数据外发）。
- 回滚：路由策略纯配置，关闭即回落当前单模型路径。

### H6　Harness 管理中心（PySide6）

- 新导航页：性能总览、上下文、工具、索引、缓存、执行保障、任务规划、预算、模型资源。
- 每页：策略配置 + 实时指标 + 异常记录 + 历史 + 权限；无数据源显示「未知」并注明原因。
- 主窗口与 FocusWindow：轻量 Token 容量条、任务预算、运行状态、异常提示。
- 安全校验与权限边界不可通过普通开关关闭。
- 回滚：页面入口可隐藏，后端能力不受影响。

### H7　全系统集成与验收

- 同模型、同仓库基线、同任务、同权限的对照实验；指标：输入/输出/缓存 token、工具调用数与重复读取数、模型请求数、耗时、成功率、实际成本。
- 场景：长任务、多 Agent 并发、工作区切换、压缩、工具异常、网络中断、预算耗尽、故障转移、重启恢复、权限隔离。
- 产出：架构文档、迁移、截图、测试报告、性能对比、Git 提交记录。

## 4. 统一基础设施

- **事件**：沿用 `runtime/events.py`，新增引擎事件统一前缀 `harness_*`，不新建总线。
- **配置**：统一 `harness_settings` 表（engine, key, value_json, updated_at），权限类配置只读展示。
- **持久化**：所有引擎新增表走 Migration（当前最高 10，实施前复核）。
- **指标**：统一 `harness_metrics`（engine, metric, value, scope, at），前端只读真实数据。
- **权限**：复用 `permission_grants` 与记忆授权模型；引擎不得绕过。

## 5. Adapter Capability Matrix（外部不可控项）

| 能力 | API Agent | Native (Codex) | Web Agent | A2A Agent |
|---|---|---|---|---|
| 控制模型请求 / 重试 | ✅ | ⚠️ 由 Codex 进程控制 | ⚠️ 由网页控制 | ⚠️ 由远端控制 |
| 读取真实 token 计费 | ✅ usage | ⚠️ 仅有适配器可见部分 | ❌ | ⚠️ 取决于对端 |
| 控制内部上下文压缩 | ✅ | ❌ | ❌ | ❌ |
| 注入本地工具 | ✅ | ⚠️ 仅官方开放项 | ✅ 本地工具回路 | ⚠️ 对端声明 |
| 强制本地权限 | ✅ | ⚠️ 受 Codex 沙箱限制 | ✅ | ⚠️ 仅本地入口 |

凡标 ⚠️/❌ 的项，前端必须显示「该路线不可控」，不得给出可配置开关。

## 6. 与在途工作的顺序

当前工作树有未提交改动（工作区延迟选择、记忆系统 M0/M1、状态条）。执行顺序：

1. 记忆系统 M0–M3 收尾并全绿（进行中）。
2. H1（含 R1/R2）——与记忆改动重叠在 `session_worker.py`，必须等记忆合并后开工。
3. H2 → H3 → H4 → H5 → H6 → H7。

每阶段独立 commit，只 add 本阶段文件；工作树里其他未提交改动不得混入。

## 7. 风险

| 风险 | 影响 | 缓解 |
|---|---|---|
| 引擎层侵入 SessionWorker 过深 | 破坏已验收链路 | 引擎以钩子注册，默认行为不变；开关可回退 |
| File Index 在大仓库首次构建慢 | 首启卡顿 | 后台增量构建 + 进度可见 + 可关闭 |
| 供应商价格/余额不可得 | 成本指标失真 | 一律标 `unknown`，只用真实 usage 计费 |
| 重试放大成本 | 费用上升 | 令牌桶 + 最大尝试次数 + 预算双重闸门 |
| 外部 Adapter 无法约束 | 安全承诺失真 | 能力矩阵显式标注，UI 不给假开关 |
