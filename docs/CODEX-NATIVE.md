# Codex Native Agent（官方 App Server）

> 目标：把 Codex 作为**普通 Agent** 接进 AgentWorkbench，而不是再造一套执行器。
> 账号：ChatGPT 账号授权（复用官方登录态或独立登录），不引入第三方模型 API Key。

## 1. 为什么是 app-server 而不是嵌 CLI

`codex exec` 是一次性进程：没有会话句柄、没有审批回调、没有增量事件、无法中断。官方 `codex app-server` 暴露的正是这些能力（stdio JSON-RPC 2.0），所以适配器只做协议翻译，模型、工具、沙箱、审批语义全部留在 Codex 自己手里。

四类接入路线保持并存：

| 路线 | adapter_type | 执行者 | 状态 |
|---|---|---|---|
| API Agent | `pydantic_ai` | 自有模型 + Pydantic AI | 稳定 |
| Web Agent | `web_playwright` | 持久化浏览器 Profile | 独立验证环境，未开放 |
| Native Agent | `codex` | 官方 codex app-server | 本次接入 |
| A2A Agent | `a2a` | 跨进程协议 | 仅保留路线 |

`AgentAdapter` 五方法（`send_message` / `wait_for_completion` / `get_output` / `get_status` / `cancel`）不变，所以 Runtime、`DurableMessageBus`、Task/Turn、预算与 Supervisor 不需要为 Codex 改逻辑。

## 2. 代码位置

| 文件 | 职责 |
|---|---|
| `adapters/codex_app_server.py` | 进程池、stdio 帧、请求/响应关联、服务端请求（审批）分发、事件监听；`-c` 覆盖只存内存 |
| `adapters/codex_native.py` | `AgentAdapter` 实现：线程建立/恢复、回合、事件映射、审批策略、中断 |
| `application/codex_accounts.py` | 账号读取、登录/登出，跑在独立事件循环，Qt 不阻塞 |
| `ui/codex_account_dialog.py` | “Codex 账号”GUI：共享/独立目录、登录、设备码、退出 |
| `adapters/registry.py` | 四条路线清单 + 适配器构造 |
| `scripts/codex_probe.py` | 真实 app-server 探针（账号、线程） |
| `scripts/codex_e2e.py` | 真实 Runtime 端到端（建会话、发消息、停止、落报告） |

## 3. 协议映射

客户端 → app-server：

| 用途 | 方法 | 关键参数 |
|---|---|---|
| 握手 | `initialize` | `clientInfo`、`capabilities.experimentalApi` |
| 账号 | `account/read` | `refreshToken=false` |
| 登录 | `account/login/start` | `{"type":"chatgpt"}` 或 `{"type":"chatgptDeviceCode"}` |
| 登出 | `account/logout` | — |
| 建线程 | `thread/start` | `cwd`、`approvalPolicy`、`sandbox` |
| 恢复线程 | `thread/resume` | `threadId`、`cwd` |
| 执行 | `turn/start` | `threadId`、`input:[{"type":"text","text":...}]` |
| 中断 | `turn/interrupt` | `threadId`、`turnId` |

服务端 → 客户端（通知）：`item/agentMessage/delta`、`item/started`、`item/completed`、`turn/completed`、`error`、`thread/tokenUsage/updated`、`thread/status/changed`。

服务端 → 客户端（请求，必须应答）：

| 方法 | 应答 |
|---|---|
| `item/commandExecution/requestApproval` | `{"decision":"accept"|"decline"}` |
| `item/fileChange/requestApproval` | 同上 |
| `item/permissions/requestApproval` | `{"permissions":{...},"scope":"turn"}` |
| `item/tool/requestUserInput` | `{"answers":{qid:{"answers":[...]}}}` |
| `execCommandApproval` / `applyPatchApproval`（旧版） | `{"decision":"approved"|"denied"}` |

## 4. 权限与审批

会话权限映射成 Codex 的沙箱与审批策略，不需要新的 UI 开关：

| 会话权限 | sandbox | 命令审批 | 文件审批 |
|---|---|---|---|
| 只读（默认） | `read-only` | 拒绝 | 拒绝 |
| 写入 | `workspace-write` | 拒绝 | 允许 |
| 终端 | `workspace-write` | 允许 | 跟随写入 |
| 危险命令 | `danger-full-access` | 允许 | 允许 |

每次审批都写一条系统消息（`Codex 审批（执行命令）：pytest → 已允许`）并发 `codex_approval` 事件，用户能在聊天流里看到“它到底被允许做了什么”，而不是静默放行。

`request_user_input` 不阻塞：按“请自行判断并继续”作答，避免无人值守的协作回合卡死。

## 5. 会话与上下文

- 线程 id 持久化在 `%LOCALAPPDATA%\AgentWorkbench\codex_threads.json`，按 `home_mode:codex_home` 隔离；换账号后旧线程不会误用，恢复失败会重新建线程。
- 每轮先 `thread/resume`，因此关掉 AgentWorkbench 再打开仍能续聊；Codex 侧的历史仍是唯一事实来源。
- AgentWorkbench 只存自己的 Turn/消息/工具审计，不再复制一份 Codex 对话历史（避免两套上下文打架）。
- 一个 app-server 进程服务多个线程（线程自带 `cwd`），不为每个会话各起 400MB 进程。
- 删除会话会清理本地映射；Codex 侧线程仍在，可在官方客户端继续。

## 6. 账号：两种目录，都不改全局配置

- **共享**：`CODEX_HOME=~/.codex`，直接复用官方 Codex 的 ChatGPT 登录态。只读使用，不写 `config.toml`。
- **独立**：`CODEX_HOME=%LOCALAPPDATA%\AgentWorkbench\codex_home`，在 GUI 里单独登录，和官方客户端互不影响。
- 启动参数里的 `-c mcp_servers={}`、`-c notify=[]` 只作用于本进程：屏蔽用户全局 MCP 与 turn 结束钩子，避免它们的启动超时拖住我们的回合。这不是修改配置文件。
- 登录成功后会让运行时进程池失效，下一轮自动用新凭据重启 app-server；不需要重启整个应用。

## 7. 已实测 / 未实测

已实测（本机，2026-11-30）：

- 真实 app-server 握手：`initialize` → `account/read` → `thread/start`，6.6s，返回真实 ChatGPT 账号（Plus）与模型 `gpt-6.2-astra`。
- 独立目录 `account/read` 返回未登录、`requiresOpenaiAuth=true`；`account/login/start` 返回真实 `auth.openai.com` 授权链接与 `loginId`；`account/login/cancel` 返回 `canceled`。
- Runtime 端到端：创建 Codex 会话 → 真实发出 `turn/start` → 60s 内无助手消息（见下）→ `stop_session` 后回合 `cancelled`、会话回 `idle`。
- 单测 60 项通过（新增 14 项：权限策略、线程存储、事件映射、审批、四路线清单、进程池换号重建）。

未实测（需要你在能访问 ChatGPT 的网络下点一次）：

- 真实回合的流式输出与工具调用（本机 `chatgpt.com:443` 不可达，`turn/start` 后模型请求无返回，60s 超时）。
- 浏览器登录的完整回调（`auth.openai.com` 同样不可达）。
- 多 Agent 协作里 Codex 作为收件方/发件方的真实往返（协议与路由已通，模型回合未通）。

## 8. 复现命令

```powershell
# 账号 + 线程（不跑模型）
.\.venv\Scripts\python.exe scripts\codex_probe.py --home shared

# 独立目录
.\.venv\Scripts\python.exe scripts\codex_probe.py --home isolated

# 完整运行时（60s 内无回复会记录 blocked 并停止）
.\.venv\Scripts\python.exe scripts\codex_e2e.py --timeout 60

# 单测
.\.venv\Scripts\python.exe -m pytest tests\test_codex_native.py -q
```

报告：`artifacts/acceptance/codex_native_probe.json`、`codex_native_e2e.json`。

## 9. 边界

- 不实现 A2A；不改 Runtime 核心状态机；不引入第三方模型 Key 作为替代验收。
- 审批目前是“按会话权限自动裁决 + 审计”，不是逐次弹窗；需要逐次确认时再加 `approval_handler` 回调即可，协议已留好。
- Codex 的 token 用量来自 `thread/tokenUsage/updated`；若该通知缺失，预算只统计回合与工具调用，不统计 token。
