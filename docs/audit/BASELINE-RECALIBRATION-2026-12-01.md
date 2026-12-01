# 后端架构审计基线重校（R0）

> 基线提交：`25cd5de`（H2 收尾片）　分支：`feature/flutter-migration`
> 重校日期：2026-12-01　重校原因：H1、H2 两个阶段共 20+ 次提交后，旧基线（`docs/audit/BACKEND-ARCHITECTURE-AUDIT-2026-12-01.md`，锚点 `dde077b`）的模块数、事件种类、SQL 行数、文件行数全部失效。
> 本文件只做**基线数值与 R1 执行清单**的校准，不改写旧审计的结论；旧审计保留为原始证据。
> 文档状态：`docs/audit/` 与 `artifacts/audit/` 均为**未入库**的工作产物（既定约束：不与 H2 提交混入）。

## 1. 重校方法

```powershell
cd G:\AgentWorkbench
$env:PATH="C:\Program Files\Git\cmd;C:\Windows\System32;"+$env:PATH
git rev-parse HEAD                      # 25cd5de...
.\.venv\Scripts\python.exe artifacts\audit\scan.py    # 模块、行数、SCC、层间边
.\.venv\Scripts\python.exe artifacts\audit\kinds.py   # 事件 kind 与 emit 站点
.\.venv\Scripts\python.exe artifacts\audit\dups.py    # 同名定义
# 门禁基线
(Get-Content src\agent_workbench\application\service.py).Count
(Get-Content src\agent_workbench\runtime\session_worker.py).Count
Get-ChildItem application,runtime -Recurse -Filter *.py | Select-String 'db\.(query|scalar|execute|executemany)|SELECT |INSERT INTO|UPDATE |DELETE FROM'
```

## 2. 基线数值对比

| 指标 | 旧基线（`dde077b`） | 新基线（`25cd5de`） | 变化 |
|---|---|---|---|
| 源码模块数 | 88 | **94** | +6（`tools/registry`、`file_index`、`file_tools`、`middleware`、`git_tools`、`runtime/index_builder`） |
| 总行数 | 未记录 | **22,122** | — |
| 模块级循环依赖（SCC） | 0 | **0** | 持平 |
| 事件 kind 数 | 47 | **52** | +5（`harness_index_started/progress/completed/failed`、`harness_file_read_advice`）；此列为旧审计口径（含 `log.write` 等），**R1 catalog 口径为 42**：38 个 emit 字面量 + 4 个动态 |
| emit 站点 | 126 | **131** | +5；R1 AST 口径为 80 个字面量站点 + 1 个动态调用点 |
| `application/`+`runtime/` 直接 SQL | 50 行（未列文件） | **42 调用点 / 22 指纹 / 7 文件** | 口径已从"命中行数"改为**调用点指纹** `relpath::func::method::op`；行数口径 67 行只作历史参考 |
| `application/service.py` | 1,7xx | **1,837** | R2 退出标准 ≤400 |
| `runtime/session_worker.py` | 1,1xx | **1,183** | R1 抽出 `TurnFinalizer` 后 1,194 → 1,183；R2 退出标准 ≤500 |
| `runtime/manager.py` | 未列 | **698** | R2 需评估是否再拆 |
| 后端测试 | 246（审计时） | **305 passed / 1 skipped** | H1 330 冻结后 H2 重组，仍覆盖 |
| Flutter 测试 | — | **10 passed** | 新增 `status_bar_test.dart` 6 例 |

> 测试数从 H1 的 330 降到 305 的原因是 H2 删除/合并了 PySide6 相关用例（旧 GUI 已移除，`bc14190`），不是回归。

## 3. 新增模块的层位（决定 R2 拆分的边界）

| 新模块 | 层 | 依赖 | 是否允许被 `application/` 直接引用 |
|---|---|---|---|
| `tools/registry.py` | 能力层 | `config`、`domain` | ✅（装配入口） |
| `tools/file_index.py` | 能力层 | `storage`（独立索引库） | ❌ 只经 `file_tools` |
| `tools/file_tools.py` | 能力层 | `file_index`、`registry` | ❌ 经注册表 |
| `tools/middleware.py` | 能力层 | `file_index`、官方 Hooks | ❌ |
| `tools/git_tools.py` | 能力层 | `registry` | ❌ |
| `runtime/index_builder.py` | 运行时 | `tools/file_index`、`manager` | ✅（会话生命周期调度） |

**结论：H2 没有把 `runtime → tools` 的反向依赖带回来**（`runtime->tools: 7` 条边均为 `session_worker`/`agent_builder` 装配工具），R2 拆分不需要先解决新循环依赖。

## 4. R1–R4 方案更新（相对审计原文的增补）

### 4.1 R1（护栏与目录）——可执行清单

| # | 任务 | 产出 | 验收 |
|---|---|---|---|
| R1-1 | `events/catalog.py`：登记 **42 种 kind**（38 个 `emit` 字面量 + 4 个 `harness_index_*` 动态）、`category/critical/owner/recovery/summary` 五字段、`CRITICAL_KINDS` 16 个（与 H1 journal 集合逐字一致）、`OBSERVABLE_KINDS` | 新模块 + `tests/test_event_catalog.py` | AST 扫描全部 emit 站点 100% 命中已登记 kind；动态 emit 仅允许 `runtime/index_builder.py::_emit`；未登记即测试失败 |
| R1-2 | **五实体**合法迁移表（Session / Turn / Task / Delivery / Collaboration） | 表 + 校验函数（只告警） | 迁移用例覆盖正常/非法/幂等三类；`warn_transition()` 连 logger 故障也不抛错 |
| R1-3 | 边界门禁脚本 `scripts/check_boundaries.py`（入库） | 脚本 + `docs/audit/gate-baseline.json` | **SQL 调用点指纹白名单**：基线 42 调用点 / 22 指纹 / 7 文件；新增指纹即 FAIL，删除只打印；未登记事件 0；SCC 0 |
| R1-4 | `TurnFinalizer` 收敛三条尾路径 | `runtime/turn_finalizer.py` | `_finalize_cancelled(910)`、`_finalize_error(967)`、`_finalize_failed(1087)` 行为等价，现有恢复类用例全绿 |
| R1-5 | 基线快照入库 | `docs/audit/gate-baseline.json`（**入库**） | 含 `commit`、`sql_sites=42`、22 条指纹、事件 kinds、`size_baseline`；`--write-baseline` 才能刷新 |

**R1 退出标准**：`pytest -q` **≥356 passed / 0 failed**（R1 基线，含新增 51 例）；门禁脚本 0 失败；事件 catalog 覆盖 100%；`git revert` 单提交可回滚且行为不变。冻结标签 `r1-freeze-20261201` → `44a70b0`。

**事件口径**：42 是 EventBus 目录（38 个直接 `emit` 字面量 + 4 个 `harness_index_*` 经 `_emit` 转发）；52 是 R0 审计正则快照，多出的 10 个全部是 `adapters/` 内部流事件（`approval`、`cancelled`、`completed`、`dom`、`login_required`、`status`、`text_delta`、`thread_status`、`turn_completed`、`warning`），逐条行号见 `EVENT-COUNT-RECONCILIATION.md`。对外只引用 42。

**Hook 失败策略**（R3 落骨架时执行）：安全类 **Fail-closed** —— `before_turn` / `before_tool` 的权限与门控钩子异常即视为拒绝，不得执行工具；观察类 **Fail-open** —— `after_tool` / `after_turn` / `on_error` / `on_context_build` 异常只写 `harness_hook_failed` 并继续轮次。

### 4.2 R2（拆门面与运行时）——按新行数调整

| 目标 | 现状 | 阈值 | 拆法 |
|---|---|---|---|
| `application/service.py` | 1,837 | ≤400 | 按域拆 6 服务（sessions/tasks/memory/collaboration/supervision/models），`AppService` 退化为组合根 + 兼容门面；`harness_tool_capabilities()` / `harness_index_status()` 归 `HarnessService`（新增第 7 个域服务） |
| `runtime/session_worker.py` | 1,194 | ≤500 | 拆 `TurnLifecycle`（创建/终态/中断）+ `ExecutionPipeline`（adapter 装配 + 事件桥接），worker 只留队列与循环 |
| `runtime/manager.py` | 698 | 不强制拆 | 若拆，必须保持单一状态写入者 |

**R2 风险**：H2 的 `IndexBuildCoordinator` 在 `create_session` 后由 manager 调度；拆 manager 时该调用点必须保持一次且仅一次（`test_harness_surface.py` 已断言二次 `schedule` 返回 False）。

### 4.3 R3（事件与调度 + Hook System 骨架）

- emit 入队 + 单 dispatcher；`ExecutionEventRecorder`、`EventHub`、`SubscriptionRuntime`、`SignalHub`、`Supervisor` 改异步消费者。
- `runtime/scheduler.py` 统一并发额度，四个 adapter 接入（修 ARCH-07）。
- **Hook System 骨架**（新增，见总纲 §6.1）：注册表 + 六个执行点 + 异常隔离 + `harness_hook_*` 审计事件；**默认空注册时行为等价**。
- 退出标准：token 级事件不再同步写库；Web 路线并发受配置约束；事件丢失率 0；空 hook 下 F1–F14 全绿。

### 4.4 R4（记忆与配置收敛）

- M2/M3 为唯一记忆源；`runtime/memory.py` 降级只读兼容层。
- Supervisor / harness 配置迁表；删除 `session_deletion.py` 内的 settings SQL。
- 退出标准：记忆读写只走一套 API；删除会话无孤儿配置；`supervisors` 无 SQL；SQL 指纹白名单从 22 条继续下降（删除只提示，不阻断）。

## 5. 与 Harness 阶段的接口约定

| 约定 | 内容 |
|---|---|
| H3 开工前置 | R1–R4 全部完成且 F1–F14 全绿 |
| R 阶段允许的 Harness 改动 | 仅 hotfix（缺陷修复），不得新增引擎能力 |
| Harness 新增事件 | 必须在 `events/catalog.py` 登记后才可 emit（R1 后生效） |
| Harness 新增工具 | 必须走 `tools/registry.py`，`executable` 与 `boundary` 必填（H2 已建立） |
| 回滚点 | R1–R4 各自独立 commit；每次打 `r<N>-done-YYYYMMDD` 轻量标签 |

## 6. 复现与证据

- 扫描脚本：`artifacts/audit/scan.py`、`kinds.py`、`dups.py`（AST，只读）。
- 本次重校输出：`artifacts/audit/inventory.json`、`event_kinds.json`、`duplicates.json`（已被本次重跑覆盖为最新基线）。
- 真实运行证据：见 `docs/harness/H2-STATUS-20261201.md` §7.5（release 构建 + 真实模型 + 559 文件索引 + 两次 `read_file`）。
