# 00 · 迁移方案（PySide6 GUI → Flutter + Dart）

> 本文件是迁移的总纲。阶段进度见 `02-PROGRESS.md`，功能核对见 `01-FEATURE-INVENTORY.md`。

## 1. 目标与非目标

**目标**

1. 前端由 PySide6/Qt 全面替换为 Flutter（Windows 桌面，Dart），旧 GUI 在新版验收通过前保留、通过后移除。
2. Python 后端**全部业务功能保持不变**：runtime / adapters / providers / tools / storage / messaging / security / application 一行逻辑不重写，仅新增 `api/` 传输层。
3. 后端以 FastAPI 暴露 REST + WebSocket；前端通过 HTTP/WS 调用，不直接 import Python。
4. 前后端独立进程：后端崩溃前端仍可存活并提示/重启；前端崩溃后端可被检测并退出。
5. 生命周期统一：前端启动 → 拉起后端 → 健康检查通过 → 建 WS；前端退出 → 通知后端优雅关闭 → 关闭所有受管子进程（Codex app-server、Playwright 浏览器、终端子进程、线程池）→ 后端进程退出。
6. 七类日志 + 统一关联 ID（Trace/Session/Task/Turn）。

**非目标**

- 不改数据库 schema（除新增日志所需的独立文件日志外不写库结构）。
- 不改变 Agent 执行语义、幂等策略、预算规则、协作拓扑规则。
- 不引入 A2A 新能力，不做 Web 端（浏览器）版本。

## 2. 架构

```
┌────────────────────────── Flutter (Dart) ──────────────────────────┐
│ UI 层: 页面 / 对话框 / 组件(聊天流, 工具卡, 错误卡, 状态栏, 拓扑)   │
│ 状态层: ChangeNotifier/Riverpod 风格 store                          │
│ 传输层: ApiClient(REST, 带 Trace/请求ID) + EventSocket(WS, 重连)    │
│ 进程层: BackendSupervisor(启动/健康/退出/强杀/重启/子进程回收)       │
└───────────────┬───────────────────────────────┬───────────────────┘
                │ HTTP (127.0.0.1:port, token)  │ WS (同一端口)
┌───────────────▼───────────────────────────────▼───────────────────┐
│ FastAPI (agentserver) — 独立进程，由前端拉起                        │
│  routers: models / agents / sessions / chat / tasks / collab /     │
│           subscriptions / supervisors / memory / web-accounts /    │
│           codex / harness / settings / system / logs               │
│  EventHub: EventBus 订阅 → 广播到全部 WS 连接（按 session 过滤）    │
│  Lifecycle: /system/health, /system/shutdown, 进程守护与子进程登记  │
│  Logging: 七类结构化 JSONL + 关联 ID 上下文                         │
│  ↓ 直接调用                                                            │
│ AppService (既有 application/service.py, 不改语义)                  │
│ RuntimeManager / SessionWorker / Adapters / Storage / Security      │
└────────────────────────────────────────────────────────────────────┘
```

### 进程与端口

- 后端默认监听 `127.0.0.1`，端口 `0`（系统分配）或环境变量 `AW_BACKEND_PORT`；实际端口写入启动握手文件。
- 前端启动后端时传入：`--port`, `--token`, `--data-dir`, `--log-dir`, `--parent-pid`。
- 鉴权：前端生成 32 字节随机 token，经命令行注入后端，所有 HTTP 请求 `Authorization: Bearer`，WS 用 `?token=`；避免本机其他进程调用。
- 握手：后端启动后写 `runtime/backend.json`（pid, port, started_at, version），前端轮询 `/system/health` 直到 `ready`。
- 故障隔离：后端心跳 `/system/heartbeat`；前端 5s 一次；连续 3 次失败判定后端失联并展示恢复入口（重启后端）。前端退出/崩溃时，后端检测 `--parent-pid` 消失（并配合 `/system/shutdown`）后自行退出。

### 生命周期时序（退出）

1. 前端 `window close` → 停 WS 自动重连 → `POST /system/shutdown`。
2. 后端停止接收新请求 → `AppService.shutdown()`（关闭 RuntimeManager、各 SessionWorker、订阅、Codex app-server、Playwright、线程池）。
3. 后端等待在途 turn 结束（最长 `AW_SHUTDOWN_TIMEOUT`，默认 10s），超时标记 `interrupted` 并落审计。
4. 后端退出，前端等待进程退出（超时则 kill tree），随后自身退出。

## 3. 阶段划分（每阶段独立提交）

| 阶段 | 内容 | 退出条件 |
|---|---|---|
| S0 | 分支、备份、文档、工具链、依赖 | 备份可还原；docs/migration 九件套就位；flutter doctor 通过 |
| S1 | FastAPI REST + WS + 生命周期 + 日志 | 真实 HTTP/WS 冒烟；pytest 全绿 |
| S2 | Flutter 外壳 + 进程管理 + 主题 + 导航 | 启动即拉起后端；退出后后端消失 |
| S3 | 工作台（侧栏/聊天/工具卡/错误卡/状态栏/Composer） | 真实流式对话与停止 |
| S4 | 拓扑/任务/监督/记忆/设置 | 各页真实数据读写 |
| S5 | 全部对话框 + 独立会话窗口 | 每类弹窗可读可写 |
| S6 | 七类日志 + 崩溃报告 | 同一 Trace ID 串联前后端 |
| S7 | 测试验收 + 移除旧 GUI | 功能清单 100% 核对；验收证据齐全 |

## 4. 风险与对策

| 风险 | 影响 | 对策 |
|---|---|---|
| 13k 行 Qt UI 细节（动画/自定义绘制）难以 1:1 | 观感差异 | 以功能等价优先；拓扑图用 CustomPainter 等价实现 |
| Flutter Windows 构建依赖 VS C++ 工具链 | 无法运行 | 已验证 VS Community 2026 + C++ 可用；`flutter doctor` 通过 |
| WS 事件量大导致 UI 卡顿 | 体验 | 事件批量合并 + 每帧节流；仅订阅当前会话增量 |
| 后端暴露本机端口 | 安全 | 仅 127.0.0.1 + Bearer token + 随机端口 |
| 旧 GUI 与新版并存期数据竞争 | 一致性 | 单实例锁：同一 data-dir 只允许一个后端（`backend.lock`） |
| 迁移遗漏功能 | r5 违规 | 功能清单逐条打勾，S7 全量核对 |

## 5. 交付物

- `src/agent_workbench/api/`（新，FastAPI 层）
- `frontend/`（Flutter 工程）
- `scripts/run-backend.ps1|cmd`、`scripts/run-frontend.cmd`
- `docs/migration/*`（九件套）
- 测试：`tests/test_api_*.py`（契约）、`frontend/test/*`（widget）、`scripts/acceptance_*.py`（真实验收）

## 6. 验收口径

- 功能：`01-FEATURE-INVENTORY.md` 每项状态为 ✅（真实调用后端，非 mock）。
- 后端：`pytest` 全绿（原有测试不改语义仍通过）。
- 前端：`flutter analyze` 无 error；`flutter test` 通过；真实桌面启动截图 + 对话往返。
- 生命周期：启动自动拉起、退出后 `tasklist` 无残留后端进程、无残留子进程。
- 日志：七类文件均产出行，且同一 trace 在前端与后端都能查到。