# PROGRESS — AgentWorkbench

> 单一事实来源：阶段门禁、真实证据、下一步。会话中断后从这里恢复。

## 当前状态

- 当前阶段：**P0 完成（API Agent 主链路）；P1/P2 基本完成；P3/P4 真实验收通过；P5 待开始**
- 当前分支：`main`
- 最近更新：2026-11-29
- 架构：事件驱动多会话 Runtime + 统一 `AgentAdapter` + 有向通信拓扑 + 执行事件审计（见 `docs/ARCHITECTURE-V2.md`）
- 约束：V1.0 只验收 API Agent；Web Agent 仅完成机制 P0，不进入发布门禁

## 阶段门禁

| 阶段 | 内容 | 状态 | 证据 |
|---|---|---|---|
| P0 | SDK/真实模型流式与工具调用、版本锁定 | **通过（API）** | `docs/P0-VERIFICATION.md`、`artifacts/p0/` |
| P1 | 模型管理、持久化会话、聊天 UI | 基本完成，缺双窗口形态 | 真实 UI 流式冒烟通过 |
| P2 | 本地工具与权限、取消、日志 | 后端完成，UI 基本接入 | 真实工具链冒烟通过 |
| P3 | 双向接力/主动通信、消息持久化、拓扑 | **通过** | `docs/P3-P4-ACCEPTANCE.md`、`artifacts/acceptance/p3_*.json` |
| P4 | 断线恢复、预算、异常、后台执行、执行事件 | **通过（有边界）** | `docs/P3-P4-ACCEPTANCE.md`、`artifacts/acceptance/p4_*.json` |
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
- `storage/migrations.py` 版本 3：`sessions.adapter_type`、`collaboration_members`、`collaboration_edges`、`execution_events`。
- `ui/`：主窗口、模型管理、会话创建、协作拓扑、流式聊天、工具表、托盘。
- `app.py` / `__main__.py`：`python -m agent_workbench` 可启动。

## 真实证据（2026-11-29）

- 全量：`artifacts/p0/p0-verification.json`，`ok=true`。
- 单测：26 项通过（约 11s）。
- 单会话：DeepSeek 3 次请求/4 次工具调用，`out.txt=DONE-TOKEN-RUNTIME-55`，`run_command exit_code=0`。
- P3：20 次 relay（20 delivery/21 turn/275.61s）、active `send_message`、顺序/循环/广播拓扑全部通过。
- P4：断网恢复、两进程重启恢复、180s 空闲唤醒、重复投递防护、长命令取消、执行事件采集全部通过。
- UI：qasync 下真实 DeepSeek 流式，聊天区收到 `UI-STREAM-OK`。
- Web P0：本地模拟页完成检测 1,031ms，reload 重绑成功；`artifacts/p0/web_playwright_feasibility.json`。

## 未完成 / 风险

- P1 的“双窗口”未做：当前是单主窗口 + 多会话列表；是否拆独立聊天窗口待确认。
- P4 断网注入使用关闭本地端口，不是运营商级断网；重启验收是正常退出后重启，未做强杀在途轮次。
- P4 空闲唤醒为固定 180s 轮询，无 UI 指示；取消延迟实测 4.19s。
- 执行事件没有独立 Task 实体，`task_id` 取 turn_id 或 collaboration_id；未保留逐 token 流。
- 项目记忆、共享记忆、跨模型迁移、记忆管理 UI 未实现，详见 `docs/MEMORY-AUDIT.md`。
- Supervisor Agent 仅完成产品文档设计，未实现。
- P5 未做：PyInstaller spec、Inno Setup、干净 Win11 安装、A01–A10 报告。
- Web Agent 未验证真实 ChatGPT/Claude DOM、账号资格、服务条款、验证码/风控。
- 独立后台 Runtime 进程未做；V1.0 采用单进程 + Runtime 无 Qt 依赖，关闭窗口由托盘保活。
- `SummarizingCompaction` 可能有损；原始审计仍在 DB，但 UI 尚未标注“已压缩”。

## 下一步

1. 进入 Supervisor Agent 正式开发：先做事件游标与本地规则引擎，再接入监督会话和只读工具。
2. 按 `docs/MEMORY-AUDIT.md` 的缺失项排期，优先记忆管理 UI 与压缩可观测性。
3. 决定 P1 双窗口形态：独立 `ChatWindow` 还是当前主窗口多标签。
4. 做 P5 打包与 A01–A10 验收。
5. Web Agent 另立 V1.1 P0：逐平台登录、DOM 选择器、完成信号、服务条款评估。
