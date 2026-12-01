# R3-B4：Release 真实运行验收（`ff56053` / WB-A8）

- 验收人：B 线
- 时间：2026-12-01
- 方式：`git worktree add --detach G:\AW-R3A ff56053` → `flutter pub get --offline` → `flutter build windows --release` → 真实启动 `--page=0 --capture=artifacts\harness\r3`
- 结论：**构建与真实渲染通过**

## 1. 数字

| 项 | 值 |
|---|---|
| 构建 | 成功，75.1s，`agent_workbench_ui.exe` |
| 截图 | `artifacts/harness/r3/page0.png`，**143,601 B**，1424×861 |
| 会话 | 21 个真实会话（`page0.json` 的 `sessions` 字段） |
| 连接 | 顶部「本地 · 已连接」「WS 已连接」 |

`page0.json`：`{"page":0,"bytes":143601,"width":1424,"height":861,"sessions":21}`

## 2. 看到的（与 WB-A8 声明逐条比对）

| 声明 | 实际 |
|---|---|
| ChatScaffold 一体化骨架 | ✅ 会话头部（标题 + 模型 + 归档/详情/折叠图标）、时间线、Composer 三段式，无双输入框 |
| 消息 + 执行事件合并成一条时间线 | ✅ 工具卡（`run_command` ×4、`read_file` ×2，带 `exit 0` 与 487ms/678ms/273ms 耗时）与 Agent 消息、system、用户消息在同一滚动流里 |
| 结构化卡片来自真实 execution_events | ✅ 卡片显示真实命令名、退出码、毫秒耗时，不是占位 |
| 错误条 + 重试 | ✅ 顶部红色「执行失败」带「重试本回合」「继续」 |
| Composer 统一 | ✅ 权限芯片（完全权限）、模型选择（Doubao-Seed-Evolving）、圆形发送按钮，占位提示「Enter 发送 · Shift+Enter 换行」 |
| 群组页 ChatScaffold 化 | 本轮只截 `--page=0`；群组页由 widget 测试 6 例覆盖，未做 Release 目视 |

## 3. 两个观察（不阻断，但记下来）

1. **工具卡没有时间戳**：6 张卡只有命令名与耗时，无法从界面判断它们属于哪一轮、与相邻消息的先后。时间线合并的可信度因此依赖排序逻辑而非可见证据。建议至少加轮次标记或时间（同消息一样右对齐小字）。
2. **错误条固定置顶、独立于时间线**：如果它是「当前轮次状态」可以接受；如果是历史错误的堆积，用户会误以为最新一轮失败。建议在卡片上标所属轮次或时间戳。

## 4. 清理

- `G:\AW-R3A` 临时工作树验收后已移除（`git worktree list` 只留两条常驻树）。
- 截图留 `artifacts/harness/r3/`（未跟踪，不入库）。

## 5. 与 M1 的关系

本次只证明「布局与真实渲染成立」，**不改变 R3-M1 判定**：`812d6dd` 的 D1/D2 两个假指标（列表轮次恒 `0/∞`、stop 显示「已暂停」）仍未修，等 WB-A7。
