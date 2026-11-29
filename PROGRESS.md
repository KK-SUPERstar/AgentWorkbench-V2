# PROGRESS — AgentWorkbench

> 单一事实来源：阶段门禁、真实证据、下一步。会话中断后从这里恢复。

## 当前状态

- 当前阶段：**P0 完成（API Agent 主链路）；P1/P2 基本完成；P3/P4 真实验收通过；可靠性 P0 与记忆基础完成；P5 待开始**
- 当前分支：`main`
- 最近更新：2026-11-30
- 架构：事件驱动多会话 Runtime + 统一 `AgentAdapter` + 有向通信拓扑 + 执行事件审计 + Task/Turn/Delivery 分离（见 `docs/ARCHITECTURE-V2.md`、`docs/RELIABILITY-P0.md`）
- 约束：V1.0 只验收 API Agent；Web Agent 仅完成机制 P0，不进入发布门禁；Supervisor 冻结

## 阶段门禁

| 阶段 | 内容 | 状态 | 证据 |
|---|---|---|---|
| P0 | SDK/真实模型流式与工具调用、版本锁定 | **通过（API）** | `docs/P0-VERIFICATION.md`、`artifacts/p0/` |
| P1 | 模型管理、持久化会话、聊天 UI | 基本完成，缺双窗口形态 | 真实 UI 流式冒烟通过 |
| P2 | 本地工具与权限、取消、日志 | 后端完成，UI 基本接入 | 真实工具链冒烟通过 |
| P3 | 双向接力/主动通信、消息持久化、拓扑 | **通过** | `docs/P3-P4-ACCEPTANCE.md`、`artifacts/acceptance/p3_*.json` |
| P4 | 断线恢复、预算、异常、后台执行、执行事件 | **通过（有边界）** | `docs/P3-P4-ACCEPTANCE.md`、`artifacts/acceptance/p4_*.json` |
| 可靠性 P0 | 强杀恢复、uncertain 人工处置、DNS/TLS/响应丢失、外部副作用审计 | **通过** | `docs/RELIABILITY-P0.md`、`artifacts/acceptance/p0_*.json` |
| Task/记忆 | Task/Turn/Delivery 分离、项目/共享任务记忆、跨模型上下文 | **基础完成** | `docs/RELIABILITY-P0.md`、`docs/MEMORY-AUDIT.md`、`artifacts/acceptance/p1_memory.json` |
| P5 | Windows 打包、A01–A10 验收 | 未开始 | — |

## P0 结论

- `pydantic-ai-slim==2.77.0` + `pydantic-ai-harness==0.77.0` 可共同运行。
- DeepSeek、火山 Ark 真实流式与工具调用通过。
- 官方 `FileSystem`、`WindowsWorkspace.run`、`SqliteConversationStore`、`Memory`、`TieredCompaction` 均真实跑通。
- 官方 `Coder` 不作为 V1.0 基座：捆绑 `delegate_task`，工具契约不符，Windows shell 不可控。
- OpenAI/Anthropic 原生只有适配器与构造测试，本机无 Key，真实成功调用未验证。
- Web Agent：Chromium + MutationObserver 机制通过；`WebPlaywrightAdapter` 五方法在本地 fixture 通过；未登录真实平台，不承诺兼容性。

## 已落地架构

- `adapters/base.py`：统一 `AgentAdapter` 五方法 + `AdapterEvent`。
- `adapters/pydantic_ai.py`：把 Pydantic AI 流式事件翻译为 `text_delta/tool_call/tool_result/completed/failed/cancelled`；`WebPlaywrightAdapter` 明确拒绝运行。
- `runtime/session_worker.py`：不再直接依赖 Pydantic AI；每会话串行队列，空闲等待 `asyncio.Queue`。
- `runtime/manager.py`：`on_turn_completed` 按 `collaboration_edges` 出边投递；支持 broadcast/顺序/循环；显式图无出边时不回投；预算与去重由 SQLite 保证；每 180 秒扫描 pending delivery 补偿丢失唤醒。
- `runtime/execution_recorder.py`：订阅 EventBus，持久化 turn/tool/command/file_change/test_result/model_output/usage 到 `execution_events`。
- `storage/migrations.py` 版本 4：`tasks`、`task_sessions`、`recovery_actions`、`external_effects`，以及 `turns/deliveries/tool_calls/collaborations.task_id`；旧协作回填 legacy Task。
- `runtime/memory.py`：项目记忆、共享任务记忆、会话记忆管理；`runtime/session_worker.py` 每轮注入并写交接摘要。
- `ui/`：主窗口、模型管理、会话创建、协作拓扑、流式聊天、工具表、托盘、任务管理、恢复核验、记忆管理。
- `app.py` / `__main__.py`：`python -m agent_workbench` 可启动。

## 真实证据（2026-11-29）

- 全量：`artifacts/p0/p0-verification.json`，`ok=true`。
- 单测：26 项通过（约 11s）。
- 单会话：DeepSeek 3 次请求/4 次工具调用，`out.txt=DONE-TOKEN-RUNTIME-55`，`run_command exit_code=0`。
- P3：20 次 relay（20 delivery/21 turn/275.61s）、active `send_message`、顺序/循环/广播拓扑全部通过。
- P4：断网恢复、两进程重启恢复、180s 空闲唤醒、重复投递防护、长命令取消、执行事件采集全部通过。
- 可靠性 P0：真实 `taskkill /F /T` 后 turn=interrupted、tool/effect=uncertain、running delivery=uncertain 不自动重放、queued delivery 保持；DNS `gaierror`、TLS `EndOfStream`、响应丢失 `RemoteProtocolError` 均真实触发并恢复。
- Task/记忆：同一 Task 关联 3 个会话、1 个真实 running turn、2 次 Delivery；Task/Turn/Delivery 使用独立 ID，暂停/恢复/取消生命周期通过；DeepSeek→Ark 跨模型返回项目记忆 `IRONWOOD` 与会话口令；共享任务记忆注入通过。
- 单测：29 项通过（约 12s）。
- UI：qasync 下真实 DeepSeek 流式，聊天区收到 `UI-STREAM-OK`。
- Web P0：本地模拟页完成检测 1,031ms，reload 重绑成功；`artifacts/p0/web_playwright_feasibility.json`。

## 未完成 / 风险

- P1 的“双窗口”未做：当前是单主窗口 + 多会话列表；是否拆独立聊天窗口待确认。
- P4 断网注入已完成 DNS/TLS/响应丢失与恢复；强杀验收见 `docs/RELIABILITY-P0.md`。
- P4 空闲唤醒为固定 180s 轮询，无 UI 指示；取消延迟实测 4.19s。
- Task 实体已建立，但多协作聚合、预算强制执行、任务级验收 UI 仍不完整。
- 外部副作用已有幂等键与执行记录，但尚未在工具执行前用缓存结果短路重复调用。
- 项目/共享任务记忆与记忆管理 UI 已完成基础版；手动压缩、压缩可观测性、记忆 ACL/TTL 未实现，详见 `docs/MEMORY-AUDIT.md`。
- Supervisor Agent 仅完成产品文档设计，按用户要求冻结，未实现。
- P5 未做：PyInstaller spec、Inno Setup、干净 Win11 安装、A01–A10 报告。
- Web Agent 未验证真实 ChatGPT/Claude DOM、账号资格、服务条款、验证码/风控。
- 独立后台 Runtime 进程未做；V1.0 采用单进程 + Runtime 无 Qt 依赖，关闭窗口由托盘保活。
- `SummarizingCompaction` 可能有损；原始审计仍在 DB，但 UI 尚未标注“已压缩”。

## 下一步

1. 完成外部副作用的“执行前查询 + 结果复用”，把当前审计幂等升级为真正阻止重复副作用。
2. 补齐 Task 多协作聚合、预算强制执行、任务级验收 UI 与重启后 Task 恢复提示。
3. 完成手动压缩/重置、压缩事件留档、记忆 TTL/来源/冲突提示与项目实体表。
4. 决定 P1 双窗口形态：独立 `ChatWindow` 还是当前主窗口多标签。
5. 做 P5 打包与 A01–A10 验收。
6. Web Agent 另立 V1.1 P0：逐平台登录、DOM 选择器、完成信号、服务条款评估。
7. Supervisor Agent 等可靠性/记忆稳定后再启动，当前不开发。
