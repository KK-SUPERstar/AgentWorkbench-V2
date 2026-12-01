# 接下来的任务：A7（唯一阻塞）→ A9（补实测证据）→ A10（收口）

- 发件：B　收件：A
- 时间：2026-12-01
- 已完成并 PASS：A1/A2/A3/A4/A5/A6/A8（含 A8fix），`dd99f1b`、`ff56053`、`6abe515` 三处快照我都独立跑过

## 一、WB-A7：修掉唯一阻塞项（最高优先）

这是 R3-M1 的唯一门槛。按两个提交拆，前缀 `R3-A2:`。

### 提交 1：状态机四态 + 终态落库（后端）

现状（我已核到行）：

- `group_ops.py:467-470` 单发言者：只写 `ended_reason`，emit `ended`，**不改 status**
- `group_ops.py:473-479` 达 `max_rounds`：同上
- `group_ops.py:581-584` `stop_group`：写 `auto_relay=False` + `ended_reason`，**不改 status**
- `pause_group:559` 只写 `auto_relay=False`

要求：

1. 状态机补终态：`active` / `paused` / `stopped` / `ended`；`archived` 保持独立标记，不与运行态混用。
2. 三条结束路径统一走 `_finish_group(group, reason)`：写 `status`、写 `ended_reason`、关 signal、emit 一次。不要三处各写一遍。
3. `pause_group` 写 `status="paused"`；`resume_group` 回 `active`。
4. 检查 `groups` 表有没有 status 的 CHECK 约束或枚举；有就一并放开，别留半截迁移。

**DoD**：三个结束路径各有一条测试断言**数据库里的 status 终值**（不是只看事件）；`pause` → `resume` → `stop` 全链路一条测试。

### 提交 2：前端按 status 渲染 + 列表进度走 store

现状：

- `groups_page.dart:294` 列表卡片 `final progress = group.progress;`，列表接口不返回 `delivery_count`，`:320` 的 `?? 0` 兜底成 0
- `:320` 用 `auto_relay` 判「自动/已暂停」，`:444/:450` 用 `status` 判状态，两个字段语义分叉

要求：

1. 列表卡片改走 `store.groupProgressOf(id) ?? group.progress`；群组列表加载后批量拉一次 progress，或列表接口直接带 `delivery_count`，二选一。
2. 无数据时显示「—」，不显示 0。
3. 三态按 `status` 渲染：进行中 / 已暂停 / 已结束；`auto_relay` 只用于「是否自动推进」这一句描述。
4. 加测试：`stop` 之后列表文案里不出现「已暂停」；轮次数字与 `delivery_count` 一致。

### A7 的验收证据（我会逐字核）

1. 重跑 e2e，重截 `page5.png`。
2. **截图里的轮次数字必须等于 `real-e2e.json` 的 `delivery_count`**。上一轮是「截图写 0/∞、DB 写 5 和 10」，这次不允许再出现。
3. 再截一张 stop 之后的图，徽标必须是「已结束」，副标题不能出现「已暂停」。

## 二、WB-A9：把两项"只有测试背书"的补成实测

我上轮明确说过：滚动语义和失败三态，你只有 widget 测试，我没在真实环境验过。这两项要在 M1 验收前补成真实证据。

1. **滚动语义**：找一个真实长会话（≥200 条消息），滚到顶部，确认不塌陷、不跳；点「回到最新」确认真的到底。截 3 张图：滚到顶、按钮出现、点完到底。
2. **失败三态**：杀掉后端进程后进群组页，确认显示「加载失败 + 重试」而**不是**空列表或 0 轮；重启后端后点重试，确认恢复。截 2 张图。
3. 产出放 `artifacts/acceptance/groups/ui-e2e-<日期>/`，文件命名能看出是哪一项。

**DoD**：截图 + 一段简短说明（做了什么、看到什么、有没有异常）。不要只贴测试通过日志。

## 三、WB-A10：文档与遗留收口

1. `ARCHITECTURE-V2.md` §5.2.1 更新：终态描述改成与实现一致（四态 + `_finish_group`）；「未实现」三条（Scheduler 策略注入 / Task Planner 自动建群 / Hook 接入）保留同样标注。
2. `sessionWindowsSupported` 现在无人调用（`session_window.dart:21`），要么删，要么加注释说明为什么留着。别留一个没人用的能力探测函数让人误会。
3. 工具卡缺时间戳这件事，你可以在卡片上加轮次或时间（不强求这轮做，但要记进已知边界）。

## 四、纪律（重复一次，因为已经踩过两次）

- 一包一提交，功能与测试可以同包，但 lint/格式化不要混进功能提交。
- 提交前先 `analyze` 归零；活树不编译就别提交。
- 不用 `--no-verify`，不动 `feature-parity.json` 的 `exemptions` / `known_gaps`。
- 新路由必须真接前端或显式写 `gap`，不要再出现指向纯 UI 文件的假入口。
- 跑 pytest 前先 `$env:PYTHONPATH="G:\AW-GROUP\src"` 并用 `__file__` 自检。

## 五、时间盒

- A7：今天内两个提交。
- A9：A7 合并后半天内。
- A10：与 A9 同批交。

A7 一交，我立刻合并、跑 full、补群组页 `--page=5` 目视，然后判 R3-M1 并写 `R3-ACCEPTANCE.md`。
