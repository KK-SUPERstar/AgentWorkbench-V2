# AgentWorkbench Web 前端迁移 — 总纲

> 分支：`feature/web-frontend`（S0 时自 `main@5cbcc4d` 创建；S1 起已 rebase 到 `main@c24410d`）。Flutter 前端（`frontend/`）在本轮完整保留，验收通过前不删除、不修改。
> 本文件是迁移总纲；功能核对见 `01-FEATURE-PARITY.md`，API/WS 契约见 `02-API-CONTRACT.md`，阶段记录见 `03-PROGRESS.md`。

## 1. 目标

1. 将 Flutter Windows 桌面前端迁移为 **本地 B/S 工作台**：React + TypeScript + Vite，浏览器访问。
2. 后端（Python / FastAPI / SQLite / asyncio / RuntimeManager / SessionWorker / Harness / 消息总线 / 事件系统）**一行业务逻辑不改**，只新增传输层能力（静态托管、bootstrap、目录浏览、一键启动）。
3. 前端只负责交互、状态展示、指令提交；Agent 执行、调度、持久化、权限判定全部留在后端。
4. 功能对等：单 Agent 会话、多 Agent 群组、循环编排、Agent/模型/账号管理、工作目录、技能与插件（Harness 工具与守卫）、MCP 状态、记忆、拓扑、任务、监督、权限、设置全部覆盖。
5. 浏览器刷新 / 关闭 / 切标签 / 断网 **不得** 停止运行中的 Agent、群组接力、循环编排或后台任务（执行状态与前端生命周期解耦）。
6. 生产构建产物由 FastAPI 直接托管；一键启动、健康检查、端口冲突检测、自动打开浏览器、可后台运行。
7. 从第一阶段引入 Vitest、Playwright、`tsc` 类型检查、ESLint；真实浏览器验收，不用 Mock 代替真实业务闭环。

## 2. 非目标

- 不引入 Next.js / SSR / Electron / Tauri / 微服务 / 生产 Node.js 服务。
- 不重写 Runtime、Adapter、调度、预算、幂等、协作拓扑规则。
- 不修改数据库 schema（目录浏览、静态托管均为无状态传输层）。
- 不删除 Flutter 前端与既有测试；Flutter 代码保持可构建基线。

## 3. 架构

```
浏览器（React SPA, web/）
  ├─ TanStack Query   —— REST 数据缓存与失效
  ├─ Zustand          —— 会话/群组选择、实时 turn、布局偏好、事件状态缓存
  ├─ EventDispatcher  —— WS 事件 → store/query 的唯一分发入口
  ├─ ApiClient        —— Bearer token、X-Trace-Id、统一错误 {error:{code,message,trace_id}}
  └─ WsClient         —— /events 重连(0.5→8s)、ping/pong、event_id 去重、seq 顺序、重连全量补拉
          │ HTTP / WS (127.0.0.1)
FastAPI（既有 api/server.py）
  ├─ 既有 REST routers + /events（EventHub → EventBus）
  ├─ WebHost: 托管 web/dist（SPA fallback，仅 GET/HEAD）
  ├─ Bootstrap: index.html 注入随机 token（仅 127.0.0.1 + Host/Origin 校验）
  ├─ FsBrowse: 只读目录浏览（工作目录选择器）
  └─ AppService / Runtime / SQLite（不变）
```

### 关键边界

- **执行解耦**：前端没有“执行状态机”。`turn_*`、`session_status`、`group.*`、`task` 事件只是通知；刷新/关闭页面后重连，通过 REST 全量对齐（`/sessions`、`/conversations/{id}/messages`、`/groups`）。
- **数据库是事实来源**：WS 事件不补发历史（除消息游标补偿外），重连必须重新拉取快照。
- **不暴露密钥**：模型 `api_key` 只在后端以 DPAPI 存储；REST 响应不包含密钥；浏览器只持有本次进程的随机访问 token。
- **本地身份**：默认仅监听 `127.0.0.1`；所有 REST 需 Bearer token；WS 需 `?token=`；Host 必须为 `127.0.0.1` / `localhost`；带 Origin 的请求必须同源。

## 4. 目录规划

```
web/                         # 新前端（唯一新增工程）
  src/
    api/        client.ts endpoints.ts types.ts queries.ts ws.ts
    stores/     app.ts events.ts
    events/     dispatcher.ts
    components/ ui/*（shadcn 风格原语）、markdown、tool-card、status-pill…
    features/   workbench/ groups/ topology/ tasks/ supervision/ memory/
                settings/ models/ agents/ accounts/ sessions/
    app/        App.tsx router.tsx providers.tsx shell/
    lib/        utils.ts format.ts i18n.ts
    styles/     tokens.css globals.css
  e2e/          Playwright 真实业务验收
src/agent_workbench/api/webboot.py   # 静态托管/bootstrap/Host-Origin/目录浏览
src/agent_workbench/web.py           # python -m agent_workbench.web 一键启动
docs/migration-web/                  # 本轮文档
```

## 5. 阶段与退出条件

| 阶段 | 内容 | 退出条件 | 提交 |
|---|---|---|---|
| S0 | 分支、审计、功能清单、契约、计划 | 本文档集就位；Flutter 基线可构建 | 独立 commit |
| S1 | Web 脚手架与门禁 | `tsc`、`eslint`、`vitest`、`build` 全绿 | 独立 commit |
| S2 | 后端静态托管 + 一键启动 + 安全 | 真实浏览器打开；token/Host/Origin/WS 鉴权用例通过；端口冲突/后台启动可用 | 独立 commit |
| S3 | 核心基础设施与外壳 | 三栏布局、可调面板、会话标签页、命令面板、WS 断线补拉 | 独立 commit |
| S4 | 工作台会话流 | 流式/Markdown/工具卡/错误卡/分页/粘底/Inspector 真实会话通过 | 独立 commit |
| S5 | 群组与接力 | 创建/发言/mention/插话/起停/轮次验收真实通过 | 独立 commit |
| S6 | 拓扑协作 | React Flow 节点/边/布局持久化/协作生命周期真实通过 | 独立 commit |
| S7 | 任务/恢复/核验 | 任务操作与 uncertain 处置真实通过 | 独立 commit |
| S8 | 监督/记忆/设置/模型/账号/Agent/诊断 | 各页真实读写 | 独立 commit |
| S9 | 自动化与端到端验收 | Playwright 真实模型闭环：流式、工具、群组接力、循环、插话、暂停恢复停止、刷新恢复、关浏览器后台继续、生产托管、一键启动 | 独立 commit |

## 6. 安全模型

| 面 | 措施 |
|---|---|
| 监听地址 | 固定 `127.0.0.1`；`--host` 非回环时拒绝启动（Web 模式） |
| REST 鉴权 | 每进程随机 32 字节 token；`Authorization: Bearer`；`hmac.compare_digest` |
| WS 鉴权 | `?token=` 或 Bearer；失败 4401 |
| Host 校验 | Web 模式仅接受 `127.0.0.1[:port]` / `localhost[:port]` / `[::1]` |
| Origin 校验 | 存在 Origin 时必须与 Host 同源；WS 握手同样校验 |
| Token 下发 | 仅由本机页面 `GET /` 注入 `window.__AW_BOOTSTRAP__`；API 响应不返回 token |
| 文件访问 | 工作目录选择器只读列目录（无文件内容）；会话文件工具仍由后端路径守卫与权限控制 |
| API Key | DPAPI 加密存储；列表/详情响应无密钥；前端输入后只提交一次，留空表示不修改 |
| 目录浏览 | 只接受绝对路径或 `~`；仅返回目录项；拒绝 UNC 与设备路径 |
| 生命周期 | 页面关闭不影响后端；`/system/shutdown` 需 token；后台启动写 handshake 与日志 |

## 7. 交互与视觉

- 方向：**Graphite Workbench**（延续 `docs/design/ui-v3` 的暗色石墨 + 单一 lime 信号色），但不逐像素照搬 Flutter。
- 字体：IBM Plex Sans（界面）+ JetBrains Mono（代码），本地打包（`@fontsource`），中文回退 `Microsoft YaHei UI / Noto Sans SC`。
- 布局：64px 图标 rail + 可调宽会话侧栏（240–420）+ 主区（含会话标签页）+ 可调宽 Inspector（280–520）。
- 聊天：虚拟滚动（TanStack Virtual）、粘底阈值 80px、向上翻阅不回弹、`回到最新` 浮钮、顶部游标分页、流式增量、Markdown + 代码高亮、工具调用内联折叠卡、轮次分隔、消息状态徽标。
- 状态：无伪造数字；不可用指标显示 `—`；错误显示 `code / message / trace_id`。

## 8. 风险与对策

| 风险 | 对策 |
|---|---|
| Flutter 原生能力（独立窗口/托盘/文件选择）无法 1:1 | 独立窗口 → 浏览器多窗口路由 `/s/:id`；托盘不迁移（浏览器无此能力，文档标注 N/A）；文件选择 → 只读目录浏览 + 浏览器文件引用 |
| WS 事件风暴导致渲染卡顿 | turn 增量节流（rAF 合帧）、时间线虚拟化、非选中会话只记账不渲染 |
| 断线丢事件 | 重连后 `sessions/groups/messages/context` 全量补拉；消息按 `sequence` 去重 |
| 真实模型验收成本 | 验收用最小轮次与真实工具调用各一次，证据落 `artifacts/web/` |
| 单树纪律 | 全部开发在本树 `feature/web-frontend` 分支；每阶段独立 commit |
