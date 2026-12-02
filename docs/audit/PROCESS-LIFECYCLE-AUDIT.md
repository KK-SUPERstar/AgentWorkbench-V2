# 桌面-后端进程生命周期契约审计（2026-12-02）

> 审计对象：`frontend/lib/core/backend_supervisor.dart`（桌面端）、
> `src/agent_workbench/api/server.py`（后端入口）、`api/routers/system.py`、
> `runtime/manager.py` / `session_worker.py` / `turn_lifecycle.py`、
> `src/agent_workbench/web.py`（Web 启动器）。

## 一、现状契约

### 1. 父子进程绑定（桌面）
- Flutter 主窗口 `Process.start` 后端 argv 含 `--parent-pid <flutter-pid>`。
- 后端 `parent_loop` 每 2s `_pid_alive(parent)`；**父死 → `shutdown_event.set()` → 优雅停机 → 退出**。
- 附加窗口用 `AttachedBackendSupervisor`（不拥有后端，只复用 port/token）。

### 2. 启动握手
- 后端绑定端口后原子写握手文件（`runtime/backend.json`：
  `{pid, host, port, started_at, version}`）；桌面轮询文件拿 port，再经
  `/system/health`（Bearer token）确认 `status=ready`（90s 超时）。
- Web 启动器同口径（`web-backend.json`，token 走环境变量不进 argv）。

### 3. 心跳
- 桌面每 5s 探 `/system/health`；连续 3 次失败 → `degraded`（UI 提供显式重启，
  **不自动杀**）。后端自记 10s 心跳日志。Web 启动器前台模式 Ctrl+C →
  `request_shutdown` + 10s 超时强杀。

### 4. shutdown 接口
- `POST /system/shutdown` → `shutting_down=True` + `shutdown_event.set()`。
- 桌面 shutdown：POST 后等 12s 退出，超时 `taskkill /T /F` 杀整树。

### 5. 在途任务语义（**核心强耦合点**）
- `RuntimeManager.shutdown()` → `SessionWorker.shutdown()` →
  **`stop_current()` → `cancel_current()`：取消在途轮次**
  （adapter.cancel() + task.cancel()，终态 `cancelled`）。
- 因此：**桌面客户端退出（父进程死亡）或显式 shutdown，均会取消正在执行的
  Agent 任务**。这正是用户要求解除的强耦合。
- WS 断连：`EventHub.serve` finally 仅从 `_clients` 丢弃该连接，
  **不动 runtime/任务**（安全）✓。
- 刷新网页/关浏览器：仅 WS 重连（退避 + resync），任务不受影响 ✓。

### 6. 孤儿进程清理
- 后端退出 finally：Codex app-server POOL、Web Chromium POOL、file_index
  全关闭（本次会话已补日志）；握手文件 unlink。
- 崩溃（未走 finally）：Codex/Web 子进程可能残留 —— **无启动期孤儿清理**。
- Web 启动器 `--stop`：读握手 → probe 校验端口归属 → taskkill。

### 7. SessionWorker 生命周期
- 每会话一个 worker，`_queue` 串行执行；shutdown 立即取消在途 + 取消 loop
  任务。无「排空」模式。

## 二、结论（要改什么）

1. **shutdown 语义改为 graceful drain**：停接新任务 → 在途轮次跑完
   （有界宽限）→ 超时才强制取消。桌面退出/显式 shutdown 都不再杀在途任务。
2. **父进程死亡路径同 drain**（后端成为孤儿但把活干完再退）。
3. **服务所有权元数据**：握手文件 + `/system/info` 暴露 owner
   （desktop/web/manual）与 shutting_down 语义；关闭权限 = 显式 shutdown
   请求或父死，WS/浏览器事件无关闭权。
4. **启动期孤儿清理**：握手文件 pid 已死 → 清理；pid 活着但非本进程 →
   不动（他人服务）。
5. **异常恢复**：崩溃后重启，critical 事件 journal 回放，未终态轮次标
   `interrupted`（既有语义，契约文档化）。
6. 多客户端：hub `client_count` 已支持多连接；桌面附加窗口复用模式保留。
