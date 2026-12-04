# PROGRESS — AgentWorkbench

> 单一事实来源：阶段门禁、真实证据、下一步。会话中断后从这里恢复。

## 当前状态

- 当前阶段：**P0–P9 通过（P5 A05/A06/A09 待补测；P8 模型回合已用本机 Codex 真实通过）；Session-Centric R0–R6 通过；Flutter 迁移 R1 + R2 通过并冻结（`r2-freeze-20261201`）；R3 群组会话 + 统一消息 R3-MSG 一期已入库；架构精进 R1–R3 已实施（`docs/audit/ARCHITECTURE-IMPROVEMENT-IMPL-2026-12-03.md`）**
- 工作树（2026-12-02 起单树）：`G:\AgentWorkbench` + `main`；`G:\AW-GROUP` 双线已结束
- 当前分支：`main`
- 最近更新：2026-12-03
- 最近提交：以 `git log -1` 为准；工作树 `src/`、`frontend/`、`tests/`、`docs/` 应为 clean，仅 `artifacts/` 为未跟踪证据
- 最近提交：以 `git log -1` 为准（R2.6 联合验收）；R2 冻结后工作树 `src/`、`frontend/`、`tests/`、`docs/` 应为 clean，仅 `artifacts/` 与 `.tmp-*` 为未跟踪证据
- 架构精进（2026-12-03）：R1 群组终态跨表一致 + 取消分支通知（A01/A03）、R2 重试/恢复共用持久化执行输入 + 恢复闸门 + 重试语义（A02/A05/A07）、R3 内容证据判重 + 类型化事件信封 + 丢帧补快照（A04/A06/A09）、R5 第一批启动契约修复（A12）；R4 事务事件箱（A08）已落地，热路径有序执行仍待做
- 架构：事件驱动多会话 Runtime + 统一 `AgentAdapter` + 有向通信拓扑 + 执行事件审计 + Task/Turn/Delivery 分离 + 外部副作用幂等边界 + 独立会话窗口 + Supervisor 规则引擎（见 `docs/ARCHITECTURE-V2.md`、`docs/RELIABILITY-P0.md`、`docs/RELIABILITY-P1.md`、`docs/WEB-AGENT.md`）
- 运行方式：**Flutter 外壳**（`frontend/`，Windows Release 已真实运行，见 `docs/audit/R2.6-ACCEPTANCE.md`）；Qt GUI（`start-gui.cmd`）是迁移前历史，安装包与安装向导开发仍暂停
- 约束：四条路线并存（API / Web / Native / A2A）；Web 已作为普通 Agent 接入 Runtime（P9），仅 Open WebUI 预设；Native 用官方 Codex + ChatGPT 账号，不引入第三方模型 Key；A2A 仅保留路线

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
| P5 | Windows 打包、A01–A10 验收 | **安装包与安装/启动通过；A05/A06/A09 待补；后续暂停** | `dist/installer/AgentWorkbench-Setup-0.1.0.exe`、`p5_product_acceptance.json` |
| P6 | 三项必要修正（只读不缓存、幂等不误阻塞、预算三动作）+ GUI 商业化 + 启动性能 | **通过（真实桌面）** | `artifacts/acceptance/p6_*.png`、本节记录 |
| P7 | Web Agent 独立验证环境：真实网页登录/持久化 Profile/收发/流式/停止/新会话 + 本地 MCP 闭环 | **通过（真实网页 + 真实工具）** | `artifacts/acceptance/web_tool_loop.jsonl`、`web_09_tool_loop_chat.png` |
| P8 | Native Agent：官方 Codex app-server（stdio JSON-RPC）接入 Runtime/路由/审批/取消/恢复 + GUI 账号入口 | **协议与集成通过；模型回合已用本机 Codex 真实通过（R5）** | `docs/CODEX-NATIVE.md`、`artifacts/acceptance/session_centric/R5_E2E.md`、`codex_native_probe.json`、`codex_native_e2e.json`、`codex_gui_*.png` |
| P9 | Web Agent 接入 Runtime：账号/浏览器池/普通 Agent 路由/会话恢复/多账号隔离 + GUI 入口 | **通过（真实网页 + 真实工具）** | `docs/WEB-AGENT.md`、`artifacts/acceptance/web_agent_e2e.json`、`web_gui_*.png` |
| Session-Centric | AgentProfile、会话订阅、多 active 协作、三状态轴、通用有向图、会话中心 UI、Migration 8 | **R0–R6 通过；五项已知边界未验收** | `docs/ADR-SESSION-CENTRIC.md`、`artifacts/acceptance/session_centric/R6_FINAL.md` |

## P0 结论

- `pydantic-ai-slim==2.77.0` + `pydantic-ai-harness==0.77.0` 可共同运行。
- DeepSeek、火山 Ark 真实流式与工具调用通过。
- 官方 `FileSystem`、`WindowsWorkspace.run`、`SqliteConversationStore`、`Memory`、`TieredCompaction` 均真实跑通。
- 官方 `Coder` 不作为 V1.0 基座：捆绑 `delegate_task`，工具契约不符，Windows shell 不可控。
- OpenAI/Anthropic 原生只有适配器与构造测试，本机无 Key，真实成功调用未验证。
- Web Agent：已在真实 Open WebUI 网页完成登录、收发、流式、停止、新会话与本地 MCP 工具闭环（见 P7）；ChatGPT/Claude 条款禁止，未适配。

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

## P6 产品体验记录（2026-11-30）

用户明确：**RELIABILITY-P1 认可，不再启动新的基础设施补强阶段**。只修三项直接影响正常使用的问题，其余全部转入“Agent 能否真正干活、软件是否好用”。

### 三项必要修正

1. **动态只读操作不再走副作用账本**
   - `runtime/side_effects.py` 新增 `READ_ONLY` 策略与 `is_read_only_command()`：`git status/diff/log/show`、`dir/ls/Get-ChildItem`、`Get-Content/type`、`pwd/whoami/Get-Location/Test-Path`。
   - 含重定向（`>`/`<`）或 `Out-File/Set-Content/Add-Content/New-Item/Remove-Item/Move-Item/Copy-Item/Rename-Item/Clear-Content/Tee-Object` 的命令不会被误判为只读；`echo` 已从只读名单移除。
   - `reserve()`/`begin()` 对只读命令直接返回 `None`：不创建/读取 `external_effects`，不被历史 `started/uncertain` 阻塞，也不缓存结果；`session_worker._on_tool_call()` 兼容 `None`。
2. **幂等保护收敛到异常恢复与不确定副作用**
   - `run_command` 成功结果不复用，新调用重新执行；并行同键命令等首调结束再执行；`failed/denied/discarded` 可重试；`uncertain` 仍阻塞到人工核验。
   - `write_file`/`apply_patch` 仅在相同 `delivery`/`turn` 内复用，且复用前重读文件校验内容与 `post_sha256`。
3. **预算改为三种显式用户动作**
   - 删除 `BudgetReport.overridden` 与永久 `budget_override`；`evaluate()` 不再读该标志，旧标志无法永久绕过。
   - 新增 `raise_budget_limits()`（每类上限取 `max(旧上限×1.5, 实用量×1.1, 旧上限+1)`）与 `clear_budget_limits()`。
   - Runtime 提供 `resume_task_with_budget` / `resume_task_without_budget`，共用 `_resume_after_budget_action()`：清标记、写 `last_budget_action`、持久化新预算、恢复 Task 与暂停协作、记 `budget_events`。
   - UI 新增 `BudgetRecoveryDialog`：追加预算（5–500%，默认 50%）/ 解除限制 / 结束任务；不再有“超预算继续”开关。

### GUI 与性能

- `ui/theme.py` 统一 Fusion + `Segoe UI Variable` 中性蓝主题，覆盖工具栏、侧边栏、表格、按钮、Tab、滚动条。
- 主窗口改为商业化侧边栏：品牌 `AgentWorkbench`、“多 Agent 本地工作台”、搜索、会话列表两行（名称 + 状态·模型）、底部“本地 Runtime · 源码运行”；header 卡片显示会话/模型/工作目录。
- 独立 `SessionWindow` 增加 `记忆`、`打开目录`；聊天改气泡式；主窗口与独立窗口都在加载/新消息后滚到底部（`QTimer.singleShot(0, ...)`）。
- 主窗口切换会话先刷 header 与“正在加载会话…”，再延迟渲染，并用 `_load_token` 防旧加载覆盖。
- `app.py` 加入启动 splash 与延迟导入（provider / harness / memory / conversation），并提供 `AGENT_WORKBENCH_STARTUP_PROBE` 探针。
- 启动性能：**总启动 3.3–3.65s**（import 0.54–0.56s、splash 2.70–2.94s、窗口 2.64–2.86s），常驻内存 **≈133MB**；优化前为 4.7–5.7s / ≈200MB。

### 真实桌面证据

- `artifacts/acceptance/p6_product_ui.png`：主窗口 + “桌面 Agent B”独立窗口并排，主题、会话列表、聊天、工具表、操作按钮全部正常。
- `artifacts/acceptance/p6_budget_dialog.png`：便携数据目录实例中，`task_budget_demo` 超限后点“恢复”弹出“任务预算已超限”对话框（`max_tokens 已超限（100 / 100）` + 处理方式 + 追加比例）。
- 实际执行“追加预算 50%”：任务由 `paused` 变 `running`，`budget_json` 由 `max_tokens=100` 变 `150`，`progress` 中 `budget_blocked`/`budget_override` 均已清除、`last_budget_action=limit_raised`，`budget_events` 记 `用户追加 50% 预算`，`external_effects` 为 0。
- 任务管理对话框刷新修正：`refresh()` 保留原选中行并强制重画详情，避免“列表已是 running、详情仍显示 paused/需恢复”。

### 验收口径

- 不再用 offscreen/mock/fixture/单测单独宣称体验通过；体验结论只来自真实桌面操作。
- 单测：**41 项通过**（新增只读绕过、预算追加/清除、Runtime 预算动作）。

## P7 Web Agent 通道记录（2026-11-29）

定位：**独立技术验证环境，不作为正式产品依赖**。正式产品不内嵌、不启动、不绑定 Open WebUI；验证环境放在 `.p0tmp\openwebui`，与主 venv（3.12）分离，Open WebUI 用自带 venv（3.11.18 / 0.13.5）。

### 合规前置

- ChatGPT / Claude 网页版条款明文禁止自动化操作，因此**未**对其打开登录窗口，也未做 DOM 适配；本条不再论证。

### 已落地的代码（主仓 `src/agent_workbench/`）

- `adapters/web_playwright.py`：`WebChatProfile` 全部平台字段可选（留空走通用信号）；`_wait_ready()`（等输入框，超时抛 `AdapterNotAvailable` 并标 `login_required`）、`_dismiss_overlays()`、tiptap 走键盘输入 + Enter 兜底、`wait_for_completion` 用“正文非空且稳定 1.0s”作通用完成判据、`get_output` 先剥按钮/行号再取文本。
- `adapters/web_profiles.py`：Open WebUI 选择器 profile（平台专属部分集中在此，通用交互留在 adapter）。
- `mcp_server.py`：官方 MCP SDK 2.x `MCPServer`，暴露 `read_file`/`write_file`/`list_dir`/`run_command`；`AW_MCP_ROOT` 限定根、路径越界拒绝、危险命令拦截、UTF-8 统一、300s 超时、20k 截断。
- `mcp_client.py`：`LocalMCPClient`（stdio，显式 `errlog`，`model_dump(by_alias=True)` 取 `inputSchema`）。
- `runtime/web_tool_loop.py`：`build_protocol()` / `parse_tool_call()`（fenced + 平衡 JSON 双路，可穿透 Open WebUI 代码块的“折叠/保存/复制/行号”污染）/ `WebToolLoop.run()`（空回复催一次、逐轮 JSONL 审计、`FINAL:` 收尾、上限 12 轮）。
- `scripts/web_login_profile.py`（可见窗口人工登录，不读凭据）、`scripts/web_platform_probe.py`（任意平台 DOM 体检）。

### 真实证据

- 适配器端到端：`start_ms 1837`、首答 `5590ms`、二答 `4442ms`、停止 `61ms`、新会话后输入框可用；生成中事件 45 个。
- 完整闭环（`artifacts/acceptance/web_tool_loop.jsonl` 8 行 + `web_tool_loop_report.json`）：7 轮工具调用，`list_dir → read_file(README) → read_file(calc.py) → read_file(test_calc.py) → run_command(pytest, 2 failed) → write_file(calc.py) → run_command(pytest, 4 passed)`，模型自行总结 `FINAL`；`elapsed_s 39.7`、`wall_s 48.0`、`pytest_exit 0`。
- 截图：`web_09_tool_loop_chat.png`（真实网页对话，含工具结果回填与 FINAL 结论）、`web_04_first_reply.png`、`web_03_chat_home.png`。
- 单测：**46 项通过**（新增 `tests/test_web_tool_loop.py` 5 项：fenced 解析、代码块污染解析、FINAL 不误判、无关 JSON 忽略、协议含工具）。

### 验证环境说明（不属于交付物）

- `ark_proxy.py`：本机 OpenAI 兼容网关（`127.0.0.1:9099`，对外 `aw-chat`，上游火山方舟接入点）。存在原因：Open WebUI 会拉 `/models` 并挑中视频模型，而方舟 chat 模型 id 不可直调。仅验证环境使用。
- Open WebUI 连接配置只能改 `data/webui.db` 的 `config` 表并重启，`OPENAI_API_CONFIGS` 环境变量在 0.13.5 不生效。

## P8 Native Agent（Codex App Server，2026-11-30）

定位：把官方 Codex 作为**普通 Agent** 接进现有 Runtime，不复制执行器、不改核心状态机、不引入第三方模型 Key。

### 接入方式

- `adapters/codex_app_server.py`：进程池 + stdio JSON-RPC 2.0（换行分帧、请求/响应关联、服务端请求分发、通知多播）。一个进程服务多个线程，线程自带 `cwd`。
- `adapters/codex_native.py`：`AgentAdapter` 五方法实现；`thread/start`/`thread/resume`/`turn/start`/`turn/interrupt`；事件映射到现有 `text_delta`/`tool_call`/`tool_result`/`completed`；审批按会话权限自动裁决并逐条落系统消息。
- `adapters/registry.py`：显式声明四条路线（API / Web / Native / A2A），GUI 直接渲染；A2A 仅保留入口。
- `application/codex_accounts.py` + `ui/codex_account_dialog.py`：账号读取、浏览器登录、设备码登录、退出；独立事件循环，Qt 不阻塞；登录后让运行时进程池失效，下一轮自动用新凭据。
- Runtime：`session_worker` 对 `adapter_type=codex` 跳过 API Key 与 Pydantic 会话历史，其余（Turn、预算、消息、协作、Supervisor）完全复用。

### 账号与配置边界

- 共享模式复用 `~/.codex` 登录态；独立模式用 `%LOCALAPPDATA%\AgentWorkbench\codex_home`。
- 只以 `-c mcp_servers={}`、`-c notify=[]` 做**进程内**覆盖，屏蔽全局 MCP 与 turn 结束钩子；不写、不改 `~/.codex/config.toml`。
- 不读取、不复制、不打印 token；只渲染 `account/read` 的邮箱/套餐。

### 真实证据

- `scripts/codex_probe.py --home shared`：6.6s 完成 `initialize → account/read → thread/start`，返回真实 ChatGPT Plus 账号与 `gpt-6.2-astra`；报告 `artifacts/acceptance/codex_native_probe.json`。
- 独立目录：`account/read` 返回未登录 + `requiresOpenaiAuth=true`；`account/login/start` 返回真实 `auth.openai.com` 链接与 `loginId`；`account/login/cancel` 返回 `canceled`。
- `scripts/codex_e2e.py --timeout 60`：真实建会话 → `turn/start` → 60s 无助手消息 → `stop_session` → turn `cancelled`、session `idle`；报告 `codex_native_e2e.json`。
- GUI：`codex_gui_main.png`（工具栏“Codex 账号”）、`codex_gui_account.png`（已登录/未登录、共享/独立切换）、`codex_gui_new_session.png`（Native Agent 选中后模型锁定为 Codex）。

### 网络限制与后续验收（如实记录）

- 当时本机 `chatgpt.com:443` 与 `api.openai.com` 均不可达（TCP 不通、HTTP 超时），`turn/start` 之后模型请求没有返回；未用任何第三方模型替代验收。
- 后续已通过本机 Codex 的真实回合完成 P8 模型验收，证据见 `artifacts/acceptance/session_centric/R5_E2E.md`；`chatgpt.com` 网页登录回调仍未单独验证。

### 验收口径

- 单测 **60 项通过**（新增 `tests/test_codex_native.py` 14 项：权限策略、线程存储、事件映射、审批应答、四路线清单、账号归一化、登录后进程池重建）。
- `compileall` 通过；`pytest` 全量无回归。

## P9 Web Agent 接入 Runtime（2026-11-30）

定位：把"网页里已登录的对话"接成普通 Agent，与 API / Native / A2A 并存，不重构核心。

### 落地方式

- `adapters/web_profiles.py`：账号清单与浏览器目录（`%LOCALAPPDATA%\AgentWorkbench\web_accounts.json`、`web_profiles/<id>`），支持复用已有目录；中文名追加哈希避免 id 冲突；`WebSessionStore` 保存 `session_id → account_id / conversation_url`。
- `adapters/web_browser.py`：按账号复用 persistent context；同一目录不允许两个 Chromium。
- `adapters/web_agent.py`：`AgentAdapter` 五方法；每轮先 `goto` 上次 URL，再 attach page、跑工具循环、把 `page.url` 写回；工具事件映射为 Runtime 事件，token 记 0。
- `adapters/registry.py`：Web 路由开放；未绑定账号时抛 `AdapterNotAvailable`。
- `runtime/session_worker.py`：Web 跳过 API Key 与会话历史；`failed/failure` 映射为 ERROR（同时修掉 Codex 同类隐患）。
- `application/service.py`：`ensure_web_model()`、账号 CRUD、`web_account_busy()`、Web 会话必绑工作目录。
- `mcp_server.py` / `mcp_client.py`：`AW_MCP_PERMS` 按会话权限过滤工具清单。
- GUI：主窗口「Web 账号」入口、账号对话框（新增/登录/检查/移除）、新建会话选 Web Agent + 账号，模型锁定 `Web（浏览器账号）`。

### 真实证据

- `scripts/web_agent_e2e.py --timeout 180` → `web_agent_e2e.json`，`ok=true`：
  - remember 21.9s「已记住」；
  - tool 44.0s：幻觉工具记 `error`、`read_file` 成功，答「第一行的一级标题是「计算器项目」」；
  - restore 15.2s：重建 `AppService` 后同一会话答「你让我记住的数字是 731。」；
  - isolated 30.6s：未登录账号失败并提示 `/auth`。
- GUI：`web_gui_main.png`、`web_gui_accounts.png`、`web_gui_new_account.png`、`web_gui_new_session.png`。
- 平台化：`scripts/web_agent_platform.py --timeout 120` → `web_agent_platform.json`，`ok=true`：路由可用、Web 会话写入 `task_sessions`、普通回合 `idle`、Supervisor 对失败账号记录 `turn_failed`/`session_failed`。
- 单测 **69 passed**（新增 `tests/test_web_accounts.py` 9 项）；`compileall src` 通过。

### 修复的真实缺陷

- 网页完成判定曾把模型名 "aw-chat" 当答案：改为只取 `.markdown-prose`，正文稳定 1.8s（done 时 0.6s）。
- 测试等待基线错误：改为发送前记录助手消息数，等消息数增长。
- 工具失败曾被记成 success：适配器改发 `error`，Runtime 兼容 `failed/failure`。
- GUI 工具栏动作创建后未加入布局；中文账号 id 撞车；对话框按钮英文——均已修。

## 未完成 / 风险

- P1 的“双窗口”已完成：主窗口可打开多个独立 `SessionWindow`，共用一个 Runtime。
- P4 断网注入已完成 DNS/TLS/响应丢失与恢复；强杀验收见 `docs/RELIABILITY-P0.md`、`docs/RELIABILITY-P1.md`。
- 独立会话窗口已提供任务/USAGE、工具表、实时事件与停止/暂停/恢复/取消；本轮真实桌面尚未完成长任务中途点击验收。
- 外部副作用已实现执行前查询与缓存复用；`write_file`/`apply_patch` 复用前校验文件状态，成功命令一律重新执行。非只读命令与未知 API 写入仍是 `uncertain_only`，不能宣称绝对幂等。
- 当前没有 HTTP/API 请求工具，`server_idempotent` 只是预留分支；API 写入去重未实现真实验收。
- 项目/共享任务记忆与记忆管理 UI 已完成基础版；手动压缩、压缩可观测性、记忆 ACL/TTL 未实现，详见 `docs/MEMORY-AUDIT.md`。
- Supervisor 最小可用版本已交付：本地事件记录、重复失败/任务阻塞/无进展规则、提醒与可选自动暂停、按需模型分析；告警跳转目标会话、删除配置归档监督会话已补（`61c803d`）。
- P5 安装包已生成并完成静默安装/启动；干净 Win11 机器、卸载、签名与升级尚未验收；A05/A06/A09 仍需真实桌面补测。
- Web Agent 已作为普通 Agent 接入 Runtime（P9），真实跑通账号隔离、会话恢复、工具失败状态；仍只有 Open WebUI 预设，Web 作为协作收件方/发件方的真实往返、文件上传、模型切换未实测；ChatGPT/Claude 因条款禁止不做适配。
- 独立后台 Runtime 进程未做；V1.0 采用单进程 + Runtime 无 Qt 依赖，关闭窗口由托盘保活。
- `SummarizingCompaction` 可能有损；原始审计仍在 DB，但 UI 尚未标注“已压缩”。
- 监督会话把本地记录摘要作为用户消息注入，内容正确但呈现方式可进一步收敛。
- Native Agent（Codex）协议与 Runtime 集成已过：真实握手/账号读取/建线程/停止可用；模型回合已由本机 Codex 真实回合验收（`R5_E2E.md`），`chatgpt.com` 网页登录回调仍未验证；审批目前按会话权限自动裁决并留痕，不是逐次弹窗；Codex 若不发 `thread/tokenUsage/updated`，预算只统计回合与工具调用。

## 群组任务模式统一与人工定义工具执行能力（2026-12-04）

- **任务模式（handoff=task）**：除"人工创建定义"外，其余逻辑与收消息模式相同；**人工定义工作区为必选项**（`create_group` / `create_group_v3` 在 handoff=task 且无 workspace_path 时直接拒绝）。
- **Migration 26**：`group_member_policy`（群组内人工定义的成员权限 / allow / deny / expires_at）+ `agent_groups.member_intents_json`（人工定义的成员分工）。
- **权限放大**：群组内可给成员开比会话更高的权限——临时授权、只在群组内生效、**不写回会话表**（`agent_builder._effective_session` 构造临时视图；离开群组后成员仍是原会话权限）。
- **allow/deny**：复用会话 `tool_policy` 白名单语义，保存时合并去重。
- **成员分工**：`member_intent` 按成员注入系统提示（群组目标之外的专属职责/交付物）。
- **API/UI**：`PATCH /groups/{id}/members/{sid}/policy`、`PUT /groups/{id}/member-intents`；React `EditGroupDialog` 增加成员分工输入 + 读/写/终端/危险开关 + 保存能力（中英双语）。
- **门禁**：`check_feature_parity` 的 web 方法扫描支持对象字面量与泛型；负例副本树同时复制 `web/src`（A12 后 React 是发布界面）。
- 回归：`tests/test_group_member_policy.py` 9 例；group 相关套件 74 passed；`npm run build` 通过。

## 会话画布 / 代码图谱（2026-12-04，规格 `AgentWorkbench_CodeGraph_Canvas_Development_Spec.md`）

- 分支 `feat/session-codegraph-canvas`（基线 `0782e75`）；G1 `a45b1ad`、G2 `716f37e`、G3 `813614f`、G4 `22a965c` 独立提交。
- **G0 实测阻塞（`docs/canvas/cgc-compatibility.md`）**：CGC 0.6.13 可安装、gateway 可启动、契约已冻结；但 B1 gateway 后台索引永不推进、B2 索引后只有 Repository 级节点（无 File/Class/Function/CALLS 事实）、B3 全局 Kuzu DB 不隔离。**未通过 G0 门禁，不宣称 CGC 可用**；A01/A02/A03/A18 真实集成验收阻塞，上游修复后补跑。
- 已交付（不受阻塞）：provider 抽象与契约、受控快照/manifest、Migration 27（画布表）、CanvasService（状态机/CAS/幂等/双层授权）、受鉴权 REST（`api/routers/canvas.py`）、9 个画布工具（`canvas_edit` 独立开关）、双向会话引用（`canvas_refs` 服务端核验）、React Flow 前端（RightDock 共用容器/双视图/源码预览）、事件目录与 dispatcher。
- 回归：全量 `pytest -q` **665 passed / 1 skipped**；`check_boundaries --strict-size` PASS；`check_feature_parity` PASS（routes 182/缺口 0）；`npm run build` 通过；`scripts/acceptance_canvas_real.py` AW 侧 7/7。
- 线上已重启（`http://localhost:8766/`）：`canvas/index` 200（provider_ready=false 真实状态）、`canvas/documents` 200。

## 下一步

0. **多 Agent 群组会话已交付（2026-12-01）**：见上方群组小节；后续可扩展 R3 Scheduler 发言策略、H4 Task Planner 自动建群、工作组/自动化工作流。
0b. **架构精进（2026-12-03）剩余项**：R4 有序数据库执行（把单元写事务移出 asyncio 热路径，先按 `scripts/measure_hotpath.py` 的基线验证改善）；R5 职责拆分（GroupLifecycle / RelayPlanner / RetryContextBuilder 已部分落地，GroupReadModel 与仓储按域拆文件待做）与 React 门禁口径、发布链（构建产物记录 commit / 迁移版本 / 前端构建版本 / 依赖哈希）。详见 `docs/audit/ARCHITECTURE-IMPROVEMENT-IMPL-2026-12-03.md`。
1. 真实桌面补测 A05/A06/A09：多 Agent 协作、长任务暂停/恢复/停止、记忆查看/编辑/删除。
2. 监督告警跳转与删除配置归档已补（`61c803d`）；剩余摘要消息展示优化。
3. **安装包与安装向导：暂停**（干净 Win11、卸载、签名、SmartScreen 一并冻结；不做无收益投入）。
4. 补真实 HTTP/API 工具时，先设计服务端幂等键透传和查询接口；没有这些能力时继续使用 `uncertain_only`。
5. 为 `apply_patch` 增加真实模型端到端缓存/冲突验收，并处理目标文件被外部修改时的失效策略。
6. 完成手动压缩/重置、压缩事件留档、记忆 TTL/来源/冲突提示与项目实体表。
7. Web Agent 后续：补 Web→API 协作往返、文件上传、模型切换实测；按需做自定义平台选择器编辑与账号目录清理入口。
8. P8 模型回合已验收；剩余补一次 Codex 与 API Agent 的协作往返、`chatgpt.com` 网页登录回调验证；再决定是否加逐次审批弹窗。
9. 以“Agent 能否真正干活 + 软件是否好用”为唯一判断标准继续迭代：启动速度、内存、界面响应、多 Agent 协作效率、操作步数；不影响核心功能的问题记为技术债务，不扩建基础设施。




## Session-Centric 增量（2026-11-30）

- 状态：**R0–R6 已通过独立监督复核（B1/B2/C1 修复后复验通过）；五项已知边界未验收。** Migration 8 已落地；AgentProfile、会话订阅、持久事件日志、通用协作图和会话中心 UI 已接通。
- 文档：`docs/ADR-SESSION-CENTRIC.md`、`docs/SESSION-CENTRIC-AUDIT.md`、`docs/DATA-MODEL-SESSION-CENTRIC.md`、`docs/migrations/down_8.sql`；批次证据在 `artifacts/acceptance/session_centric/`。
- 数据：真实库已备份并迁移到 8（备份 `workbench_pre_m8_20261130_092417.db`）；新增 `agents`、订阅/收件箱/事件日志、`subscription_wake_grants`、`permission_grants`、`turn_verifications`、`session_wake_ledger`、连接状态三列。
- 运行时：同一 Session 多 active 协作、多订阅来源；通信并行、Turn 按 SessionWorker 串行；Observe 默认、Wake 必须 grant；关键事件先落库再分发；subscription Turn 与 inbox consumed 同事务；跨订阅按 collaboration 分组去重；cooldown/限流按批执行；历史补读；启动时追平进程停机事件；claimed→uncertain 人工核验；归档/删除会停用/清理订阅。
- UI：侧栏会话中心、配置库、新建会话语义、三状态 Pill、订阅面板、通用有向图协作创建、人工核验入口；拓扑同对会话多协作保留平行边。
- 验证：全量 `pytest -q` **109 passed（R6 final 49.61s）**；`compileall` 通过。真实 Codex 单轮、同 AgentProfile 多会话、双 active 协作、双订阅、8 秒空闲零模型调用、自动唤醒、多轮协作、跨进程重启续读均通过；R6 补 **600 秒空闲 Observe**（turns/messages/usage/tool_calls/adapter_instances/model_events 全 0）与 **运行中强杀恢复**（Turn→interrupted、`turn_verifications` pending、无自动重放）。DeepSeek 仍为 402，未伪装成功。
- 未完成（非阻塞边界）：真实鼠标拖动拓扑/托盘/多窗口手工操作仍以 offscreen 冒烟为主；外部 Codex/Web 断线重连依赖 Adapter 上报，未做网络故障注入；`wake_ledger` 24h 清理未做长时运行；拓扑仍是 Session 节点 + 每协作平行边，未升级每协作独立图层；`idx_inbox_collab_event` 由 `InboxRepository.__init__` 启动时创建，是临时兼容措施，未纳入 Migration 8；Migration 9 必须正式纳入迁移体系。

## 会话删除与记忆生命周期（增量 P2）

- 主窗口会话右键可选择保留或抹除专属记忆。两种模式都会先阻止该会话接收新工作、等待 Worker 关闭，再清除本地聊天、模型历史和 Adapter 映射。外部平台历史和登录账号保留。
- Migration 9 保存删除请求、用户选择与完成时间。跨存储清理中断时按原选择重试，启动时先恢复未完成删除。保留的文件可在记忆页“已删除会话记忆”查看、导入或永久删除。
- 验证见 `tests/test_session_deletion.py`。测试使用隔离 SQLite 数据、官方历史和记忆存储、实际 Runtime 和 Qt 离屏窗口。运行中删除通过本机 HTTP 连接验证请求中断，覆盖待执行消息、独立窗口关闭、共享作用域隔离、双路线本地映射、归档导入与失败重启恢复。全套回归 119 项通过。

## 延迟选择项目工作区（2026-11-30 收尾）

- 设计事实源：`docs/design/workspace-binding/AUDIT-and-DESIGN.md`；证据：`artifacts/acceptance/workspace-binding/`。
- 去掉三处静默 `Path.cwd()` 回退（`session_worker`、`codex_native`、`web_agent`）；无工作区会话为「仅聊天」：工具不挂载，兜底调用返回 `NO_WORKSPACE` denied 并发 `workspace_required` 事件；Codex/Web 在无目录时于拉起子进程/开浏览器之前明确失败，不产生外部副作用。
- `AppService` 新增 `set_session_workspace` / `authorize_session_permission` / `revoke_session_permission` / `session_permission_grants`；繁忙（running/queued/tool）拒绝切换；切换根目录撤销 write/terminal 授权；移除工作区先撤权再置空；快照只在 Turn 开头读取，变更只影响下一 Turn。
- 新增事件 kind：`session_workspace_changed` / `session_permission_granted` / `session_permission_revoked` / `workspace_required`；复用既有 `permission_grants` 表，无新 Migration。
- UI 接线：新建会话可不选目录、Composer 项目面板切换目录与授权、缺目录时提示选择文件夹；5 张真实离屏截图见验收目录。
- 测试：`tests/test_workspace_lifecycle.py`、`tests/test_workspace_ui.py`、`tests/test_new_agent_dialog_routes.py`；中间一轮曾有 2 项路由测试失败，修复后全套回归通过（见本轮收尾汇总）。

## 长期记忆 M0：空间/条目/授权/审计（2026-11-30 收尾）

- 设计事实源：`docs/design/memory/AUDIT-AND-MODEL.md`；证据：`artifacts/acceptance/memory/`（含 7 张记忆中心截图）。
- Migration 10 新增 `memory_spaces` / `memory_entries` / `memory_grants` / `memory_access_log` / `memory_workgroup_members` / `memory_settings`；条目为事实源，官方 `memory_files` 仅作注入投影，可随时重建。
- `application/memory_policy.py` 是全工程唯一授权判定点：默认拒绝、read/write grant、once/timed/persistent 三模式、once 注入即消费、每次判定（含 denied）写审计；工作组 > 项目 > 会话顺序拼接。
- 安全收口：agent_builder 不再挂载 harness `Memory` capability（其自带四工具可绕过授权）；Agent 工具集无任何记忆入口，记忆只经服务层判定后注入 instructions；自动记录只写本会话空间且不自动获得读取权。
- 自动记录流水线：turn 完成后经 `memory_record_provider` 回调确定性提炼（不调模型），受 `memory_settings.auto_record` 开关控制，写失败不阻断 turn 收尾。
- 会话删除三选一（keep / purge_session_only / purge_all）与新空间模型对齐；换模型不影响授权。
- UI：新增 `ui/memory_center.py` 记忆中心（会话/项目/工作组空间、归档、授权管理、访问审计、记忆设置）。
- 测试：`test_memory_policy.py`、`test_memory_lifecycle.py`、`test_memory_agent_surface.py`、`test_memory_center_ui.py`；M0 轮次 183 passed / 1 skipped。

## 长期记忆 M1–M3：中心收尾 / Composer 交互 / 端到端验收（2026-11-30）

- M1：记忆中心正文 16px 行高、归档确认与真实数据截图；证据 `artifacts/acceptance/memory/`。
- M2：Composer 记忆芯片与状态面板、主/独立窗口层接线、拓扑详情记忆行、删除会话三选一接入 UI、继承/转移/合并复用 M1 对话框；测试 `tests/test_memory_interactions.py`。
- M3：12 条端到端验收 `tests/test_memory_acceptance.py`（迁移后真库 + 真实服务层 + 真实控件；替身仅外部模型端点与模态事件循环）；全量 **215 passed, 1 skipped, 0 failed**，证据 `pytest-m3.txt`、`M3-REPORT.md`。
- 观察项：`storage/database.py` 的 `execute` 返回 `lastrowid`，UPDATE 受影响行数被计为 0；授权撤销/过期清理实际生效，仅计数返回不准，本轮未改后端语义。

## 浮动执行状态条（UI V3 先行项，2026-11-30 收尾）

- 设计与报告：`docs/design/ui-v3-chat/status-bar/DESIGN.md`、`artifacts/acceptance/ui-v3-chat/status-bar/REPORT.md`。
- 新增 `ui/execution_status_bar.py`：事件归一（THINKING/GENERATING/TOOL_RUNNING/STOPPING/COMPLETED/FAILED）、每会话有界缓存 32 条、停止态只读复用 UiBridge、点击打开现有 Inspector；主窗口与 Focus 窗口同构居中、与 Composer 同宽对齐。
- 实测：事件→槽 P95 2.18ms、重绘 P95 2.32ms、空闲 CPU 增量 0.00%；9 张真实窗口/组件截图；`tests/test_execution_status_bar.py` 12 项。
- 已知边界：WAITING_APPROVAL 无真实事件来源、INTERRUPTED 无 emitter、Web 路线无 delta 不迁移 GENERATING、淡入淡出受 Qt 能力限制未实现。

## 多 Agent 群组会话（2026-12-01）

- 设计：`docs/design/groups/DESIGN.md`；Migration 13（`agent_groups` / `group_members`）。
- 后端：`runtime/group_ops.py`（GroupOpsMixin 挂入 RuntimeManager）——创建/编辑/归档/删除、成员添加/移除/排序/角色、共享工作区、确定性轮转接力、用户消息优先、@指定成员、开始/暂停/继续/停止、最大轮次、预算联动、重启恢复。
- 复用边界：不重建 Runtime/Turn 状态机/工具执行器；群组 = relay 协作之上的薄控制器；每成员独立 Session/模型/提示词/权限/工作区。
- 接力语义：仅 completed 轮次触发；failed/interrupted/cancelled/uncertain 不接力；同一完成事件幂等去重；禁止自触发；pause ≠ stop。
- API：`api/routers/groups.py` 17 条路由；事件目录新增 `group`（critical，先落库再分发）。
- Flutter：`groups_page.dart`（列表/创建/共享聊天/@成员/成员管理/排序/控制/历史回放）、`shell.dart` 群组导航入口（index 6）、app_store 群组状态与动作、api_client typed 方法、widget 测试 `frontend/test/group_chat_test.dart`。
- 验证：`tests/test_group_relay.py` 9 项全通过（接力/幂等/失败不接力/@ /暂停停止/最大轮次/单发言者/生命周期/预算/消息流）；feature parity 门禁 PASS（156 路由全分类、0 缺口）；架构门禁 `check_boundaries.py` PASS；全量 pytest **443 passed, 1 skipped**。
- 真实验收：`scripts/acceptance_group_relay.py` **25/25 通过**（真实后端进程 + 本地 fake OpenAI 流端点 = 真实模型请求路径）——五轮自动接力、用户中途输入影响输出、@指定成员、暂停/继续、停止、预算耗尽暂停、消息去重（delivery_count ≤ turn_count）、WS 事件流（group/turn_started/delivery/assistant_delta）、程序重启后群组存续且投递续跑；证据 `artifacts/acceptance/groups/group_relay.json`、`e2e-log9.txt`。
- 验收中发现并修复的真实缺陷：①`_advance_group_relay` 曾以内存 `turn.status`（恒为 running）判断完成态，导致永不接力——改为查数据库轮次终态；②创建群组时重复入队初始任务（start_collaboration 已入队）造成双轮；③WS 探针未回 pong 被服务端 4000 关闭、阻塞 HTTP 调用期间事件循环无呼吸点。
- 依赖关系：R3 Scheduler 落地后可替换 `_next_speaker`；H4 Task Planner 完成后可自动生成群组初始任务；Workgroup/自动化工作流基于 `agent_groups` 扩展。R2-G1～G11、R2.6 与其他技术债原样保留。
- 已知边界：本机未安装 Flutter SDK，`flutter analyze` 与 widget 测试未能在本环境执行（Dart 代码已按现有页面模式编写，widget 测试可在有工具链的环境运行）；Windows Release 构建同样待工具链可用后执行。

## 本轮收尾汇总（2026-11-30）

- 三条功能流（工作区绑定 / 记忆 M0 / 状态条）合流在同一工作树，共享 `service.py`、`session_worker.py`、`main_window_v2.py` 等文件，按功能流分多次提交。
- 恢复后复跑全量：**192 passed, 1 skipped（128s）**，`compileall src` 通过；证据 `artifacts/acceptance/memory/pytest-resume.txt`。

## Flutter 迁移 R2：前端补齐与门禁冻结（2026-12-01）

完整验收见 `docs/audit/R2.6-ACCEPTANCE.md`；门禁设计见 `docs/audit/FEATURE-PARITY-GATE.md`；能力矩阵见 `docs/harness/FRONTEND-CAPABILITY-MATRIX-20261201.md`。

- **门禁换版**：`scripts/check_feature_parity.py` 从「缺口数量上限」改为「缺口身份指纹白名单」（`METHOD` + 归一化路径）。新增缺口、等量替换、修好后未清清单三种情况都 FAIL。负例：`tests/test_feature_parity_gate.py` 26 例 + `scripts/verify_parity_gate_negatives.py` 12 例。
- **缺口清零**：R2 起点 `7 detected / 7 registered` → 终态 `0 detected / 0 registered`，`known_gaps: []`，豁免仍为 5 条既有项。
- **R2-G1…G11 全部闭环且各自独立提交**：恢复裁决副作用明细、会话诊断回放、任务详情与用量、协作完结、Agent 归档、记忆运维入口、会话生命周期动作、历史回放入口、Supervisor 视角、引擎设置与预算视图、系统诊断界面。
- **规模门禁**：`runtime/manager.py` 698 → 465 行，协作方法拆入 `runtime/collaboration_ops.py`（`CollaborationOpsMixin`），对外 API 不变；`check_boundaries.py --strict-size` 转 PASS。
- **Flutter lint**：`flutter analyze` 72 → 0 issues（`material_ui` 迁移 + RadioGroup / Matrix4 / null-aware 集合等逐项修复）。
- **客户端全局字号**：单一缩放源 `AppStore.fontScale` → `MaterialApp.builder` 的 `MediaQuery.textScaler`，等宽区域独立 `MonoScope`（绝对值替换，不做除法）；`--probe=font` 在 Release 里真实 `PUT /settings/font_scale` 并回读验证。
- **真实回归**：后端 `pytest -q` **434 passed, 1 skipped**；前端 `flutter test` **80 passed**、`analyze` 0 issues；Windows Release 构建成功并真实运行（客户端拉起后端、WS 已连接、21 个真实会话、截图入库外证据）。
- **冻结**：`r2-freeze-20261201`。
- **R3 起点需注意**：工作区存在未提交的「多 Agent 群组会话」前置改动（`domain/entities.py`、`storage/migrations.py` Migration 13、`storage/repositories.py`），不属于 R2，未纳入冻结，进 R3 时先评估其完整性与测试再决定提交或重做。

## R3 群组会话交付与前端复核（2026-12-01）

- 后端与协议：`8a7bda0` 提交 `runtime/group_ops.py`（`GroupOpsMixin`）、`api/routers/groups.py`（17 条 REST）、Migration 13（`agent_groups` / `group_members`）、事件目录新增 `group`（critical）。接力只认数据库 `completed` 终态，failed/interrupted/cancelled/uncertain 不接力；同事件幂等去重；`pause` 停投递、`stop` 取消执行。验收 25 项见 `artifacts/acceptance/groups/group_relay.json`。
- **前端侧原交付未验证**（对方环境无 Flutter SDK）：实际 `flutter analyze` 37 issues / 20 error，客户端编译不过。复核修复 9 项（导入路径、material_ui、`_nameController`、const 颜色、`MarkdownText` 签名、对话框 `Flexible` 崩溃、列表与详情不监听 store、详情进度读错字段、若干 lint），见 `docs/audit/R3-GROUP-FRONTEND-VERIFY.md`。
- 提交：`4e0ea0b`（缺陷修复）、`9db8517`（`group_chat_test.dart` 4 例：列表/发送+@/开始暂停/创建，全部断言真实 HTTP 请求）。
- 回归：`flutter analyze` **0 issues**、`flutter test` **84 passed**、`pytest -q` **443 passed / 1 skipped**、`check_boundaries.py --strict-size` **PASS**（routes 156 / gaps 0）、Windows Release 构建成功并真实运行到群组页（`artifacts/harness/groups/page5.png`）。
- 边界：真实库暂无群组数据，截图是空态；UI 侧未跑完整多轮接力（需真实模型调用），接力语义由后端 25 项验收背书。
- 清理：R2.6 期间排查用的两条 `stash` 已核对为被 `8a7bda0` 覆盖的旧快照，已 drop；`.tmp-r3-wip-backup/` 保留为文件级快照。
