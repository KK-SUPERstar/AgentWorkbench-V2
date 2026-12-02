# 进程生命周期契约（Lifecycle）

> 服务所有权、关闭权限、多客户端、graceful drain、孤儿清理。
> 审计依据：`docs/audit/PROCESS-LIFECYCLE-AUDIT.md`。
> 生效版本：分支 `task/lifecycle-decouple-20261202`（基于 backend-completion）。

## 1. 服务所有权（owner）

后端进程以 `--owner` 启动，三值：`desktop`（Flutter 主窗口 spawn）、
`web`（`agent_workbench.web` 启动器）、`manual`（独立运行，默认）。

- 握手文件（`runtime/backend.json` / `web-backend.json`）与
  `GET /system/info` 均携带 `owner` 与 `parent_pid`。
- **关闭权限**：只有三类事件有权停止服务：
  1. 显式 `POST /system/shutdown`（Bearer token）；
  2. 父进程死亡（仅 `--parent-pid` 模式，2s 轮询检测）；
  3. 本进程信号（SIGINT/SIGTERM）。
- **无关闭权**：浏览器关闭、页面刷新、WebSocket 断开、桌面客户端窗口关闭
  （附加窗口）——这些只影响客户端连接，不影响服务。

## 2. 启动与握手（不变）

1. 后端绑定端口（`--port 0` 由 OS 分配）后原子写握手文件；
2. 客户端轮询握手文件拿 port + token，再经 `/system/health` 确认 `ready`；
3. WebSocket 连接：`ws://host/events?token=...`（4401 = token 无效）。

## 3. Graceful drain（本次变更）

`POST /system/shutdown` 与父进程死亡不再取消在途 Agent 轮次：

```
shutdown 请求 → 停止接收新任务（订阅/信号停）
              → 在途轮次 drain（每会话宽限 = shutdown_timeout - 5s）
              → 轮次跑完 → 终态 completed → 释放资源池 → 进程退出
              → 宽限耗尽才强制取消（终态 cancelled）
```

- `SessionWorker.shutdown(drain_timeout)` / `RuntimeManager.shutdown(drain_timeout)`
  / `AppService.shutdown(drain_timeout)` 三层透传；`<=0` 保留旧即取消语义。
- `TurnLifecycle.drain_current(timeout)` 实现 shield 等待，不杀任务。
- 前端语义：**shutdown 后的 `turn_finished(status=cancelled)` 只可能来自
  宽限耗尽的强杀**，不再是「用户取消」——状态机文档同步此口径。

## 4. 心跳与故障隔离（不变）

- 客户端探 `/system/health`（5s 间隔，连续 3 次失败 → `degraded`，
  **只提示不杀**）；后端自记心跳日志。
- 后端崩溃：critical 事件已 journal，重启后未终态轮次标 `interrupted`；
  启动期清理孤儿握手文件（pid 已死才删，活着的 pid 不动）。

## 5. 孤儿进程清理

- 退出路径：Codex app-server POOL / Web Chromium POOL / file_index /
  index_builder 全部关闭（失败留 ERROR 日志）。
- 启动路径：`_cleanup_stale_handshakes` 删除 pid 已死的握手文件。
- Web 启动器 `--stop`：读握手 → probe 校验端口归属 → 停止。

## 6. 多客户端

- `EventHub` 支持任意并发连接（`ws_clients` 计数）；事件按 session/kind
  过滤分发，断开只移除该客户端。
- 桌面附加窗口（`AttachedBackendSupervisor`）复用主窗口的后端，不拥有、
  不关闭。

## 7. 真实证据

`tests/integration/test_process_lifecycle_e2e.py`（进程级）：

| 用例 | 证明 |
|---|---|
| standalone 启动 + REST 往返 | 无 `--parent-pid` 独立可用；`owner=manual` 可见 |
| WS 硬关闭后轮次完成 | 关浏览器/刷新不杀任务 |
| shutdown drain | 在途 SLOW 轮次跑完（completed，非 cancelled） |
| 孤儿握手清理 | 死 pid 删除 / 活 pid 保留 |
