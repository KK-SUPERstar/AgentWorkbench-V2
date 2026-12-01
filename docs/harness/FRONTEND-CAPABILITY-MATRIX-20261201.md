# 前后端能力对应矩阵与缺口补齐计划

> 盘点时点：`r1-freeze-20261201`（`44a70b0`）
> 口径：总纲 v2 §0.1 的五态 —— `已接入` / `部分接入` / `无入口` / `仅内部基础设施` / `外部 Adapter 不支持`
> 证据：后端路由 `src/agent_workbench/api/routers/*.py`；前端 `frontend/lib/**`（文件:行号）；Flutter 测试 `frontend/test/`

## 1. 结论先行

- 25 项已交付/已登记能力中：**已接入 9、部分接入 7、无入口 4、仅内部 3、Adapter 不支持 2**。
- 4 个 `无入口` 全部是"后端可用、前端没入口"：引擎级设置、Harness 预算汇总/用量、运行诊断（`/stats`/`/info`）、会话语义信号。
- 1 个 `部分接入` 属安全相关，必须优先补：**uncertain 投递的副作用明细**（`/recovery/{id}/effects` 无前端调用），用户做"重试/放弃"裁决时看不到已执行了哪些外部操作。
- 现有 Flutter 覆盖并不薄：会话/消息/工具卡/错误卡/恢复/任务/记忆/协作/监督/设置都有真实页面；缺口集中在 **Harness 治理面**，不是主流程。

## 2. 能力矩阵（H1 / H2 / R1）

| # | 能力 | 阶段/所有者 | 后端入口 | Flutter 入口 | 状态 |
|---|---|---|---|---|---|
| 1 | 预算四类上限 + 轮内/工具后双检 | H1 `runtime/budget.py` | `/tasks/{id}/budget`、`/budget-events`、`/harness/budget/{scope}`、`/harness/usage/{scope}` | `tasks_page.dart` 预算卡、`inspector.dart:90-94` 任务预算 | 部分接入（缺 Harness 汇总与用量历史） |
| 2 | 轮次中断 + 部分输出留存 | H1 `session_worker` | `assistant_interrupted`、`turn_finished(interrupted)`、`/sessions/{id}/errors` | `workbench_page.dart` 消息流、`error_card.dart` | 已接入 |
| 3 | 七类连接错误 + 退避 + 四层错误卡 | H1 `providers/{errors,retry}.py` | `/sessions/{id}/errors`、`/context.latest_error`、`session_connection` | `error_card.dart:1-254`、`status_bar.dart` | 已接入 |
| 4 | 恢复与 uncertain 投递处置 | H1 `runtime/recovery` | `/tasks-recovery`、`/recovery/uncertain`、`/recovery/{id}/actions`、`/resolve` | `tasks_page.dart:149-259`（列表 + resolve） | 部分接入（缺 `/recovery/{id}/effects`） |
| 5 | 外部副作用幂等与缓存复用 | H1 `runtime/side_effects.py` | 副作用记录、`uncertain` 状态 | 仅 uncertain 处置入口 | 部分接入（无副作用时间线） |
| 6 | 失败重试 / 继续生成 | H1 | `/sessions/{id}/retry`、`/continue` | `composer.dart`、`app_store.retryTurn/continueRequest` | 已接入 |
| 7 | 执行守卫策略与阻断事件 | H1 `runtime/guard.py` | `/harness/guard/settings`、`/harness/guard/events` | `settings_page.dart:245` 策略卡、`:91` 事件列表 | 已接入 |
| 8 | 任务创建 / 暂停 / 恢复 / 取消 | H1 `runtime/manager.py` | `POST /tasks`、`/pause`、`/resume`、`/cancel` | `tasks_page.dart:189-218`（暂停/恢复/取消） | 部分接入（**创建任务无入口**） |
| 9 | Turn 验证人工裁决 | H1 | `/verifications/pending`、`/verifications/{turn}/resolve` | `tasks_page.dart:152,259` | 已接入 |
| 10 | 工具注册表能力矩阵（registered vs executable） | H2 `tools/registry.py` | `/harness/tools` | `settings_page.dart:271,410-430` | 已接入 |
| 11 | 工具权限门控（read/write/terminal） | H2 `tools/middleware.py` | `/sessions/{id}/permissions` | `composer.dart:209`、`new_session_dialog.dart:274`、`inspector.dart:107` | 已接入 |
| 12 | 文件索引状态四态 | H2 `runtime/index_builder.py` | `/harness/index/{id}`、`harness_index_*` 事件 | `status_bar.dart` chip、`app_store.loadIndexStatus` | 已接入 |
| 13 | 重复读取提示（只提示不阻断） | H2 `tools/middleware.py` | `harness_file_read_advice` | `status_bar.dart` 提示 pill | 已接入 |
| 14 | 索引构建取消 / 手动重建 | H2 | `IndexBuildCoordinator.cancel/close` | 无按钮（仅随会话关闭） | 部分接入 |
| 15 | 账本容量裁剪 / 附件保留 20 | H2 | `tools/file_index.py` 内部策略 | — | 仅内部基础设施 |
| 16 | MCP 实际执行 | H2 登记 / D3 | `mcp:agent-workbench` 登记，`executable=false` | 能力矩阵显示"不可执行"+ note | 外部 Adapter 不支持 |
| 17 | Skills 运行时 | H2 登记 / D4 | `skills` 源 `executable=false` | 同上 | 外部 Adapter 不支持 |
| 18 | tree-sitter 符号解析 | H2 / D5 | `parser=regex` | — | 仅内部基础设施 |
| 19 | `git_diff` 工具 | H2 | `tools/git_tools.py` | `tool_card.dart` 文本结果 | 部分接入（无结构化 diff 视图） |
| 20 | 事件目录 / 状态机 / SQL 门禁 / TurnFinalizer | R1 | 内部 | — | 仅内部基础设施 |
| 21 | 引擎级 Harness 设置 | R1 路由 | `GET/PUT /harness/settings/{engine}` | 无调用 | 无入口 |
| 22 | Harness 预算汇总与用量 | R1 路由 | `/harness/budget/{scope_kind}/{scope_id}`、`/harness/usage/...` | 仅任务级预算，无汇总页 | 无入口 |
| 23 | 运行诊断（统计 / 信息 / 崩溃） | R1 路由 | `/stats`、`/info`、`/crash` | 无调用 | 无入口 |
| 24 | 会话协作信号与活跃协作 | R1 路由 | `/sessions/{id}/signals`、`/sessions/{id}/collaborations` | 拓扑页只读 `/collaborations` 列表 | 无入口 |
| 25 | 记忆检索 | R1 前既有 | `/memory/search` | 记忆页本地过滤，未调后端检索 | 部分接入 |

## 3. 缺口补齐计划

优先级按"用户是否会被卡住 / 是否安全相关"排，不按代码量排。

| 缺口 | 优先级 | 归属阶段 | 做法（真实数据，不做占位） | 验收 |
|---|---|---|---|---|
| G1 uncertain 副作用明细（#4/#5） | **P0** | R2.6 前置小批 | `ApiClient.recoveryEffects(id)` + 任务页恢复抽屉列出 effects（工具名/状态/时间/错误），与已有 resolve 按钮同屏 | 真实造一条 `uncertain`，能在界面看到副作用并完成裁决 |
| G2 任务创建入口（#8） | P1 | H3 首批（与 Harness 中心框架同批） | 任务页"新建任务"表单（目标/预算/成员），复用 `POST /tasks` 契约 | 建任务→派发→预算触发全链路可见 |
| G3 引擎级设置页（#21） | P1 | H3 首批 | Harness 中心"引擎设置"区：工具/文件/保障/预算四引擎的设置读写，直接映射 `/harness/settings/{engine}` | 每项设置保存后回读一致，审计事件可查 |
| G4 预算总览与用量（#1/#22） | P1 | H3 首批 | 总览页汇总各 scope 预算/用量/触发次数；数据来自 `/harness/budget|usage`，聚合缺路由则在 HarnessService 暴露只读聚合（不新增业务规则） | 数字与 DB 计数一致；无数据显「未知」+ 原因 |
| G5 索引取消/重建（#14） | P2 | H4 前后 | 索引区加"重建""取消"按钮，接现有 coordinator 能力 | 取消后 chip 回 idle，重建产生新 build_id |
| G6 结构化 diff 视图（#19） | P2 | H4 前后 | 工具卡识别 `git_diff` 后渲染增删行，保留原文折叠 | 真实仓库改动可用 |
| G7 会话信号/活跃协作（#24） | P2 | H4（与 DAG 协作同批） | 拓扑页展示 peer 信号流与活跃协作计数 | 两个会话互发信号可见 |
| G8 记忆后端检索（#25） | P2 | H4 | 搜索框改调 `/memory/search`，保留本地过滤作 fallback | 关键词命中来自后端结果 |
| G9 运行诊断页（#23） | P3 | H6 诊断区 | 版本/DB 版本/迁移号/崩溃记录聚合 | 与 `/info`、`/stats` 一致 |

## 4. Harness 管理中心导航与建设节奏

不等到 H6 一次性建九区；**每个引擎交付时同批建自己的区**。H6 只做整合与设计统一。

| 导航区 | 数据来源（已存在/将建） | 建设时点 |
|---|---|---|
| 总览 | `/stats`、`/info`、事件聚合、预算汇总 | H3 首批（G4 同批） |
| 工具引擎 | `/harness/tools`、工具调用账本 | H3 首批（设置页能力迁入） |
| 文件智能 | `/harness/index/{id}`、read advice、索引策略 | H3 首批 |
| 执行保障 | `/harness/guard/*`、`/recovery/*` | H3 首批（G1 已补 P0） |
| 预算 | `/harness/budget`、`/harness/usage`、`/tasks/{id}/budget-events` | H3 首批（G4） |
| 上下文 | H3 新增：窗口占用、压缩记录 | H3 同批 |
| 缓存 | H3 新增：命中率、失效原因、稳定前缀 | H3 同批 |
| 规划 | H4 新增：DAG、节点状态、接管 | H4 同批 |
| 模型路由 | H5 新增：注册、健康、匹配、转移 | H5 同批 |

**禁止**：先把九个空壳页建出来再填数据；未建设引擎在导航中显示"未启用"并注明原因，不显示假指标。

## 5. R2.2 / R2.3 联合验收复核（2026-12-01）

复核方法：把 `src/agent_workbench/api/` 的 131 条路由与 `frontend/lib/**` 的路径字面量（`$var` / `${...}` 归一为 `{}`，逐段通配）逐条比对。**33 条路由在 Dart 侧没有任何调用**（含变量拼接后仍无命中）。下表只登记本次新发现的，已有 G1–G9 不重复。

| 缺口 | 路由 | 影响（按四要素判断） | 优先级 | 归属 |
|---|---|---|---|---|
| **R2-G1** uncertain 裁决缺少副作用明细 | `GET /recovery/{id}/effects` | 与 G1 同源，本次复核再次确认前端零调用：用户点"重试/放弃"时看不到已经执行的外部操作 | **P0** | ✅ 2026-12-01 已接入 `tasks_page.dart`（见 §5.2） |
| **R2-G2** 会话诊断只能看实时，不能回放 | `GET /sessions/{id}/events`、`/errors`、`/pending` | 状态展示依赖 WebSocket 累积，页面重开即丢；`/errors` 有 `error_card` 但只消费事件流，未取历史 | P1 | ✅ 2026-12-01 已接入 `session_diagnostics_dialog.dart`（见 §5.3） |
| **R2-G3** 任务详情与跨会话视图缺入口 | `GET /tasks/{id}`、`/tasks/{id}/sessions`、`/tasks/{id}/usage` | 任务页只有列表 + 预算/轮次/投递胶囊，无单任务详情页；跨会话归属与用量无法核对 | P1 | ✅ 2026-12-01 已接入 `tasks_page.dart` 详情面板（见 §5.4） |
| **R2-G4** 协作只能启停，不能完结 | `POST /collaborations/{id}/finish`、`GET /collaborations/{id}/edges`、`GET /sessions/{id}/collaborations` | 拓扑页有 pause/resume/stop，缺 finish；边数据靠列表接口自拼 | P2 | ✅ 2026-12-01 完结与归属已接入 `topology_page.dart`（见 §5.5） |
| **R2-G5** Agent 归档与 Web 账号占用无入口 | `POST /agents/{id}/archive|unarchive`、`GET /web-accounts/{id}/busy` | Agent 只能建/改/删，不能归档；账号"占用中"只在创建时由后端拒绝，界面不预先提示 | P2 | ✅ 2026-12-01 已接入（见 §5.6） |
| **R2-G6** 记忆运维动作缺入口 | `GET /memory/search`、`GET /memory/files`（列表）、`GET /memory/spaces/{id}`、`POST /memory/archives/{id}/import` | G8 只登记了检索；本次补登"文件列表/空间详情/归档恢复到其他会话"三项，均无入口 | P2 | ✅ 2026-12-01 已接入 `memory_page.dart`；`import` 经核实为**误登记**（`session_dialogs.dart` 一直有调用），见 §5.7 |

判定：`R2-G1` 阻止 R2.6 冻结；`R2-G2…R2-G6` 属存量缺口，按表中阶段处理，**不得**在 R2.4/R2.5 的等价重构提交里顺手夹带。

### 5.1 门禁接管后的全量缺口（R2-G7…R2-G11）

`scripts/check_feature_parity.py` 上线后，人工清单不再是唯一来源：脚本静态扫出 139 条路由，
其中 20 条无 Flutter 入口，全部登记在 `docs/audit/feature-parity.json`（带 `gap`/`stage`/`gap_reason`）。
`R2-G1…R2-G6` 与上文一一对应（G1 已闭环）；本次新增登记：

> 截至 R2-G11 收口，白名单已清零（`0 detected / 0 registered`，`RESULT: PASS`），
> 139 条路由每条都有真实前端入口或被显式豁免。

| 编号 | 缺口 | 路由 | 阶段 |
|---|---|---|---|
| **R2-G7** | 会话生命周期动作不完整 | `GET|PATCH /sessions/{id}`、`POST /sessions/{id}/unarchive`、`GET /sessions/{id}/permissions` | ✅ 2026-12-01 已接入 `session_info_dialog.dart`（见 §5.8） |
| **R2-G8** | 历史回放类接口无入口 | `GET /sessions/{id}/tool-calls`、`/signals`、`GET /system/logs/trace/{id}` | ✅ 2026-12-01 已接入诊断面板（见 §5.9） |
| **R2-G9** | Supervisor 视角缺失 | `GET /supervisors/sessions/{id}/supervisor`、`GET /supervisors/{id}/alerts` | ✅ 2026-12-01 已接入（见 §5.10） |
| **R2-G10** | 引擎级设置与预算无界面 | `GET|PUT /harness/settings/{engine}`、`GET /harness/budget|usage/{scope_kind}/{scope_id}` | ✅ 2026-12-01 已接入（见 §5.11） |
| **R2-G11** | 系统诊断信息未接入 | `GET /system/info|stats|crash` | ✅ 2026-12-01 已接入（见 §5.12） |

白名单按**身份指纹**冻结（`METHOD` + 归一化路径），不是数量上限：不能新增、不能等量替换，
修好后不清理也算失败（`tests/test_feature_parity_gate.py` 的
`test_new_gap_fails` / `test_equal_size_replacement_fails` / `test_fixed_gap_reappearing_fails`
锁住了这三条）。

### 5.2 R2-G1 已完成（2026-12-01）

后端 `GET /recovery/{delivery_id}/effects` 早已存在，缺的只是前端。补齐后的行为：

| 能力 | 落点 | 验证方式 |
|---|---|---|
| 选中未确认投递即拉副作用明细 | `tasks_page.dart` → `ApiClient.recoveryEffects()` | Widget 测试断言 `GET /recovery/{id}/effects` 恰好发出 1 次 |
| 逐条展示 `tool_name · status · policy [· error]` | 「外部副作用（N）」区块 | Widget 测试断言文案与风险计数 |
| 重投前把未完成/未知副作用写进确认框 | `_requeueWarning()` | Widget 测试断言确认框含 `write_file(uncertain)` 与核实要求，且点「确认」发出 `POST /recovery/{id}/resolve` |

测试文件 `frontend/test/recovery_effects_test.dart`（4 例），用 `MockClient` 顶在传输层：
URL 拼接、请求体、状态码分支、JSON 解码全部走生产方式，只有 socket 不真的打开。
顺带修掉一个既有 bug：首屏 `_selectedDeliveryId` 在 `setState` 之后才落定，导致首次进入
actions 永远为空。

### 5.3 R2-G2 已完成（2026-12-01）

执行事件、失败轮次、待消费投递三样数据原本只能从 WebSocket 实时流里看，页面一关就没了。
现在工作台头部有「会话诊断」入口，三个页签分别对应三个接口：

| 页签 | 后端 | 展示 |
|---|---|---|
| 事件回放 | `GET /sessions/{id}/events` | `kind` · 相对时间 · `tool_name`/`status` · payload 摘要（最多 3 个键，单值截断） |
| 错误 | `GET /sessions/{id}/errors` | 最近一次失败高亮（分类/错误码/HTTP 状态/是否可重试/轮次）+ 历史列表 |
| 待处理 | `GET /sessions/{id}/pending` | 真实计数，并写明「0 只说明队列清空，不代表会话空闲」 |

测试 `frontend/test/session_diagnostics_test.dart`（5 例）：打开面板即断言三个请求各发一次；
切页签看到真实字段；点「重新读取」请求数变 2；后端 500 时显示错误与重试按钮，不静默空列表。

### 5.4 R2-G3 已完成（2026-12-01）

任务详情面板原来只消费 `/tasks/{id}/budget|turns|deliveries|budget-events`，三样信息缺失：

| 缺失 | 后端 | 现在展示 |
|---|---|---|
| 单任务完整实体 | `GET /tasks/{id}` | 「约束」「验收」两个区块（`constraints` / `acceptance` 逐键展开） |
| 参与会话 | `GET /tasks/{id}/sessions` | 「参与会话 (N)」，id 经 store 里的会话名映射 |
| 聚合用量 | `GET /tasks/{id}/usage` | 轮次 / 模型调用 / Token / 工具调用 / 投递数 |

用量是后端 SQL 聚合结果，前端不做估算；接口失败时显示「用量数据不可用（接口未返回）」，
不假装是 0。

测试 `frontend/test/task_detail_test.dart`（4 例）：选中任务后三个请求各一次；约束与验收
文本来自详情接口（列表接口没有这两个字段）；用量数字与后端返回一致；参与会话逐条列出。

### 5.5 R2-G4 已完成（2026-12-01）

「结束协作」和「完结协作」是两件事，之前界面只有前者：`stop` 只是切断消息流，`finish` 还会把
协作置为 ended、关联任务置为 completed、取消未投递的投递、关闭信号并广播 `collaboration ended`。
现在拓扑页面板同时提供两者，并按后端返回如实回显：

| 后端返回 | 界面 |
|---|---|
| `{status: ok, state: ended}` | 「协作已完结，关联任务已标记完成」 |
| `{status: ok, note: 协作已处于 ended 状态}` | 原样显示 note，不谎称刚完结 |
| `{status: error, error: ...}` | 「完结失败：…」 |

会话节点的「相关协作」改为 `GET /sessions/{id}/collaborations` 的真实计数，并列出前 4 条归属，
不再用前端按 `initiator/partner` 猜。

测试 `frontend/test/collaboration_finish_test.dart`（3 例）：选中节点即请求该会话的协作；
完结在确认前不发请求、确认后发出带 reason 的 `POST .../finish` 并回显结果；取消不发请求。

### 5.6 R2-G5 已完成（2026-12-01）

Agent 归档原本在界面上「有按钮但门禁看不见」：`agent_dialog` 用
`'/agents/${id}/${restore ? 'unarchive' : 'archive'}'` 拼路径，静态解析不出唯一路由，
`dynamic_calls` 只能把它当例外登记。现在拆成 `ApiClient.archiveAgent/unarchiveAgent`
两个写死路径的方法，`dynamic_calls` 里那条例外也随之删除——门禁重新能看见它。

| 能力 | 后端 | 落点 |
|---|---|---|
| Agent 详情 | `GET /agents/{id}` | 详情面板新增「创建 / 更新」两行（列表接口不保证时间戳稳定） |
| 归档 / 取消归档 | `POST /agents/{id}/archive|unarchive` | 同一个按钮按 `archived` 切换，走两条确定路由 |
| 账号占用 | `GET /web-accounts/{id}/busy` | 账号列表逐条标「占用中」，删除占用中的账号先弹确认 |

测试 `frontend/test/agent_accounts_test.dart`（5 例）：选中即请求详情；归档与取消归档各自
命中对应路由；账号占用状态来自后端逐条查询；删除占用账号在确认前不发 DELETE，确认后才发。

### 5.7 R2-G6 已完成（2026-12-01）

**先纠一处误登记**：`POST /memory/archives/{id}/import` 被登记成缺口，但
`session_dialogs.dart` 早就在调它（`{'target_scope': _targetScope}`）。门禁当时看不见，
是因为 manifest 里只要写了 `gap` 字段就无条件计入，不再校验调用证据。改成 `ui` 绑定后
门禁报 `baseline gap no longer detected`，说明它确实有调用方，于是从白名单删除。
这条教训已写进 §5.1 的指纹规则：**白名单只按身份指纹冻结，不按数量**。

三条真缺口补齐：

| 能力 | 后端 | 落点 |
|---|---|---|
| 空间详情 | `GET /memory/spaces/{id}` | 选中空间时并发拉详情，pills 下补「状态 / 归属 / 创建」一行；切换空间先清空再取，不残留上一空间 |
| 跨空间检索 | `GET /memory/search?q=` | 条目搜索框提交时同时打全库检索，命中块显示「跨空间命中 N 条」，点击跳到所属空间 |
| 记忆文件总览 | `GET /memory/files` | 新增第 6 个页签「文件」：scope · 字数 · 首行摘要，点「打开」复用 `MemoryFileDialog` |

行内检索与跨空间检索是两件事：前者按 `space_id` 过滤当前空间条目，后者是全库范围，
所以搜索框一次提交会发两个请求，界面分开显示，不合并成一个「搜索结果」列表冒充。

测试 `frontend/test/memory_ops_test.dart`（7 例）：进入页面即请求默认空间详情；
点击另一个空间把详情请求切过去且不残留旧值；搜索提交发出带 `q` 的检索并渲染命中；
点命中跳到所属空间并清空命中块；文件页签列出文件与字数；从文件页签打开 scope 进入对话框并读回内容；
无文件时给空态而不是空白列表。

### 5.8 R2-G7 已完成（2026-12-01）

会话的「改名 / 记忆开关 / 权限明细 / 恢复归档」此前都没有界面：名称只能由后端生成，
权限只从 `/context` 里顺带读出布尔值，看不到凭据人和时间；归档后的会话在默认列表消失且无法恢复。

新增 `session_info_dialog.dart`，从会话头部 `Icons.info_outline` 进入，一个面板覆盖四个接口：

| 能力 | 后端 | 交互 |
|---|---|---|
| 会话详情 | `GET /sessions/{id}` | 打开即拉，显示路由 / 模型 / Agent / 工作区 / 状态 / 最近更新 |
| 重命名与记忆开关 | `PATCH /sessions/{id}` | 保存名称、切换记忆注入；只传变化字段，名称未变则不发请求 |
| 权限明细 | `GET /sessions/{id}/permissions` | 权限布尔项 + 每条授权记录（凭据人 / 时间 / 是否撤销 / 原因） |
| 恢复归档 | `POST /sessions/{id}/unarchive` | 仅归档会话显示；可选「同时恢复订阅」，按勾选传 `restore_subscriptions` |

`ApiClient` 相应新增 `updateSession` / `sessionPermissions` / `unarchiveSession`，路径写死，
不再用字符串拼接，门禁能静态看见。

测试 `frontend/test/session_info_test.dart`（8 例）：打开即两次 GET；改名发出 `PATCH name` 并回调外部刷新；
名称未变不发请求；空名称被拒绝；记忆开关发出 `memory_enabled`；归档会话按勾选带
`restore_subscriptions=true`；未归档会话不显示恢复按钮；读取 500 时显示错误并可从头部重试。

### 5.9 R2-G8 已完成（2026-12-01）

历史回放这三条都在「事后可核对」这一条线上，落点统一到会话诊断面板：

| 能力 | 后端 | 落点 |
|---|---|---|
| 工具调用历史 | `GET /sessions/{id}/tool-calls` | 新增页签「工具调用 (N)」：工具名 / 时间 / 状态 / 耗时 / 失败原因，空态说明只读对话不产生记录 |
| 协作信号 | `GET /sessions/{id}/signals` | 新增页签「协作信号 (N)」：对端名 / 状态 / 待投递数 / 最近事件与年龄 / stale 标记；空态说明单独会话永远是空的 |
| trace 反查 | `GET /system/logs/trace/{id}` | 失败轮次每行带「trace 日志」按钮，打开 `TraceLogsDialog`，按分类汇总并逐条列出时间 / 分类 / 事件 / 消息 |

面板从 3 页签扩到 5 页签，`_load` 用一次 `Future.wait` 并发拉五份数据；任一失败显示红色
banner 并可重试，不静默空列表。`ApiClient` 新增 `sessionSignals` / `traceLogs` 两个确定路径方法。

测试 `frontend/test/session_replay_test.dart`（7 例）：打开即拉 tool-calls 与 signals；
工具页签渲染工具名/状态/失败原因；工具空态；信号页签渲染对端、待投递数与 stale；信号空态；
点 trace 日志按 `t1` 反查并显示分类汇总与两条记录；trace 空态。

### 5.10 R2-G9 已完成（2026-12-01）

监督器的两个视角此前都缺：会话不知道自己被谁审查，监督器自己的告警只能从全局流里猜。

| 能力 | 后端 | 落点 |
|---|---|---|
| 会话的监督绑定 | `GET /supervisors/sessions/{id}/supervisor` | 会话信息面板新增「监督者」块：名称 / 模式 / 启停 / 审查目标数 / 是否自动暂停；未绑定则明说「不会被自动审查」 |
| 单个监督器的告警 | `GET /supervisors/{id}/alerts` | 监管页右侧详情在摘要下新增「该监督器告警 (N)」，逐条列 severity + message；失败时显示「读取失败」并可重试，**不降级成 0 条** |

注意后端告警字段是 `severity`（不是 `level`），新块按 `severity` 取色，`level` 仅作兼容回退。
全局流（`alerts/all`）与单监督器列表是两份口径，界面上分开放，不互相顶替。

测试 `frontend/test/session_info_test.dart` 扩到 10 例（新增未绑定说明、绑定后显示名称/模式/目标数），
`frontend/test/supervision_alerts_test.dart` 4 例：选中监督器即拉自己的告警；全局流里的告警不会
冒充成本监督器的告警；切换监督器换请求且不残留旧数据；读取失败显示错误并可重试。

### 5.11 R2-G10 已完成（2026-12-01）

引擎级设置与用量此前只有后端能力，没有任何界面；调用方还是手工 curl。

| 能力 | 后端 | 落点 |
|---|---|---|
| 引擎设置读取 | `GET /harness/settings/{engine}` | 设置页「引擎设置」卡片：引擎名输入框（默认 `guard`）+ 读取按钮 + 键列表，每行显示 `_shortJson` 摘要与「编辑」 |
| 引擎设置写入 | `PUT /harness/settings/{engine}` | 「编辑」弹 JSON 对话框，`jsonDecode` 成功才发 PUT（body `{key, value}`），成功后重读；解析失败只在页面报「值不是合法 JSON」且**不发请求** |
| 会话预算 | `GET /harness/budget/{scope_kind}/{id}` | 会话诊断面板第 6 页签「用量与预算」：输入/输出/缓存读/缓存写/cost 五行汇总 + `by_provider` / `by_model` 分桶 |
| 分桶用量 | `GET /harness/usage/{scope_kind}/{id}` | 同页签下半部，独立按 provider 分桶展示 |

**成本三态**必须区分：`known` 显示金额、`partial` 显示金额并注明「部分记录缺价格」、
`unknown` 显示「未知（无价格记录，不按 0 计算）」。`unknown` 渲染成 `$0` 属于伪造指标，测试
`成本状态未知时不显示成 0 美元` 专门锁这条。

测试 `frontend/test/harness_console_test.dart` 6 例：诊断面板按会话作用域拉 budget+usage 并显示
`session / s1`、1200/300、`$0.42`；unknown 不出现 `$0`；partial 有注明；设置页默认读 `guard` 并渲染
真实键（`policy`/`max_rounds`）；编辑 `max_rounds` 为 `7` 后 PUT 的 `value` 是数字类型而非字符串；
非法 JSON 不发 PUT 且说明失败环节。

**实现坑**：`_EngineValueDialog` 若把构造参数命名为 `key` 会与 `Widget.key` 冲突（`key` 必须是
`Key?`），编译报 `The return type of the method ... is 'String'`；字段名改用 `settingKey`。
对话框内的 `TextEditingController` 也必须由对话框自己的 `State` 释放——在 `showDialog` 之后立刻
`dispose` 会在退场动画期间被 `TextField` 使用。

### 5.12 R2-G11 已完成（2026-12-01）

系统诊断三个接口此前只能手工 curl，界面上能看到的只有「状态：ready」和 PID。
新建 `frontend/lib/ui/dialogs/system_diagnostics_dialog.dart`（入口在设置页「后端进程」卡片的
「系统诊断」按钮），一次 `Future.wait` 并行拉三个接口，分三个页签：

| 能力 | 后端 | 展示内容 |
|---|---|---|
| 进程身份 | `GET /system/info` | PID / 父 PID / 监听地址 / 版本 / 就绪状态 / 启动时间 / 已运行时长 / Migration 版本 / WS 客户端数 / 数据目录 / 日志目录 |
| 运行统计 | `GET /system/stats` | 会话总数（含归档）/ 任务总数 / WS 客户端 / 待发队列 / 丢弃事件数；丢弃 > 0 时给出「实时视图可能缺帧」的警示 |
| 崩溃日志 | `GET /system/crash` | 最近 50 条崩溃记录：事件名 + 时间 + side + session + 错误原文（可选中复制） |

三条失败路径都按「不伪装」处理：接口报错时显示「读取系统信息失败 + 重试」，
页签内容写「进程信息不可用」，**不**退回成全 0 统计，**不**显示默认的「已就绪」。

测试 `frontend/test/system_diagnostics_test.dart` 8 例：打开即真实请求三个接口；进程页字段渲染
（含 `Migration 6` 与 `1h 2m 5s` 时长换算）；统计页数值；WS 丢弃警示；崩溃条目渲染；
无崩溃时明说没有；接口 500 时报错并可重试且不出现伪装健康态；设置页按钮能真的打开该对话框。

至此 R2-G1…G11 全部闭环，能力对齐白名单清零。

### 5.13 客户端全局字号调节（独立前端功能）

见 `frontend/lib/ui/font_scaler.dart` / `typography.dart`：字号以 `AppStore.fontScale` 为唯一来源，
经 `MediaQuery.textScaler` 派生到全局，设置页「外观」卡片提供 85%–150% 滑块与四档预设，
另有一路独立的等宽字体缩放供代码编辑器使用。该功能与门禁缺口无关，作为独立提交推进。

## 6. 门禁与验收接入

1. 每阶段验收报告必须附本矩阵的更新版（只增不改历史行，用"变更"列标注）。
2. 冻结前检查：本阶段新增/变更能力中 `无入口` 数量必须为 0；存量 `无入口` 按 §3 的归属阶段处理。
3. `flutter analyze` 0 error/0 warning、`flutter test` 全绿、F13 全绿是 F15 的前置。
4. 真实运行验收：每补一个入口，必须有"真实后端 + 真实桌面"的一次操作证据（事件序列或截图 + 对应事件 id）。
5. **自动化门禁（2026-12-01 起）**：`python scripts/check_boundaries.py` 内含第 5 条规则
   （前后端能力对齐），CI 亦单独跑 `scripts/check_feature_parity.py`；两者的负例复核脚本为
   `scripts/verify_parity_gate_negatives.py`。
