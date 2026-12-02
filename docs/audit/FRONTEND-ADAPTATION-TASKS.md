# 前端适配任务清单（Frontend Adaptation Tasks）

> 产出方：后端（`task/backend-completion-20261202-HHMMSS`）。
> 实施方：前端开发 Agent。范围：Web（`web/`）+ Flutter（`frontend/`）。
> 契约基准：`docs/contract/`（README / ws-events / rest-api / state-machines / changelog）。
> 原则：本批后端变更**无破坏性字段变更**（changelog.md 汇总），清单分
> 「必做（修 bug/补缺口）」「可选（增强）」「Flutter 遗留」三档。

## A. 必做（修复既有缺口）

### A1. Flutter：`MessageStatus` 补 `failed` 映射
- 位置：`frontend/lib/core/unified_message.dart:24-37`（已核对缺失）。
- 现象：后端发 `failed` 消息状态，Flutter 落 `unknown`，失败消息无徽标。
- 改动：映射表补 `'failed' => MessageStatus.failed`（与 completed/cancelled 并列）。
- 验收：`flutter test` 补一条映射单测；真机发一条失败消息显示红色失败徽标。

### A2. Web：消息时间线接入 `output_message_id`（消除输出轮询）
- 现状：后端 `message.completed` 已带 `output_message_id`（提交 1b65281），
  Web `MessageTimeline` 未使用；完成事件后靠 WS 增量拼输出，长会话可能截断。
- 改动：`stores/events.ts` 捕获该字段；`MessageTimeline` 收到 completed 且
  `output_message_id` 非空时调 `GET /api/messages/{id}` 拉完整输出替换拼接文本。
- 验收：`web/e2e` 一条多段回复用例，completed 后输出与服务器落库一致。

### A3. Flutter：Release 产物重构建（OPEN-TASKS #9）
- 现状：Release 落后多个提交（新建会话按钮修复、A 线前端、事件闭环）。
- 改动：`flutter build windows --release` 后按 `--page=0..6` 探针真实启动验收。
- 验收：七页全过 + 工作台长会话 60s 无闪退（顺带观察 OPEN-TASKS #1 闪退）。

## B. 可选（增强，非上线阻塞）

### B1. Web：订阅 kinds 过滤（减少无效事件）
- 契约：`/events?kinds=a,b`（ws-events.md）。注册表：`EVENT_KINDS`（Python
  侧 `events/catalog.py`；前端可复制 `docs/contract/ws-events.md` 清单）。
- 改动：`WsClient.connect(sessionId, kinds?)` 加可选参数；工作台页订阅
  turn/tool/message 类；拓扑页只订 collaboration/group。
- 注意：未知 kind 会 4404 断开——用注册表常量，勿手写。
- 验收：单页连接后 `backend_pid` hello 帧正常；事件量下降（perf 日志）。

### B2. 双端：`error` 事件告警通道
- 契约：NOTE 写入失败 / shutdown 失败现在发 `error` 事件（脱敏 message）。
- 改动：事件 store 增加 `error` 分支 → toast「系统消息写入失败」级别提示，
  不打断用户流。
- 验收：人为让系统消息写入失败（测试钩子），UI 出现告警且 message 无密钥。

### B3. Web：`memory/search` 超长提示
- 契约：`q` >200 → 422（rest-api.md）。
- 改动：搜索框截断 200 或 422 时提示「查询词过长」。
- 验收：201 字符输入不再裸 422。

## C. 验收协议（前端 Agent 交付前）

1. `flutter analyze` / `flutter test`（Flutter 项）；`npm run test` +
   `npm run build`（Web 项）全绿。
2. 真实启动验收（agents.md 红线：禁止 Mock 冒充端到端）。
3. 每项改动独立提交；功能与 lint 修复不混提交。
4. 完成后回写本文件状态列（[ ] → [x] + 证据链接）。

## D. 生命周期适配（后端已解耦，前端需跟进）

### L1. Flutter：spawn 时传 `--owner desktop`【适配】
- 后端新增 `--owner` 参数（desktop/web/manual）；桌面端不改则 owner=manual，功能不受影响。
- 改动：`backend_supervisor.dart` spawn argv 增 `"--owner", "desktop"`；附加窗口无需改。
- 验收：启动后 `/system/info` 的 `owner == "desktop"`。

### L2. Flutter：shutdown 宽限语义【适配】
- 后端 shutdown 改为 drain（在途轮次跑完才退，宽限 = shutdown_timeout - 5s）。
- 改动：`BackendSupervisor.shutdown` 的 12s grace 足够覆盖 drain；无需代码改动，
  但 UI 若有「停止中」状态文案，建议改为「等待任务完成后停止」。
- 验收：长任务运行中退出应用，任务完成日志出现后再进程退出。

### L3. 双端：shutdown 后 cancelled 语义【认知】
- `turn_finished(status=cancelled)` 现在只可能来自宽限耗尽的强杀；
  不再是「用户取消」。状态徽标文案按此口径校对。

## E. 明确不在前端范围

- 闪退根因（OPEN-TASKS #1）：等路线拍板（升级引擎 / 绕 UIA / 接受概率）。
- 首屏减量：Web S4 已做虚拟滚动；Flutter `workbench_page.dart:269` 仍
  `limit=500`，建议降到 ~120 + 游标翻页（低风险，可并入 A3 重构建批次）。
- 治理文件同步（OPEN-TASKS #11/12/13）：后端侧已处理 PROGRESS 口径，仓库
  噪声清理交维护者。
