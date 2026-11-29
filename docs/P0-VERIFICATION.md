# P0 技术可行性验证报告

- 日期：2026-11-29
- 结论：**通过（API Agent 主链路）**；Web Agent 仅通过机制验证，平台兼容性未验证。
- 证据：`artifacts/p0/p0-verification.json`、`artifacts/p0/web_playwright_feasibility.json`
- 复现命令：`G:\AgentWorkbench\.venv\Scripts\python.exe scripts\p0_verify.py --live --web`

## 1. 环境与版本

| 组件 | 实测版本 |
|---|---|
| Python | 3.12.16 |
| pydantic-ai-slim | 2.77.0 |
| pydantic-ai-harness | 0.77.0 |
| pydantic | 2.14.4 |
| PySide6 | 6.12.0 |
| qasync | 0.28.0 |
| aiosqlite | 0.22.1 |
| httpx | 0.29.0 |
| openai | 3.60.0 |
| anthropic | 2.14.0 |
| pytest / pytest-asyncio | 9.2.0 / 1.5.0 |

锁定文件：`requirements.lock`（V1.0，不含 Playwright）；`requirements-web-p0.lock`（仅 Web P0）。

## 2. 官方能力结论

- `FileSystem` 可直接复用：`read_file`、`write_file`、`edit_file`、`list_files`、`search_files`。
- `Shell.run_command` 在 Windows 上被官方移除（内部依赖 POSIX `sh`）；改用官方 `WindowsWorkspace.run(..., shell=True)`。
- `Coder` 不进入 V1.0 基座：捆绑 `delegate_task/SubAgents`，工具契约与本产品不一致。
- `TieredCompaction` / `ClearToolResults` / `SummarizingCompaction` 可复用；摘要可能丢失早期细节。
- `Memory(SqliteMemoryStore)` 可复用，按 `session:{id}` 隔离，默认关闭。
- `SqliteConversationStore` 可复用，必须显式传 `conversation_id`，否则会生成随机 ID。
- `ModelRouter` 存在，但产品采用用户显式绑定，不引入自动路由。

## 3. 真实模型验证

### DeepSeek

- 非流式：HTTP 200，返回 `PONG`。
- 流式：13 个分片，文本 `1, 2, 3, 4, 5`。
- 工具调用：返回合法 `tool_calls`，`get_weather` 参数 `{"city": "Beijing"}`。
- 有 usage，含 reasoning tokens。

### 火山方舟 Ark

- 非流式：HTTP 200，返回 `PONG`。
- 流式：13 个分片。
- 工具调用：返回合法 `tool_calls`。
- 端点：`https://ark.cn-beijing.volces.com/api/v3`；`model_id` 为推理接入点 `ep-...`。

### OpenAI / Anthropic 原生

- 适配器与构造路径已通过单元测试；本机无可用原生 Key，**真实成功调用未验证**。
- 不在 P0 结论中把它们标为“已验证”。

## 4. 运行时链路（新 Adapter 架构）

命令：`.p0tmp/smoke_runtime.py`（真实 DeepSeek）。

结果：

- 3 次模型请求、4 次工具调用（`list_files`、`read_file`、`write_file`、`run_command`）。
- `out.txt` 写入 `DONE-TOKEN-RUNTIME-55`；`run_command` 返回 `exit_code=0`，stdout 匹配。
- usage：input 5,175 / output 253 / requests 3 / tool_calls 4 / cost 0.000813208。
- 通过 `PydanticAIAdapter` 统一事件（`text_delta`、`tool_call`、`tool_result`、`completed`）驱动 UI 与审计。

## 5. 双会话与 Qt

- 同一进程并发 DeepSeek 会话 A 与 Ark 会话 B，各读不同工作区标记：`ALPHA-417` / `BETA-938`，4.15s 完成，无串话。
- qasync + PySide6 双会话流式：55.87s 内 Qt 100ms 定时器触发 509 次，两个标签均收到增量与最终结果。
- 取消：第 3 个文本增量后取消，流停止，未产生最终回复。
- 真实 UI 冒烟：输入 `Reply with exactly: UI-STREAM-OK`，qasync 下聊天区收到 `UI-STREAM-OK`，发送按钮恢复、停止按钮禁用。

## 6. 协作拓扑

命令：`.p0tmp/smoke_collab.py`（两个真实 DeepSeek 会话，relay 双向，max_deliveries=4）。

结果：

- 自动投递 4 次，全部 `completed`；总 turn 5 次；协作因预算 `达到最大投递轮数` 结束。
- 无人工唤醒，无重复投递；每条投递唯一键 `(collaboration_id, source_turn_id, recipient_session_id)`。
- 协作成员与有向边由 `collaboration_members` / `collaboration_edges` 持久化；relay 模式不注册 `send_message` 工具，避免重复发送。

## 7. Web Agent 机制验证

命令：`scripts/p0_web_feasibility.py`（本地模拟聊天页，Chromium headless）。

结果：

- MutationObserver 事件 21 次；检测到“用户消息 → 停止按钮出现 → 文本增长 → 停止按钮消失/复制可用”的多信号完成状态。
- 完成检测延迟约 1,031 ms；页面 reload 后重新绑定观察器成功；错误提示状态可识别。
- `scripts/p0_web_adapter.py` 用同一 fixture 验证 `WebPlaywrightAdapter` 五方法：`send_message` → `wait_for_completion` → `get_output` 两次均得到完整文本，`get_status=completed`；reload 后 `rebind()` 继续工作。证据：`artifacts/p0/web_adapter_contract.json`。
- **限制**：未登录 ChatGPT/Claude，未验证真实平台 DOM、账号资格、服务条款、验证码/风控。不得据此宣称 Web Agent 可用。

## 8. 官方 Conversation / Memory / Compaction

- `SqliteConversationStore`：第一轮写入 `ORBIT-42`，新 Agent 用同一 `conversation_id` 加载后正确回答；另一会话返回 `UNKNOWN`。
- `Memory`：写入“deployment window is Thursday 21:00 UTC”，同 namespace 可检索；不同 namespace 返回 `UNKNOWN`。
- `SummarizingCompaction(max_tokens=250, keep_messages=1)`：真实多轮触发，消息数 4→3，历史被摘要替换；早期 secret 丢失。产品接受“压缩后细节可能丢失，但原始审计仍在 DB”的语义。
- `TieredCompaction(target_tokens=900)` 曾因保留消息地板高于目标无法达标并告警；配置需按模型窗口调优。

## 9. 未通过 / 未验证

- OpenAI 原生、Anthropic 原生真实调用（缺 Key）。
- Web Agent 对 ChatGPT/Claude 的实际兼容性、账号权限、服务条款。
- 20 次自动接力的完整验收（当前真实跑到 4 次；20 次需单独跑）。
- 网络断开、应用重启、3 分钟空闲唤醒的真实故障注入。
- PyInstaller/Inno Setup 打包与干净 Win11 安装。
- 独立后台 Runtime 进程（V1.0 明确不实现）。

## 10. 门禁结论

- P0 API Agent 主链路：**通过**，可进入 P1/P2 开发。
- Web Agent：**机制通过、产品未通过**，保持 V1.1 独立 P0，不阻塞 V1.0。
- 所有 Mock 仅用于单元测试，未作为端到端验收依据。
