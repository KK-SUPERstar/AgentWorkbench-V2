# Web 前端进程生命周期适配说明

> 依据：`docs/audit/PROCESS-LIFECYCLE-AUDIT.md`、`docs/contract/lifecycle.md`
> （分支 `task/lifecycle-decouple-20261202`）。Web 前端定位为本地 Agent 服务的
> 管理客户端：后端独立运行，前端不承担启动、托管与退出职责。

## 一、架构边界（前端做什么 / 不做什么）

| 前端做 | 前端不做 |
|---|---|
| 探测 `/system/health`（Bearer token）并展示在线/启动中/离线 | 启动、托管、shutdown 后端进程（`POST /system/shutdown` 仅诊断页手工入口） |
| 单 WebSocket 连接 + 指数退避重连 + 事件去重 + 序号回退重拉快照 | 因刷新/关浏览器/WS 断开而调用任何任务终止接口 |
| 刷新/重开时从 REST 快照恢复会话列表、消息历史、运行状态 | 自行维护与服务端冲突的任务状态 |
| 展示 Agent 运行/暂停/完成/失败（由后端事件驱动） | 把 WS 断开当作 Agent 任务失败 |

## 二、BackendConnectionManager 实现（`web/src/app/connection.ts`）

`BackendHealthWatch`：

- 5s 轮询 `/system/health`；初始即探测一次。
- 状态机：`starting`（后端自报 starting）→ `online`（ready）→ `offline`（连续 3 次探测失败：网络丢失或服务真停）。
- 恢复：从 offline 回到非 offline 时触发一次 `onRecovered` → `App.tsx` 立即 `socket.connect()`，不必等满 WS 退避窗口。
- 卸载（组件销毁）只 `stop()` 轮询，不影响后端。
- `useBackendConnection` 钩子把状态写入 `stores/app.ts` 的 `backendStatus`，与既有 `backend`（延迟/版本）合并展示。

## 三、WebSocket 生命周期（`web/src/api/ws.ts`）

- 指数退避 0.5s→8s 封顶；watchdog 40s 无消息主动重连。
- `ConnectionState` 增加 `reconnecting`：首次失败后进入退避窗口时 UI 显示「正在重连…」而不是「已断开」。
- 事件 `event_id` 去重（上限 2000）；`seq` 回退触发一次全量快照重拉（`dispatcher.invalidateAll`）。
- 重连成功且曾连接过 → 自动重拉所有快照（事件不重放）。
- **断连语义**：`onclose` 只调度重连；执行在后端 runtime，与客户端连接无关。

## 四、页面刷新与恢复

- 重新打开页面：`useSessions` 等查询从 REST 重建会话列表；WS 重连后 `onResync` 失效全部缓存重拉快照。
- `beforeunload` 只关闭客户端 socket（`socket.close()`），**不调用 shutdown、不取消任务**。
- 群/任务进度、聊天历史均来自服务端快照与事件，前端无本地权威状态。

## 五、多客户端一致性

- 单文档单 socket（`ensureSocket` 模块级去重）；多标签页各自维护连接，互不取消。
- 所有写操作（暂停/恢复/终止）发往服务端，其他客户端经 `dispatcher` 事件同步。
- 服务端 `EventHub` 支持并发连接，断开只移除该客户端。

## 六、验收

`web/e2e/lifecycle.spec.ts`（真实后端 + 本地 fake 流式夹具）覆盖：启动连接、长任务运行中刷新/关浏览器/重开恢复、WS 硬断开不影响任务、网络恢复自动重连、双标签状态一致、一端关闭另一端正常、后端真停显示离线。证据含后端 PID、会话 ID、任务状态时间线。
