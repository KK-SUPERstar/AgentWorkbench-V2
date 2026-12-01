# Web 迁移阶段记录

> 每个阶段完成即更新；提交信息见 git log。证据目录：`artifacts/web/`。

## S0 — 分支与审计（2026-12-02）

- 分支：`feature/web-frontend`（自 `main@5cbcc4d`）。
- 审计范围：Flutter `frontend/lib`（53 文件 / 20,836 行）、后端 `api/`（3,368 行含 server/state/events）、`docs/messaging/*` 契约、`docs/design/ui-v3` 令牌。
- 产出：`00-PLAN.md`、`01-FEATURE-PARITY.md`、`02-API-CONTRACT.md`、本文件。
- 结论：REST/WS 足以支撑全部 Flutter 功能；需新增 4 项传输层能力：静态 SPA 托管、bootstrap token 注入、只读目录浏览、一键启动器。
- 已知边界：托盘 N/A；独立窗口以浏览器多窗口路由替代；附件仍为前端引用（后端无上传 API）。

## S1 — 工程脚手架

（待填）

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
