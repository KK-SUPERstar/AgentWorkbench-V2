# 豆包作为 AgentWorkbench 执行 Agent 的接入研究

- 日期：2026-11-30
- 范围：只做接入路线与可行性研究，不改 Runtime、Provider、数据库和业务代码。
- 结论口径：区分“豆包模型作为 Agent 大脑”和“豆包官方托管 Agent 作为执行运行时”，两者不是同一件事。

## 1. 结论

**能接，而且最短路径已经存在：把豆包模型接进 AgentWorkbench 现有的 `ark` Provider，让豆包负责规划与工具选择，AgentWorkbench 继续负责本地工具执行、权限、审计和会话恢复。**

这条路线不是新造轮子：

- `src/agent_workbench/providers/specs.py` 已内置 `ark`，Base URL 为 `https://ark.cn-beijing.volces.com/api/v3`。
- `src/agent_workbench/providers/factory.py` 把 `ark` 当作 OpenAI-compatible 的 `OpenAIChatModel` 构造。
- `src/agent_workbench/adapters/pydantic_ai.py` 已把 `tool_call` / `tool_result` 统一成 Adapter 事件。
- `src/agent_workbench/providers/probe.py` 已能验证文本流、真实工具调用和错误返回。
- `docs/P0-VERIFICATION.md` 记录了 Ark 的真实非流式、流式、工具调用，以及 Ark 与 DeepSeek 双会话并行的 Qt 验收。

因此当前缺的不是“协议接入”，而是：可用的方舟 API Key、明确的模型/接入点 ID、模型预设与产品化标签、一次真实文件读写和命令执行的验收。

如果目标是“豆包官方托管 Agent 自己拥有执行循环、云沙箱或本地 Worker”，则应走火山方舟 **Managed Agents**。这条路是官方能力，但需要新增一个 `AgentAdapter`，不能靠改一个 Base URL 完成。

## 2. 先把“豆包”拆成五个接入层

| 层 | 实际产品 | 能否作为执行 Agent | 关键事实 |
|---|---|---|---|
| A. 豆包模型 API | 火山方舟 Ark 的 Chat Completions / Responses API | **能，推荐作为“大脑”** | 官方 OpenAI 兼容；支持 Function Calling；模型 ID 或 Endpoint ID 调用；本地工具由业务侧执行 |
| B. 方舟 Managed Agents | `/agents` + `/environments` + `/sessions` + SSE 事件流 | **能，作为“官方执行运行时”** | 内置 `bash/read/write/edit/glob/grep`；云沙箱或自托管 Worker；有 Session、工具审批、MCP、多 Agent |
| C. 豆包助手 API | 方舟 `doubao_app` 工具，`chat/deep_chat/ai_search/reasoning_search` | **不适合** | 官方 beta；定位是豆包 App 同款对话/搜索能力；官方明确不能与自定义 Function Calling 混用 |
| D. 豆包工作 / 豆包 App | 消费端/企业端的“工作任务”模式 | **不适合生产接入** | 本地电脑/云电脑执行很强，但截至本轮检索没有面向第三方、可完整驱动其本地执行链的公开 API |
| E. 豆包开放平台 | `open.doubao.com` 的商店应用 OpenAPI | **不是执行 API** | 主要是会话/消息、应用身份与用户授权；示例接口是 `open-apis/agent/v1/sessions/{session_id}/messages`，不是本地工具执行协议 |

另有一个容易混淆的 `doubao-cli` / `doubao-browser-agent`：它们通过豆包登录态、浏览器 DOM 或本机 Worker 驱动豆包工作，属于第三方/非官方自动化，不是官方 API，不应作为 AgentWorkbench 的生产接入依据。

## 3. AgentWorkbench 现有的接入点

### 3.1 Provider 层

`ProviderSpec` 当前支持三类 `kind`：

- `openai_compatible`
- `openai`
- `anthropic`

`ark` 属于 `openai_compatible`，`build_model()` 统一构造 `OpenAIChatModel`。这意味着豆包模型可以使用现有 Chat Completions 工具调用链，不需要新增 SDK。

### 3.2 Adapter 层

`PydanticAIAdapter` 已经把以下事件接到 Runtime/UI：

- `text_delta`
- `tool_call`
- `tool_result`
- `completed`
- `failed` / `cancelled`

`runtime/agent_builder.py` 按 Session 权限装配工具：

- `read_file` / `list_files` / `search_files`
- `git_status`
- `run_command`（需 terminal 权限）
- `write_file` / `apply_patch`（需 write 权限）
- 协作工具（仅 active collaboration）

这意味着“豆包调用工具”与现有 DeepSeek 的工具链完全共用同一套权限与审计边界，不需要为豆包单独放开本地执行。

### 3.3 探针层

`probe_model()` 当前做三项检查：

1. 文本流：请求 `PONG`，确认有文本增量。
2. 工具调用：注册 `probe_echo`，确认模型发起调用且工具真实执行并返回 `ECHO:P0`。
3. 错误返回：使用不存在的 `model_id`，确认供应商返回结构化错误。

只有文本流和工具调用都通过，模型才应被标记为可用。这个门禁比“能返回一句话”更适合 Agent 场景。

## 4. 路线对比

| 路线 | 豆包的角色 | 工具执行位置 | 需要的凭证/ID | 改造量 | 结论 |
|---|---|---|---|---|---|
| A. Ark Chat API | 规划、工具选择、总结 | AgentWorkbench 本机 | `ARK_API_KEY` + Model ID / Endpoint ID | 小 | **首选** |
| A+. Ark Responses API | 规划 + 方舟内置工具 | 本机工具 + 方舟内置工具 | `ARK_API_KEY` + Model ID | 中 | 需要联网搜索/私域知识库/云 MCP 时再上 |
| B. Managed Agents | 官方 Agent 编排 + 执行 | 云沙箱，或企业自托管 Worker | API Key + Agent ID + Environment ID；Worker 另需 `MA_*` | 大 | 需要“豆包自己执行”时再做 |
| C. 豆包助手 API | 对话/搜索能力 | 方舟侧 | beta 资格 + API Key | 小 | 不能替代执行 Agent |
| D. 豆包工作/App | 黑盒任务执行 | 豆包本地/云电脑 | 账号登录态 | 不可正规接 | 不建议生产 |
| E. 豆包开放平台 | 会话/消息 | 豆包侧 | `user_access_token` + 应用审核 | 中 | 不是执行层 |

## 5. 推荐路线 A：Ark Chat API + 本地执行

### 5.1 角色边界

- 豆包模型：理解任务、决定是否调用工具、生成工具参数、根据工具结果继续推理、给出最终答复。
- AgentWorkbench：提供工具 schema、执行真实文件/命令、做权限判断、记录事件与审计、负责取消/恢复/预算。
- 本地文件不会因为“模型在云端”而自动上传；只有工具参数和工具结果会进入模型请求。这一点与现有 DeepSeek 路线一致。

### 5.2 最小配置

1. 在火山方舟控制台开通目标模型，创建 API Key。
2. 在 AgentWorkbench 的模型管理中选择“火山方舟 Ark”。
3. Base URL 使用 `https://ark.cn-beijing.volces.com/api/v3`。
4. `model_id` 填控制台给出的 Model ID；如果账号使用推理接入点，则填 `ep-...`。不要凭模型展示名猜 ID。
5. API Key 走现有模型管理的凭证存储，不写进代码、配置文件或 Git；轮换和删除也在模型管理里完成。
6. 按模型卡设置 `context_limit`、`max_output`、`timeout_s`。
7. 思考开关建议放在 `params.extra_body`：
   - `{"thinking": {"type": "enabled"}}`
   - 或 `{"thinking": {"type": "disabled"}}`

不要把 Ark 的 `thinking` 对象直接塞进 Pydantic AI 的统一 `thinking` 字段：`OpenAIChatModel` 会把它翻译成 `reasoning_effort`，而方舟 Chat API 期望的是 `thinking: {"type": ...}`。这是当前接入最容易踩的一个参数差异。

### 5.3 建议的代码改动（很小）

- 把 `ark` 的展示名改成“豆包 / 火山方舟 Ark”，并在 notes 中写清 Model ID 与 Endpoint ID 的区别。
- 增加模型预设，不把某个模型 ID 写死为唯一选项。候选（以控制台实际可见为准）：
  - `doubao-seed-2-1-pro-260628`
  - `doubao-seed-2-1-pro-260915`
  - `doubao-seed-evolving-latest-version`
- 模型管理页增加“豆包”标识和探针状态；探针不通过时不允许把该模型用于正式 Session。
- 不需要改 `PydanticAIAdapter`、`agent_builder`、数据库或会话状态机。

### 5.4 验收清单

必须用真实 Key、真实模型、真实工作区完成：

1. 文本流：模型返回可显示的增量，不是一次性整段。
2. 工具调用：模型调用 `read_file` 读取一个真实文件，再调用 `write_file` 写出一个带随机 token 的文件。
3. 命令执行：模型调用 `run_command` 执行一个无副作用命令（如 `echo` 或读取版本），确认 `exit_code`、stdout、stderr 进入事件。
4. 权限边界：关闭 write/terminal 后，模型不能写文件或执行命令；拒绝路径要能在 UI 看到。
5. 取消与恢复：运行中取消，Session 不产生“已完成”假象；重启后能恢复会话，不自动重放已完成的副作用。
6. 双会话：同一进程内豆包会话与现有 DeepSeek 会话并行，工作区与事件不串话。
7. 错误映射：401/402/404/429/超时都能显示为可理解的错误，不把供应商错误吞成空回复。
8. 用量：至少记录 input/output tokens、请求数、工具调用数；如果 Ark 返回 reasoning/cached tokens，能保留原始 usage。

### 5.5 适用边界

- 只需要“豆包思考 + 本地工具执行”的时候，A 足够。
- Chat API 不支持方舟内置的联网搜索、图像处理、私域知识库搜索和云部署 MCP；这些能力需要 Responses API。
- 如果后续需要内置工具，建议新增 `kind="openai_responses"` 的 Provider 分支，使用 `OpenAIResponsesModel`，而不是在 Chat API 上硬塞。
- Agent/Coding 场景官方更推荐 Responses API；但当前 AgentWorkbench 的现有链路是 Chat Completions，先跑通 A 再迁移 A+ 更稳。

## 6. 路线 B：Managed Agents 作为官方执行运行时

只有在明确需要以下能力时，才建议启动 B：

- 豆包/方舟自己拥有 Agent 循环和 Session 生命周期；
- 需要方舟云沙箱执行命令和文件操作；
- 需要企业自托管 Worker，把 `bash/read/write/edit/glob/grep` 放到企业自己的机器；
- 需要方舟侧 MCP、Web、多模态工具；
- 需要跨 Session 的 Memory Store、多 Agent 协作。

### 6.1 B 不是一个模式，而是三个子模式

| 子模式 | 谁执行工具 | 能否访问本机文件 | 适用场景 | 代价 |
|---|---|---|---|---|
| B1. 云环境 + 内置工具 | 方舟云沙箱 | 否 | 云端调研、代码执行、文件处理，不依赖本机 | 最低；但本地文件不可见 |
| B2. 自托管 Worker + 内置工具 | 企业 Worker 执行 `bash/read/write/edit/glob/grep` | 是 | 要让方舟 Agent 原生使用六个基础工具 | 高；要部署 Worker、处理租约/幂等/沙箱/网络 |
| B3. 云环境 + 自定义工具 | AgentWorkbench 业务侧执行 | 是（由业务侧决定） | 保留 AgentWorkbench 现有工具、权限和审计 | 中高；要新增事件桥和工具 schema 映射 |

**对 AgentWorkbench 来说，B3 通常比 B2 更合适。** 原因不是 B2 不官方，而是 B2 会把 `bash/read/write` 的所有权交给方舟 Worker，AgentWorkbench 现有的 `tool_policy`、`SideEffectManager`、权限提升和审计链会被绕开；B3 则是“方舟负责 Agent 循环，AgentWorkbench 仍然是工具执行与权限主体”。

### 6.2 B3 的最小事件闭环

1. 创建 Agent：
   - `model.id` 用豆包模型；
   - `tools` 里显式配置 `agent_toolset_20260916` 并设 `default_config.enabled=false`，避免未配置时回退到“全部内置工具 + always_allow”；
   - 再添加 `type: "custom"` 的工具，`name/description/input_schema` 对应 AgentWorkbench 的 `run_command`、`write_file`、`read_file` 等。
2. 创建云 Environment（B3 不需要自托管 Worker）。
3. 创建 Session，绑定 Agent 与 Environment。
4. 先建立 `GET /sessions/{id}/events/stream`，等到 `: ready`，再发送 `user.message`。
5. 收到 `agent.custom_tool_use` 后，用 `custom_tool_use_id` 关联到本地工具调用；执行前过 `tool_policy` 和 Session 权限；执行结果通过 `user.custom_tool_result` 回传。
6. 收到 `session.status_idle` 且 `stop_reason.type=requires_action` 时，处理所有阻塞事件；收到 `stop_reason.type=end_turn` 才结束本轮。
7. 断线重连时，先按 `last_event_id` 补事件，再重新订阅；不能只依赖 SSE，因为它只推送连接建立后的事件。

这条闭环的关键是：**方舟只负责“决定调用什么工具”，AgentWorkbench 负责“是否允许、怎么执行、执行结果是什么”。** 这比 B2 更符合现有产品的安全边界。

### 6.3 与 AgentWorkbench 的代码映射

需要新增 `ArkAgentsAdapter`，实现 `AgentAdapter` 五方法：

- `send_message` → `POST /sessions/{id}/events`，发 `user.message`；
- `wait_for_completion` → 订阅 SSE，直到 `end_turn` / 失败 / 取消；
- `get_output` → 聚合 `agent.message` 文本；
- `get_status` → 映射 `idle/running/terminated/failed`；
- `cancel` → 终止/归档 Session。

落点不止一个文件：

- `adapters/registry.py`：新增 `ark_agents` 路线；`available` 先设为 `False`，配置齐全后再打开。
- `application/service.py`：`create_agent()` 和 `create_session()` 的 adapter 白名单加入 `ark_agents`；`ensure_ark_agents_model()` 建一条 bookkeeping 模型行（类似 Codex/Web 的占位模型），真正的 Agent/Environment 参数放 `session_overrides` 或 `model_config.capabilities`。
- `runtime/session_worker.py`：`ark_agents` 不做本地 `conversation` 加载（历史在方舟 Session）；`on_adapter_event` 新增 `remote_tool_call`、`remote_tool_result`、`requires_action`、`session_status`，不能直接复用现有 `_on_tool_call` 的本地语义。
- `runtime/side_effects.py`：B3 的本地副作用仍要走 `SideEffectManager`，幂等键从 `turn_id + tool_name` 扩展到 `ark_session_id + custom_tool_use_id`。
- `providers/probe.py`：现有 `probe_model` 只测 Chat 模型；新增 `probe_managed_agent`，创建临时 Agent/Environment/Session，验证一条自定义工具调用闭环后归档，不能把“能建 Session”当作可用。
- UI：`AGENT_ROUTES` 加“豆包托管 Agent”卡片；Agent 配置页加 Agent ID / Environment ID；Session 页显示 `MANAGED` 状态、远端 Session ID、审批按钮。

需要持久化的字段：

- `ark_agent_id`
- `ark_agent_version`（Agent 版本在 Session 创建时冻结）
- `ark_environment_id`
- `ark_session_id`
- `ark_last_event_id`
- `ark_pending_tool_calls`（或单独的 ledger 表）

### 6.4 状态机与恢复

本地 `Turn` 不能简单对应“一次 HTTP 请求”。建议：

- `user.message` 发出 → `TurnStatus.RUNNING`
- `requires_action` → `TurnStatus.WAITING_APPROVAL`（新增）
- 所有阻塞事件回传 → 回到 `RUNNING`
- `end_turn` → `COMPLETED`
- `terminated/failed` → `FAILED`
- 用户取消 → 先发远端终止/归档，再落本地 `CANCELLED`

恢复规则：

- SSE 断开但远端 Session 还在跑：按 `last_event_id` 补事件，再重连；不要重新发送 `user.message`。
- 进程重启时远端 Session 仍 `running`：标记为“待接管”，先查事件，不自动重放用户消息。
- 工具已执行、结果未回传：标记 `uncertain`，不要自动重试有副作用的工具；由业务侧核对。
- 远端 Session 已 `idle` 但本地 Turn 仍 `RUNNING`：以事件流为准修复本地状态，不能凭本地状态猜完成。

### 6.5 关键限制

- 自托管只迁六个工具；MCP、Web、多模态仍在方舟侧执行，不受企业 Sandbox 网络策略约束。
- 自托管 Session 不支持 `resources` 挂载 Files、Memory Store、TOS；依赖、环境变量、网络、产物存储由企业自己管理。
- SSE 只推送连接建立后的事件，不回放历史；必须先建流再发消息。
- `always_ask` 会暂停 Session，需要业务侧回传 `user.tool_confirmation`。
- Agent 版本在 Session 创建时冻结；更新 Agent 不影响已创建 Session。
- Worker 租约默认 TTL 300 秒，过期有 60 秒宽限期；被停止的 Work 不自动转给其他 Worker。
- Managed Agents 的费用不只是 token：云沙箱、工具调用可能单独计费，按控制台账单为准。
- 这是 3–4 周级别的工程（B3 最小闭环），不是“填个 Key”的接入；B2 还要再加 Worker 部署与安全加固。

### 6.6 Go / No-Go

**Go B3 的条件：**

- 明确需要方舟托管 Agent 循环、Session 生命周期或云沙箱；
- 能接受远端 Session 作为新的一等状态，不再把本地 `Turn` 当成唯一执行记录；
- 愿意为 `requires_action`、审批、幂等、补事件和恢复写完整的测试；
- 能接受 AgentWorkbench 从“执行运行时”变成“托管 Agent 的客户端 + 工具执行器”。

**No-Go 的条件：**

- 只是想让豆包模型调用本地 `read/write/run_command`；
- 不愿改 `adapter_type` 白名单、Session 状态机和 UI；
- 需要严格离线/本地数据闭环，不能接受 Session 事件经过方舟控制面。

如果命中 No-Go，回到 A。

## 7. 不建议的路线

### 7.1 豆包助手 API

它是官方的，但定位是“豆包 App 同款对话/搜索能力”，功能只有 `chat/deep_chat/ai_search/reasoning_search`，且官方说明不能与自定义 Function Calling、联网内容插件、私域知识库、MCP 等混用。它不能承担 AgentWorkbench 的本地工具执行循环。

### 7.2 豆包工作 / 豆包 App 的第三方自动化

`doubao-cli`、`doubao-browser-agent` 这类项目可以做出演示，但依赖豆包账号登录态、内部协议或浏览器 DOM，存在：

- 服务条款与账号安全风险；
- 验证码、风控、界面改版导致的不可用；
- 没有官方 SLA、审计和权限模型；
- 无法保证工具调用的幂等与恢复。

可以作为实验室原型，不能作为 AgentWorkbench 的生产接入层。

### 7.3 豆包开放平台

`open.doubao.com` 的 OpenAPI 目前主要是商店应用、会话和消息层，权限以 `user_access_token` 为主；它解决的是“读/写豆包会话”，不是“让第三方在本地执行 bash/文件工具”。不要把它误当成 Managed Agents 或本地 Agent Runtime。

## 8. 最终建议

**先做 A，暂不做 B。**

- A 能最大化复用 AgentWorkbench 已有的 Provider、Adapter、工具权限、事件审计和 R6 会话恢复语义。
- A 的产品表述应准确：豆包是“规划与工具调用模型”，不是“本地执行器”；本地执行仍由 AgentWorkbench 完成。
- 如果业务目标变成“豆包官方 Agent 在云沙箱/企业 Worker 里自己执行”，再单独立项 B，按新运行时设计，不要把它伪装成 Provider 配置。
- 真要上 B，优先 B3（云环境 + 自定义工具），而不是 B2（自托管 Worker）；B3 才能继续用 AgentWorkbench 的权限、工具和审计边界。
- C/D/E 只保留为能力对照，不作为生产路线。

需要先确认的一个问题：目标是“豆包作为大脑，工具在 AgentWorkbench 执行”，还是“豆包官方 Agent 自己执行，AgentWorkbench 只做客户端/审批”？前者选 A，后者选 B。

## 9. 参考

- AgentWorkbench 本地证据：`docs/P0-VERIFICATION.md`、`src/agent_workbench/providers/specs.py`、`src/agent_workbench/providers/factory.py`、`src/agent_workbench/providers/probe.py`、`src/agent_workbench/adapters/pydantic_ai.py`、`src/agent_workbench/runtime/agent_builder.py`
- 方舟 Chat API / Responses API 迁移：https://ark.volcengine.com/region:cn-beijing/docs/responses-api-migration
- 方舟 Function Calling：https://www.volcengine.com/docs/82379/2123228?lang=zh
- 方舟工具概述：https://ark.volcengine.com/region:cn-beijing/docs/tools-overview
- Managed Agents 快速入门：https://ark.volcengine.com/region:cn-beijing/docs/quick-start-code
- Managed Agents Tools：https://docs.volcengine.com/docs/ark/tools?lang=zh
- 自托管环境：https://ark.volcengine.com/region:cn-beijing/docs/configure-self-hosted-environment
- 自托管安全说明：https://console.volcengine.com/ark/region:cn-beijing/docs/self-hosted-environment-security
- 豆包助手 API：https://www.volcengine.com/docs/82379/1978533?lang=zh
- 豆包工作任务须知：https://www.doubao.com/legal/DoubaoAgentModeNotice
- 豆包开放平台商店应用：https://open.doubao.com/document/store-app-development
- 豆包开放平台权限：https://open.doubao.com/document/store-app-development/development-configuration/request-and-manage-api-permissions
