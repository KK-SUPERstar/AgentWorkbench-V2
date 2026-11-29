# PROGRESS — AgentWorkbench

> 单一事实来源：阶段门禁、真实证据、下一步。会话中断后从这里恢复。

## 当前状态

- 当前阶段：**P0–P4 通过；可靠性 P0/P1 完成（有边界）；产品化与 Supervisor 最小版本已交付；P5 安装包已生成，A01–A10 部分通过**
- 当前分支：`main`
- 最近更新：2026-11-30
- 最近提交：`1fceab7 feat(product): add agent windows, supervisor, and P5 installer`
- 架构：事件驱动多会话 Runtime + 统一 `AgentAdapter` + 有向通信拓扑 + 执行事件审计 + Task/Turn/Delivery 分离 + 外部副作用幂等边界 + 独立会话窗口 + Supervisor 规则引擎（见 `docs/ARCHITECTURE-V2.md`、`docs/RELIABILITY-P0.md`、`docs/RELIABILITY-P1.md`）
- 约束：V1.0 只验收 API Agent；Web Agent 仅完成机制 P0，不进入发布门禁；Supervisor 已解冻并以普通 Agent 能力配置实现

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
| 可靠性 P1 | 外部副作用幂等与缓存复用、Task 预算强制、多 Agent 聚合、Task UI | **通过（有明确边界）** | `docs/RELIABILITY-P1.md`、`artifacts/acceptance/p1_*.json` |
| 产品化 | 独立会话窗口、模型绑定、实时工具/事件、启停干预、记忆入口 | **通过（真实桌面）** | `artifacts/acceptance/p5_product_acceptance.json`、`p5_installed_app.png` |
| Supervisor | 普通 Agent 配置、本地事件记录、规则告警、按需模型分析、自动暂停 | **最小可用版本通过（真实桌面）** | `tests/test_supervisor.py`、`p5_product_acceptance.json` |
| P5 | Windows 打包、A01–A10 验收 | **安装包与安装/启动通过；A05/A06/A09 待补** | `dist/installer/AgentWorkbench-Setup-0.1.0.exe`、`p5_product_acceptance.json` |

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
- `storage/migrations.py` 版本 5：Task/Turn/Delivery 分离、恢复动作、外部副作用策略字段与 `budget_events`；旧协作回填 legacy Task。
- `runtime/side_effects.py`：稳定幂等键、`local_cache`/`server_idempotent`/`uncertain_only` 策略、执行前复用/阻塞、并行写等待与人工恢复。
- `runtime/budget.py`：Task Token/模型调用/工具调用/墙钟预算评估、暂停、预算事件和人工 override。
- `runtime/memory.py`：项目记忆、共享任务记忆、会话记忆管理；`runtime/session_worker.py` 每轮注入并写交接摘要。
- `ui/`：主窗口、模型管理、会话创建、协作拓扑、流式聊天、工具表、托盘、任务管理、恢复核验、记忆管理。
- `app.py` / `__main__.py`：`python -m agent_workbench` 可启动。

## 真实证据（2026-11-29）

- 全量：`artifacts/p0/p0-verification.json`，`ok=true`。
- 单测：**34 项通过**（约 13s）。
- 单会话：DeepSeek 3 次请求/4 次工具调用，`out.txt=DONE-TOKEN-RUNTIME-55`，`run_command exit_code=0`。
- P3：20 次 relay（20 delivery/21 turn/275.61s）、active `send_message`、顺序/循环/广播拓扑全部通过。
- P4：断网恢复、两进程重启恢复、180s 空闲唤醒、重复投递防护、长命令取消、执行事件采集全部通过。
- 可靠性 P0：真实 `taskkill /F /T` 后 turn=interrupted、tool/effect=uncertain、running delivery=uncertain 不自动重放、queued delivery 保持；DNS `gaierror`、TLS `EndOfStream`、响应丢失 `RemoteProtocolError` 均真实触发并恢复。
- 可靠性 P1：真实 `write_file` 同 Task 第二次调用 `reused=true`、只有 1 条 effect；非只读命令写入标记后强杀，effect=uncertain，重启后同键 `block`、工具调用数不变，人工 accept 后才允许复用；Task `max_model_calls=1` 暂停后非强制恢复失败、人工 override 后完成第二个 Agent；Token/工具/墙钟预算分别触发；Task UI 8 列关联验证通过。
- Task/记忆：同一 Task 关联 3 个会话、1 个真实 running turn、2 次 Delivery；Task/Turn/Delivery 使用独立 ID，暂停/恢复/取消生命周期通过；DeepSeek→Ark 跨模型返回项目记忆 `IRONWOOD` 与会话口令；共享任务记忆注入通过。
- UI：qasync 下真实 DeepSeek 流式，聊天区收到 `UI-STREAM-OK`。
- Web P0：本地模拟页完成检测 1,031ms，reload 重绑成功；`artifacts/p0/web_playwright_feasibility.json`。

## P5 产品验收记录（2026-11-30）

- 单测：**38 项通过**；新增 `test_parallel_same_command_waits_then_runs_again`、`test_supervisor.py`。
- 技术收尾：幂等 scope 改为 `delivery:<id>` / `turn:<id>`；成功命令不复用旧输出；并行同键命令等待首调结束后重新执行；`write_file`/`apply_patch` 复用前校验文件现状；Turn 内工具/模型边界检查预算；命令输出剥离 ANSI。
- 真实桌面：DeepSeek 模型、桌面 Agent A/B、独立 `SessionWindow`、实时工具表与事件日志均可见。
- 重复命令：Agent B 连续两次 `Get-Content repeat.txt` 均 `exit_code=0`，输出 `abc`，第二次未返回旧结果、未被误阻塞（`tc_9080becd84603838`、`tc_95944cfdea310b9a`）。
- Supervisor：真实创建 `Delivery Supervisor`（提醒模式，目标 Agent B）；Agent B 连续 3 次真实命令失败后生成 `repeated_failure` 告警；监督会话向真实模型提问可复述 Agent B 的 idle 状态与失败记录。
- 打包：PyInstaller 目录版 + Inno Setup 安装包；静默安装到 `%LOCALAPPDATA%\Programs\AgentWorkbench`，安装后启动成功；安装包 SHA256 见 `p5_product_acceptance.json`。

| 用例 | 场景 | 状态 |
|---|---|---|
| A01 | 配置模型并创建多个 Agent | 通过（真实桌面） |
| A02 | 打开多个独立对话窗口 | 通过（真实桌面） |
| A03 | 真实工具调用与文件变更 | 通过（write_file、run_command） |
| A04 | 重复命令与缓存一致性 | 通过（同命令两次真实执行） |
| A05 | 配置通信关系并执行真实协作任务 | 部分（沿用 P3 证据，本轮未重新桌面点击） |
| A06 | Task 启动/暂停/恢复/停止 | 部分（UI 已提供，本轮未完成长任务中途点击） |
| A07 | Supervisor 监督真实 Agent 并告警 | 通过（3 次真实失败触发告警） |
| A08 | 向 Supervisor 询问执行情况 | 通过（真实模型回答） |
| A09 | 本地记忆查看/编辑/删除 | 部分（UI 已有，本轮未真实桌面验证） |
| A10 | 安装、启动、卸载 | 安装/启动通过，卸载未执行 |

## 未完成 / 风险

- P1 的“双窗口”已完成：主窗口可打开多个独立 `SessionWindow`，共用一个 Runtime。
- P4 断网注入已完成 DNS/TLS/响应丢失与恢复；强杀验收见 `docs/RELIABILITY-P0.md`、`docs/RELIABILITY-P1.md`。
- 独立会话窗口已提供任务/USAGE、工具表、实时事件与停止/暂停/恢复/取消；本轮真实桌面尚未完成长任务中途点击验收。
- 外部副作用已实现执行前查询与缓存复用；`write_file`/`apply_patch` 复用前校验文件状态，成功命令一律重新执行。非只读命令与未知 API 写入仍是 `uncertain_only`，不能宣称绝对幂等。
- 当前没有 HTTP/API 请求工具，`server_idempotent` 只是预留分支；API 写入去重未实现真实验收。
- 项目/共享任务记忆与记忆管理 UI 已完成基础版；手动压缩、压缩可观测性、记忆 ACL/TTL 未实现，详见 `docs/MEMORY-AUDIT.md`。
- Supervisor 最小可用版本已交付：本地事件记录、重复失败/任务阻塞/无进展规则、提醒与可选自动暂停、按需模型分析；告警表跳转目标 Agent、删除配置归档监督会话仍待补。
- P5 安装包已生成并完成静默安装/启动；干净 Win11 机器、卸载、签名与升级尚未验收；A05/A06/A09 仍需真实桌面补测。
- Web Agent 未验证真实 ChatGPT/Claude DOM、账号资格、服务条款、验证码/风控。
- 独立后台 Runtime 进程未做；V1.0 采用单进程 + Runtime 无 Qt 依赖，关闭窗口由托盘保活。
- `SummarizingCompaction` 可能有损；原始审计仍在 DB，但 UI 尚未标注“已压缩”。
- 监督会话把本地记录摘要作为用户消息注入，内容正确但呈现方式可进一步收敛。

## 下一步

1. 真实桌面补测 A05/A06/A09：多 Agent 协作、长任务暂停/恢复/停止、记忆查看/编辑/删除。
2. 补监督告警双击跳转目标 Agent、删除配置时归档监督会话、摘要消息展示优化。
3. 在干净 Win11 机器验证安装/卸载/升级与 SmartScreen，补齐安装包签名。
4. 补真实 HTTP/API 工具时，先设计服务端幂等键透传和查询接口；没有这些能力时继续使用 `uncertain_only`。
5. 为 `apply_patch` 增加真实模型端到端缓存/冲突验收，并处理目标文件被外部修改时的失效策略。
6. 完成手动压缩/重置、压缩事件留档、记忆 TTL/来源/冲突提示与项目实体表。
7. Web Agent 另立 V1.1 P0：逐平台登录、DOM 选择器、完成信号、服务条款评估。
8. 收集真实使用反馈，按影响面迭代，不再新增独立基础设施建设阶段。
