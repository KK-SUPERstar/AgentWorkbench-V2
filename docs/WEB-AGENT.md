# AgentWorkbench — Web Agent 接入说明（P9）

- 状态：已接入 Runtime，真实端到端通过
- 记录日期：2026-11-30
- 平台预设：Open WebUI（`http://127.0.0.1:8080`）
- 定位：把"网页里已登录的对话"当成普通 Agent，与 API / Native / A2A 四条路线并存

## 1. 结论

Web Agent 不再是独立脚本：它在 GUI 里有账号入口，在新建会话里可选，走同一套 Runtime、消息、权限、Task、Supervisor 与协作总线。核心没有重构，新增的是 `AgentAdapter` 的第三个实现。

真实链路：

```
GUI 新建会话（Web Agent + 账号 + 工作目录）
        │
SessionWorker → WebAgentAdapter
        │  WebBrowserPool 取账号的 persistent context → 新 page
        ▼
Open WebUI 页面（用户手动登录的 profile）
        │  输入 #chat-input，等 .markdown-prose 正文稳定
        ▼
网页模型输出工具 JSON → WebToolLoop → LocalMCPClient
        │  AW_MCP_PERMS 按会话权限过滤
        ▼
mcp_server 读写工作区 / 跑命令
        │  结果回填网页，继续下一轮
        ▼
Runtime 事件（text_delta / tool_call / tool_result / completed）
```

## 2. 账号 = 独立浏览器目录

- 清单：`%LOCALAPPDATA%\AgentWorkbench\web_accounts.json`。
- 每个账号一个 Chromium persistent profile，默认 `%LOCALAPPDATA%\AgentWorkbench\web_profiles\<id>`，也可显式指定已有目录。
- 账号 id 由名称 slug 化；纯 ASCII 直接用（`owui_admin`），含中文时追加 6 位哈希，避免"管理员/测试账号"撞成同一个 id。
- 同一目录不能被两个 Chromium 同时打开：`WebBrowserPool` 按账号复用 context；`AppService.web_account_busy()` 在登录/检查前拦截。
- 删除账号只删记录，保留浏览器目录，便于同名或同目录找回。
- 登录/检查走独立子进程 `python -m agent_workbench.web_profile_cli login|check <account_id>`：Qt 线程不跑 Playwright，也不与 Runtime 的浏览器池共用 asyncio。

## 3. 浏览器池与适配器

- `adapters/web_browser.py`：`WebBrowserPool` 持有 `account_id → BrowserContext`，每个会话一个 page；`busy()` 判断账号是否被会话占用；`close_account` / `close_all` 负责释放。
- `adapters/web_agent.py`：`WebAgentAdapter` 实现 `AgentAdapter` 五方法。
  - 每轮：按 `web_sessions.json` 的 `conversation_url` 先 `goto`，再 `attach(page)`；
  - `WebToolLoop` 驱动"网页输出工具 JSON → 本地 MCP 执行 → 结果回填"；
  - 工具记录翻译成 Runtime 的 `tool_call` / `tool_result`，失败状态发 `error`；
  - `usage_dict` 返回轮次与工具次数，token 记 0、cost 为 None（网页不提供用量）。
- `adapters/web_playwright.py`：只认最后一条助手消息的 `.markdown-prose` 正文；正文非空且稳定 1.8s（页面状态 done 时 0.6s）才算完成。**不能用"停止按钮消失"判断完成**：该版本生成结束后按钮仍常驻。
- 权限：`mcp_server` 新增 `AW_MCP_PERMS`，`LocalMCPClient(permissions=session.permissions)` 按会话过滤工具清单；只读会话看不到写文件/跑命令。

## 4. 会话恢复

- `web_sessions.json`：`session_id → {account_id, conversation_url}`。
- 每轮成功后把 `page.url` 写回；重启后同一会话先打开该 URL，再继续输入。
- 不在本地复制网页消息：网页侧历史是唯一上下文，本地只存绑定关系与工具审计。
- 删除会话时清理绑定；账号删除不影响已存在会话的记录，但该会话下一轮会因账号不存在而失败。

## 5. GUI

- 主窗口工具栏「Web 账号」→ `WebAccountDialog`：
  - 表格：账号 / 平台·地址 / 状态（未检查、检查中、已登录、未登录）；
  - 新增账号：平台（Open WebUI）、名称、地址、浏览器目录（新建或复用 `web_profiles` 下已有目录）；
  - 打开登录窗口（可见 Chromium）、检查登录（无头子进程，异步读 JSON）、移除账号。
- 新建会话：Agent 类型选「Web Agent」→ 出现「Web 账号」下拉与「管理…」；模型锁定 `Web（浏览器账号）`；工作目录必填（本地工具只在此目录内执行）。

## 6. 真实证据

`scripts/web_agent_e2e.py --timeout 180` → `artifacts/acceptance/web_agent_e2e.json`，`ok=true`：

| 阶段 | 结果 | 耗时 |
|---|---|---|
| remember | 网页回复「已记住」 | 21.9s |
| tool | `search_knowledge_files` 幻觉调用记 `error` → `read_file` 成功，回复「第一行的一级标题是「计算器项目」」 | 44.0s |
| restore | 关闭并重建 `AppService` 后同一会话回答「你让我记住的数字是 731。」 | 15.2s |
| isolated | 未登录账号会话失败，系统消息指明跳转到 `/auth` | 30.6s |

- 会话：`sess_a311c95d85a87bf4`，`http://127.0.0.1:8080/c/43c643d7-418e-4965-9970-c7aedf386a81`。
- 隔离账号：`sess_85c9f38f92221fff`。
- GUI：`artifacts/acceptance/web_gui_main.png`（工具栏入口）、`web_gui_accounts.png`（账号表）、`web_gui_new_account.png`（复用已有浏览器目录）、`web_gui_new_session.png`（Web Agent + 账号 + 模型锁定）。
- 单测：`69 passed`（含 `tests/test_web_accounts.py` 9 项）；`compileall src` 通过。

`scripts/web_agent_platform.py --timeout 120` → `artifacts/acceptance/web_agent_platform.json`，`ok=true`：

- 路由：`web_playwright` 可用，会话模型落在 `web-browser`；
- Task：Web 会话作为 owner/participant 写入 `task_sessions`；
- 普通回合：网页回复后会话回到 `idle`，Turn 正常落库；
- Supervisor：未登录账号失败后，监督记录 `turn_failed` 与 `session_failed` 两条告警。

注意：普通用户回合目前不会自动挂到 Task（只有协作回合带 `task_id`），因此 `task_turns=0`；Task 内的 Web 执行仍需通过协作或后续补“会话默认任务”绑定。

## 7. 边界与已知限制

- 仅 Open WebUI 预设；接其他网页需要新增选择器 profile，GUI 尚无选择器编辑器。
- 依赖网页 DOM；平台改版会导致输入/读取失败，需要更新 profile。
- 网页不提供 token 用量，预算只统计轮次与工具调用。
- 登录态由用户手动维护；程序不读取 Cookie/localStorage，不导出凭据。
- Web Agent 默认只读；写入/终端需在新建会话时勾选，并绑定工作目录。
- 尚未跑"Web Agent 作为协作收件方/发件方"的真实往返；路由与投递复用既有链路，但缺一条 Web→API 的交付证据。
- 平台服务条款需用户自行确认；ChatGPT / Claude 明确禁止此类自动化，不做适配。
