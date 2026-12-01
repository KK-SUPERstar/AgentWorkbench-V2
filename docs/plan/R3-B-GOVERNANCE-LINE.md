# 计划书 B：工程治理与集成验收线（我执行）

- 归属：Agent B（治理线，即本会话）
- 工作目录：`G:\AgentWorkbench`（主树，只做验收与治理）
- 分支：`feature/flutter-migration`（现状），是否改回 `main` 待用户拍板
- 对标：计划书 A（`docs/plan/R3-A-GROUP-PRODUCT-LINE.md`）
- 日期：2026-12-01

---

## 0. 我的位置

A 在 worktree 里写功能，我在主树做**准入与验收**：门禁、全量回归、Release 真实运行、文档与冻结标签。我不写 A 的功能代码，不进 A 的 worktree，不替 A 改冲突。

这样分工的理由是今天已经付过代价：R2.6 验收时主树被并发写入，同一个 commit 连跑三次得到 3 / 6 / 11 个不同失败，最后只能靠 `git archive` 导快照才验出真结论。**一个树只能有一个写入者**，其余人一律走验收通道。

## 1. 一期目标（4 个结果）

1. 并行开发可运转：A 在 `G:\AW-GROUP` 提交，我在主树验收，互不踩踏。
2. 准入有硬标准：每个 A 的提交要么通过 8 条准入，要么被明确退回，不靠"看起来没问题"。
3. 每次验收都留可追溯证据：数字 + 快照 + 截图，进 `docs/audit/`。
4. R3 收尾能打标签：`r3-freeze-<日期>`，且标签内容由快照验证背书。

## 2. 工作包

### WB-B1 并行基础设施与纪律修订（今天可完成）
- 建 worktree：`git worktree add G:\AW-GROUP -b feature/group-collaboration d891e0e`（基点为当前 HEAD，含已验证的群组提交；**不从 `r2-freeze-20261201` 切**，那会丢掉群组）。
- **修订 AGENTS.md**：现行第 1 节写「只在 `G:\AgentWorkbench`、`main` 分支开发；不创建额外 worktree」，与新的双线并行直接冲突。必须改成"主树只做验收，功能开发在 `G:\AW-GROUP` + 独立分支"，否则下一个接手的 Agent 会照着旧条款继续写主树。
- 产出：一份《并行开发协议》并入 AGENTS.md（谁写哪棵树、谁 rebase、谁合并、每日同步点）。
- DoD：`git worktree list` 能看到两棵树；AGENTS.md 里旧条款已被明确覆盖并注明原因与日期。

### WB-B2 每轮验收流水线（核心）
A 每交一批提交，我按固定顺序跑，一步不过就停：

1. 把 A 的提交合到主树的临时验证分支（或直接 `git archive` 该提交导快照，**不污染主树**）。
2. `check_boundaries.py --strict-size`（规模 + 能力对齐 + 豁免）。
3. `pytest -q`（独立 `AGENT_WORKBENCH_DATA_DIR`）。
4. `flutter analyze` + `flutter test`。
5. `flutter build windows --release` + 真实启动（客户端拉起后端、WS 连接）。
6. 关键页面截图 + `pageN.json`。
- 产出：`docs/audit/R3-ACCEPT-<日期>.md`，含每个数字、命令、失败原文。
- DoD：结论只有 PASS / FAIL 两种，禁止"基本可用"这类模糊表述。

### WB-B3 门禁维护与防绕过
- 保持"缺口身份指纹白名单"：新增缺口、等量替换、修好未清理，三种都 FAIL。
- 新增一条针对 A 线的检查：**A 新增的每一条 `/groups/*` 路由必须有 Flutter 侧真实入口**，否则必须显式登记 `gap` 并给出 `stage`。
- 负例测试（26 例 + 12 例独立进程）必须保持全绿；任何人修改门禁脚本都要先过负例。
- DoD：白名单仍为 `[]`；豁免仍为 5 条；任何豁免新增都有书面理由并进报告。

### WB-B4 Release 与真实运行验收
- 每次验收都跑真实 Windows Release：记录客户端 PID、后端 PID、端口、`ui_ready.json` 关键字段、截图像素尺寸。
- 已知坑：`ui_ready.json` 的 `tree_*` 字段在 Release 下必为空（`Element.toStringDeep()` 被裁剪），**不得据此判 UI 未渲染**；判定用 `render_size` + `pageN.json` 的 width/height/bytes + 截图。
- 页序变化要同步：加入群组后 `--page=5` 是群组、`--page=6` 是设置，旧脚本注释需更新，避免拿错页当证据。

### WB-B5 CI
- 现状：`.github/workflows/ci.yml` 从未在 GitHub Actions 真实跑过，AGENTS.md 又禁发远端。
- 我能做的：本地按 workflow 相同步骤与顺序复跑，结论写成"等价复跑通过，远端触发未验证"，不写"CI 已通过"。
- 需要用户拍板：是否解除"禁发远端"，让 CI 真跑。不解除就一直是这条口径。

### WB-B6 文档、标签与收口
- 每阶段结束写验收报告；`PROGRESS.md` 只记状态与下一步，不堆细节。
- 标签策略：`r3-freeze-YYYYMMDD` 打在"验收通过且快照验证过"的提交上；打标签前必须有一次干净快照的全量通过。
- DoD：`git tag -l` 里每个 freeze 标签都能对应到一份带数字的验收报告。

## 3. A 提交进入主树的 8 条准入

1. 提交信息带 `R3-A<n>` 前缀，一包一提交，功能与 lint 分开。
2. 新增/修改路由已在 `feature-parity.json` 登记，且 Flutter 侧有真实入口或 `gap` + `stage`。
3. `check_boundaries.py --strict-size` PASS（三个 size 目标不超 baseline）。
4. 后端全量 `pytest -q` 全绿，且通过数不低于基线 443。
5. `flutter analyze` 0 issues、`flutter test` 全绿。
6. `flutter build windows --release` 成功，真实启动后目标页可交互并有截图。
7. 无模拟数据、无假指标、无"方法存在即视为已接入"的测试。
8. 提交里不含 `artifacts/`、`.tmp-*`、密钥。

任一条不满足：退回 A，附失败原文，不代改。

## 4. 我的执行顺序

1. **今天**：WB-B1（建 worktree + 修 AGENTS.md），并把《并行开发协议》发出去。
2. **今天**：把本次已完成的群组复核结论整理成 A 的起始基线（已写 `docs/audit/R3-GROUP-FRONTEND-VERIFY.md`）。
3. **A 第一笔提交后**：跑 WB-B2 流水线，出第一份 `R3-ACCEPT`。
4. **A 一期完成后**：WB-B4 全量 + `r3-freeze-<日期>`。
5. 期间维持 WB-B3 的门禁与负例。

## 5. 风险与红线

| 风险 | 我的处置 |
|---|---|
| 两边同时写主树（已发生过） | 主树只读约束写进 AGENTS.md；验收一律用快照，不在主树 `checkout`/`stash` |
| A 为了过门禁而扩白名单 | 白名单保持空；新增豁免必须书面申请，我写进报告 |
| 用"能编译"冒充"已验收" | 准入第 6 条强制真实启动 + 截图 |
| 真实模型调用失败被当成功能问题 | 区分"环境/额度"与"代码缺陷"，前者记录不重试刷量 |
| Release 探针字段误读 | 按 §WB-B4 的证据三件套判定，不单看 `tree_*` |

## 6. 需要用户拍板的 4 件事

1. **A 的基点**：我建议 `d891e0e`（当前 HEAD，含群组已验证提交）。若坚持从 `r2-freeze-20261201` 切，群组提交会不在 A 的起点上，需要 A 自己 cherry-pick。
2. **主树分支**：现状 `feature/flutter-migration`，AGENTS.md 写的是 `main`。要不要合并回 `main` 再冻结 R3？
3. **禁发远端**：解除就真跑 GitHub Actions；不解除，CI 永远只能写"等价复跑"。
4. **谁做最终合并**：我建议 A 只提 PR 式交接单，合并由我在主树执行并留验收记录；若希望 A 直推主树，则需要放弃"单写入者"保护。
