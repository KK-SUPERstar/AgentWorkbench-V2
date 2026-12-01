# 计划书 A：多 Agent 群组会话产品线

- 归属：Agent A（产品功能开发线）
- 工作目录：`G:\AW-GROUP`（独立 git worktree）
- 分支：`feature/group-collaboration`
- 基点：建议 `d891e0e`（当前主线 HEAD，含已验证的群组提交）
- 主树 `G:\AgentWorkbench` **只读**：A 不得写入、不得 `git checkout`/`stash` 主树
- 计划编制：Agent B（治理线），2026-12-01
- 验收方：Agent B

---

## 0. 起点事实（今天实测，不是估计）

| 项 | 现状 |
|---|---|
| 后端群组 | 已交付：`runtime/group_ops.py`（`GroupOpsMixin`）、`api/routers/groups.py` 17 条 REST、Migration 13（`agent_groups` / `group_members`）、事件目录 `group`（critical） |
| 群组测试 | `tests/test_group_relay.py` 9 例；`scripts/acceptance_group_relay.py` 25 项（对方执行，B 未复跑） |
| 前端群组页 | 编译已修复、`analyze` 0 issues、`group_chat_test.dart` 4 例通过（B 修复，`4e0ea0b` / `9db8517`） |
| 门禁 | `routes 156 / missing 0 / gaps 0 / exemptions 5`，`RESULT: PASS` |
| 全量回归 | 后端 443 passed / 1 skipped；前端 84 passed；Release 可构建可运行 |
| **尚未做到** | ① 真实库无群组数据，UI 只有空态截图；② UI 上没跑过一次完整多轮接力；③ WS `group` 事件在 UI 侧的消费没有端到端证据；④ 群组与 Scheduler/EventBus/Hook 的契约未成文 |

**一句话**：群组现在"能编译、能连后端、能发请求"，但"在真实模型下多轮跑通、UI 全程可信"这件事还没有证据。这就是 A 线一期的全部内容。

## 1. 一期目标（5 个可验收结果）

1. 用 **2 个真实 API Agent** 在 UI 上跑出 ≥5 轮自动接力，全过程可截图、可回放。
2. 用户中途插话能改变后续输出；`@成员` 只触发被指定者；暂停/继续/停止三态行为与后端语义一致。
3. `group` WS 事件在 UI 上真实驱动刷新（不靠轮询、不靠手动下拉）。
4. 群组页的失败路径不伪装：请求失败、后端拒绝、预算耗尽、成员被归档，各有明确提示且不显示假进度。
5. 群组控制面与 R3 Scheduler / EventBus / Hook System 的接口契约成文，且群组控制器不另建执行器。

## 2. 边界（明确不做）

- 不改门禁脚本的判定规则，不新增豁免、不扩大白名单——需要新豁免时必须书面申请，由 B 批。
- 不碰 R2 已冻结的能力（G1–G11、字号、诊断、系统信息），除必要的兼容修复。
- 不新建执行器、不复制 Runtime 的调度逻辑；群组只做"确定性接力控制"。
- 不提交 `artifacts/` 与 `.tmp-*`；不 `git push`（AGENTS.md 禁发远端，除非用户解除）。
- 不用 Mock 数据充当验收；Mock 只允许出现在单元/widget 测试里。

## 3. 工作包

### WB-A1 真实模型端到端（最高优先，先做）
- 内容：在本机起真实后端，绑 2 个可用 API Agent（现有 doubao seed / xing free 任选），创建群组，设 `max_rounds=0`，跑 ≥5 轮；期间做一次用户插话、一次 `@指定成员`、一次暂停+继续、一次停止。
- 产出：`artifacts/acceptance/groups/ui-e2e-<日期>/` 下的事件日志、WS 帧、UI 截图序列（每关键动作 1 张）。
- DoD：5 轮接力在 UI 与数据库 `delivery_count` 一致；插话后下一轮内容确实引用插话；停止后无新投递；全程无 `uncertain` 静默重放。
- 证据必须能回答："第 3 轮是谁说的、为什么是它"。

### WB-A2 群组页体验补齐
- 内容：成员身份气泡与角色徽标、流式输出（`assistant_delta`）、轮次进度（当前发言/已投递/上限）、`@` 交互选中态、消息时间与去重、长文本折叠。
- 状态三态：加载中 / 空 / 失败（失败必须给"重试"，不得渲染成 0 轮或空列表）。
- DoD：`flutter analyze` 0 issues；每条新交互都有 widget 测试断言真实请求或真实事件输入。

### WB-A3 WS 事件消费
- 内容：`group` 事件 → store 增量刷新（消息追加、进度更新、状态切换）；断线重连后补拉一次全量；重复事件不产生重复消息（按事件 id / turn id 去重）。
- DoD：拔网线/杀后端再恢复后，UI 不丢轮次、不重复消息；有测试覆盖"重复事件"。

### WB-A4 接口契约
- 内容：在 `docs/ARCHITECTURE-V2.md` §5.2 写清群组控制器 ↔ Scheduler / EventBus / Hook System 的调用方向、幂等键、失败语义；明确"群组不持有执行器"。
- DoD：契约里每个字段都能在代码里找到对应实现或明确标注"未实现"。

### WB-A5 测试扩展
- 后端：接力幂等、失败不接力、预算阻断、重启恢复、并发创建群组。
- 前端：列表/发送/@/开始暂停/创建 已有 4 例，需补"失败路径"与"WS 事件驱动刷新"。
- DoD：新增测试必须能在无网络、无真实后端的机器上跑过；不允许 `sleep` 等时序脆弱写法。

### WB-A6 交付与提交纪律
- 每个工作包**独立提交**，提交信息带 `R3-A<n>` 前缀；每次提交前本地跑 `flutter analyze` + `flutter test` + 相关 pytest。
- 每完成一个包，向 B 发一次交接单：提交 hash 列表、影响的路由/事件、需要 B 跑哪些验收。

## 4. 与 B 的接口契约

| 事项 | 约定 |
|---|---|
| 新路由 | 必须同时提交 `docs/audit/feature-parity.json` 登记（`kind` + `ui` 入口），否则 B 直接判门禁 FAIL 退回 |
| 新事件 | 必须进 `events/catalog.py` 并写清 critical 与否；前端必须能找到消费点 |
| 数据库迁移 | 只允许新增号，禁止改历史迁移；每次迁移附"从上一版升级"的幂等测试 |
| 提交粒度 | 一包一提交；不得把 lint 修复混进功能提交（这是本次已踩过的坑） |
| 冲突处理 | 与主树冲突由 **A 负责 rebase**，B 只做验收不代改 |

## 5. 验收清单（B 会逐条打勾）

1. `check_boundaries.py --strict-size` PASS，routes 数与 manifest 一致，gaps 仍为 0。
2. 后端全量 `pytest -q` 全绿（当前基线 443 passed / 1 skipped，只允许增加不允许减少）。
3. `flutter analyze` 0 issues；`flutter test` 全绿且新增用例数 ≥ 新增交互数。
4. Windows Release 构建成功，真实启动后群组页可交互（截图 + `pageN.json`）。
5. WB-A1 的端到端证据齐全，能与数据库计数对上。
6. 无 `artifacts/`、`.tmp-*`、密钥进入提交。

## 6. 风险

| 风险 | 处置 |
|---|---|
| 真实模型调用有成本/限流 | 先用现有 2 个已配置 Agent，控制轮次；失败就记录不重试刷量 |
| UI 与后端对"轮次"口径不一致 | 以数据库 `delivery_count` 为准，UI 只展示不计算 |
| 接力死循环或自触发 | 已有 9 例测试守着；新增改动必须保留"仅 completed 触发"断言 |
| 页面不监听 store 类缺陷复发 | 群组页两处已包 `ListenableBuilder`，新增页面同样要求 |

## 7. 时间盒（建议）

- D1：WB-A1 跑通 3 轮 + WB-A4 契约初稿
- D2：WB-A1 完成 5 轮与全部控制动作 + WB-A2 体验补齐
- D3：WB-A3 + WB-A5 + 提交交接单
