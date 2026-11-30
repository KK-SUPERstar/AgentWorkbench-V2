# R0 基线冻结与范围确认

- 时间：2026-11-30（UTC+8）
- 仓库：`G:\AgentWorkbench`，分支 `main`
- 最后提交：`625c91e test(p5): record repeat-command and supervisor desktop evidence`
- 未提交变更：130 个条目（`git status --porcelain`），不得丢失
- 真实库：`%LOCALAPPDATA%\AgentWorkbench\data\workbench.db`
- Schema 版本：8（Migration 8 已应用）
- 真实库计数：sessions=6，agents=6，collaborations=1，turns=8，session_events=0，session_subscriptions=0
- 全量测试：`98 passed in 35.21s`
- 编译检查：`python -m compileall -q src` 通过
- UI 冒烟：主窗口、配置库、新建会话、订阅面板、协作图、人工核验对话框均可 offscreen 构造
- 迁移回滚：`docs/migrations/down_8.sql` 曾在真实库副本验证 down→v7、apply→v8

## 范围

只做 Session-Centric 增量：Session 是运行、上下文、任务、监听与协作主体；AgentProfile 是可复用配置资源。
不重写 Session Runtime、SessionWorker、EventBus、Delivery 和现有会话通信表，不恢复单协作硬限制。

## 批次

- R0 基线冻结（本文件）
- R1 监督残留清理
- R2 订阅可靠性补全
- R3 多协作语义收口
- R4 UI 与人工恢复收口
- R5 真实桌面端到端验收
- R6 回归、文档与提交

## 尚未完成

真实桌面端到端验收、真实模型成功回合、外部 Adapter 连接状态、每协作独立拓扑图层、wake ledger 清理与唤醒限流持久化、Git 提交。
