# Web 迁移阶段记录

> 每个阶段完成即更新；提交信息见 git log。证据目录：`artifacts/web/`。

## S0 — 分支与审计（2026-12-02）

- 分支：`feature/web-frontend`（自 `main@5cbcc4d`）。
- 审计范围：Flutter `frontend/lib`（53 文件 / 20,836 行）、后端 `api/`（3,368 行含 server/state/events）、`docs/messaging/*` 契约、`docs/design/ui-v3` 令牌。
- 产出：`00-PLAN.md`、`01-FEATURE-PARITY.md`、`02-API-CONTRACT.md`、本文件。
- 结论：REST/WS 足以支撑全部 Flutter 功能；需新增 4 项传输层能力：静态 SPA 托管、bootstrap token 注入、只读目录浏览、一键启动器。
- 已知边界：托盘 N/A；独立窗口以浏览器多窗口路由替代；附件仍为前端引用（后端无上传 API）。

## S1 — 工程脚手架（2026-12-02）

- 分支：`feature/web-frontend`，S0 提交已 rebase 到 `main@c24410d`（保留 S0 文档提交，不含 Flutter 改动）。
- 工程：`web/`（React 19 + TypeScript 6 + Vite 8 + Tailwind v4 + Zustand 5 + TanStack Query/Virtual + React Router 7 + Radix 原语 + Playwright/Vitest）。
- 已落地：API Client/端点清单/类型、WS 客户端（退避重连、ping/pong、event_id 去重、seq 回退检测、重连补拉）、事件分发器、Zustand 状态、i18n/主题/拖拽调宽、UI 原语、应用外壳（会话侧栏、标签、TopBar、状态栏、命令面板、新建/工作区/重命名/删除/归档）、临时工作台（真实事件与流式 turn、发送与停止）、阶段占位页。
- 门禁（本地实测）：
  - `npm run typecheck` 通过。
  - `npm run lint` 0 error / 0 warning。
  - `npm run test` 3 个测试文件 / 16 个用例通过（工具函数、i18n、事件分发）。
  - `npm run build` 通过：2,372 模块，JS 563.83 kB（gzip 177.22 kB），CSS 45.97 kB（gzip 11.84 kB）。
- 已知边界 / 风险：
  - 本阶段未启动真实浏览器，外壳与业务交互的真机验收在 S2/S3 及后续阶段补齐。
  - 后端静态托管、bootstrap token 注入、Host/Origin 校验尚未实现；开发态暂用 `VITE_AW_TOKEN` 回退，生产不可用。
  - 单包 564 kB，暂未做路由级拆包；S4 引入 Markdown/React Flow 后需按需加载。
  - `web/node_modules` 等构建产物通过 `web/.gitignore` 排除，未入库。
  - Playwright 配置已就位，尚无真实业务用例（S9 交付）。

## S2 — 静态托管与一键启动

（待填）

## S3 — 核心基础设施与外壳

（待填）

## S4 — 工作台

（待填）

## S5 — 群组

（待填）

## S6 — 拓扑

（待填）

## S7 — 任务/恢复/核验

（待填）

## S8 — 监督/记忆/设置/模型/账号/Agent

（待填）

## S9 — 自动化验收

（待填）
