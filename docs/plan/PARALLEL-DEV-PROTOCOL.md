# 并行开发协议（A/B 双线）

- 生效：2026-12-01
- 适用范围：`G:\AgentWorkbench`（治理主线）与 `G:\AW-GROUP`（功能开发线）
- 依据：`docs/plan/R3-A-GROUP-PRODUCT-LINE.md`、`docs/plan/R3-B-GOVERNANCE-LINE.md`
- 本协议优先于 `AGENTS.md` 中任何与之冲突的旧条款（旧条款已在 AGENTS.md 第 0/1 节就地修订并注明原因）

## 1. 所有权

| 项 | 归属 | 说明 |
|---|---|---|
| `G:\AW-GROUP` / `feature/group-collaboration` | Agent A | 独占写入；B 只读不写 |
| `G:\AgentWorkbench` / `feature/flutter-migration` | Agent B | 只做验收、门禁、文档、标签；**不写功能代码** |
| `feature-parity.json` 的豁免名单 | Agent B | A 只能申请，不能自行新增 |
| 标签 `r3-freeze-*` | Agent B | 必须在快照验收通过后打 |
| 产品范围变更 | 用户 | A/B 任一方提出，用户拍板 |

两条边界：

1. **一个提交只有一个作者**。B 不替 A 改冲突、不替 A 补测试；A 不改主树任何文件。
2. **验收只在快照上跑**。不在活的开发树上跑门禁/全量，避免"边跑边被改"。

## 2. 提交与交接

提交格式：`R3-A<n>: <一句话>`，一包一提交，功能与 lint 分开。

A 每完成一个工作包，向 B 交一张交接单（写进 `G:\AW-GROUP\docs\handoff\` 或直接发给 B），至少包含：

```
包号: WB-A1
提交: <hash 列表>
影响面: 新增/修改路由（含 method + path）、新增事件、数据库迁移号
前置条件: 是否需要 B 重启/迁移真实库
已完成的自测: analyze / test / 相关 pytest 的实际输出数字
请 B 验收的项: 例如「5 轮接力 + 停止」「WS 重连补拉」
已知边界: 没做到的部分要自己写出来
```

没有交接单的提交，B 不验收。

### 2.1 投递通道：文件信箱

两条线没有共享聊天通道，用文件信箱投递（目录不入库，`.gitignore` 已忽略）：

```
G:\AgentWorkbench\.handoff\B-to-A\   B 写，A 只读
G:\AgentWorkbench\.handoff\A-to-B\   A 写，B 只读
```

- 只往对方箱子里放文件，**不往对方 worktree 里写**。
- 文件名带日期与包号：`20261201-WB-A1-handoff.md`；同包修订在原文件加 `## 修订 N`。
- A 读 B 的箱用绝对路径即可，不必 merge 主树（两棵树在同一磁盘上）。
- 信箱只是投递；正式结论仍落在 `docs/plan/`、`docs/audit/`。

## 3. B 的验收触发与 SLA

| 触发 | 动作 | 目标时长 |
|---|---|---|
| A 交交接单 | `scripts/check_admission.py --ref <hash> --fast`（规模/对齐/提交卫生/前端 analyze） | 10 分钟内 |
| A 完成一个里程碑 | `--full`（加 pytest、flutter test、Release 构建与真实启动） | 40 分钟内 |
| A 要求紧急修复通道 | 只跑 `--fast` + 受影响用例，事后补 `--full` | 15 分钟内 |

结论只有两种：`PASS`（附数字与证据路径）或 `FAIL`（附失败原文与复现命令）。不写"基本可用"。

## 4. 节奏与里程碑

| 里程碑 | 内容 | 主责 | 出口条件 |
|---|---|---|---|
| R3-M1 | 群组 UI 真实端到端（2 个真实 Agent、≥5 轮、插话/@/暂停继续停止） | A | WB-A1 证据齐全 + B `--full` PASS |
| R3-M2 | 群组页体验与 WS 事件驱动刷新 | A | analyze 0 / test 全绿 / 重连不丢不重 |
| R3-M3 | 契约成文 + 测试扩展 | A | 契约每条能在代码里找到实现或标"未实现" |
| R3-FREEZE | 整体冻结 | B | 快照全量通过 + 真实运行截图 + 报告 |

每日一次同步（不强求长会）：A 报"今天完成哪个包 / 卡在哪"，B 报"验收结论 / 门禁状态 / 是否需要用户拍板"。

## 5. 冲突与合并

- 冲突由 **A 负责 rebase** 到最新 `feature/group-collaboration`；B 只验收结果。
- 合并到主树由 B 执行：`git merge --no-ff`，合并后立刻跑 `--full`，失败则回退合并提交。
- 合并前主树必须干净（除 `artifacts/`、`.tmp-*`）。主树不干净一律不合并。

## 6. 决策权

| 决策 | 谁定 |
|---|---|
| 页面结构、交互细节、测试写法 | A |
| 准入是否通过、豁免是否批准、何时合并、何时打标签 | B |
| 新增执行器 / 更换调度模型 / 改数据库既有迁移 | 用户（A/B 均无权） |
| 解除"禁发远端"、跑真实 GitHub Actions | 用户 |
| 产品范围增删 | 用户 |

## 7. 当前看板（2026-12-01）

| 项 | 状态 |
|---|---|
| A worktree `G:\AW-GROUP` | 已建，基点 `d891e0e`，分支 `feature/group-collaboration` |
| A 当前包 | WB-A1（真实模型 ≥5 轮接力）进行中 |
| B 纪律修订 | 完成（AGENTS.md 第 0/1/2/3/4 节已按双线与 Flutter 现状改写） |
| B 准入脚本 | `scripts/check_admission.py`，`--fast` / `--full` 两级 |
| 主树 HEAD | `808a8da`（计划书）+ 本协议提交 |
| 门禁基线 | routes 156 / missing 0 / gaps 0 / exemptions 5，PASS |
| 回归基线 | pytest 443 passed / 1 skipped；flutter 84 passed；analyze 0 |
| 冻结标签 | `r1-freeze-20261201`、`r2-freeze-20261201`；`r3-freeze-*` 待 M3 后 |

## 8. 违反协议的处理

1. 写入别人的树：立即停止，B 用 `git status` 与备份确认影响面，损失由写入方 commit 说明中记录。
2. 扩白名单/加豁免绕过门禁：提交一律回退，B 在验收报告里写明。
3. 用 Mock 冒充端到端：该包不计入里程碑，重做。
4. 未经批准改架构级组件：回退并上报用户。
