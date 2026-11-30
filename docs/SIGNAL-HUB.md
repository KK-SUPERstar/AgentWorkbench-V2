# 协作临时信号站

## 定位

`runtime/signal_hub.py` 是协作控制面的**状态投影**，不是第二条消息总线。

- 消息仍然只走 `DurableMessageBus` → SQLite `deliveries` → asyncio 唤醒。
- 信号站只保存每个协作成员的最近一次可观察状态：会话状态、Turn 状态、最近事件、待处理投递数。
- 不存储消息正文，不调用模型，不唤醒 Worker，不引入 A2A / MCP / WebSocket。
- 内存态；应用退出即销毁。重启时从 `status in (running, paused)` 的协作重建。

## 生命周期

`RuntimeManager` 持有 `CollaborationSignalHub`：

- `RuntimeManager.__init__` 构造 hub。hub 在构造时订阅 `EventBus`，保证它的监听顺序早于 UI bridge，UI 在同一事件里读到已更新的快照。
- `RuntimeManager.start()`：恢复活动协作快照。
- `start_collaboration()`：写入成员/边后先 `open(collab)`，再投递初始任务，避免漏掉初始 `queued` 事件。
- `pause/resume`：同步 `paused/running`，UI 在 paused 时把仍处于 running/tool 的成员显示为“已暂停”。
- `stop/finish`、达到最大投递轮数：`close(collaboration_id)`。
- `shutdown()`：`stop()`，取消 EventBus 订阅并清空快照。

## 可见范围

`snapshot(viewer_session_id, target_session_id=None)`：

- 仅同一协作成员可见。
- 默认读取 `collaboration_edges` 的**出边和入边**相邻成员；旧协作没有边时回退到同协作其他成员。
- 指定 `target_session_id` 但不在可见范围时返回空列表，`get_peer_status` 转成 `denied`。
- `signal_for_session()` 供拓扑节点读取某成员自身快照，不做 viewer 授权裁剪。

## 状态语义

`PeerSignal.to_dict()` 输出：

`collaboration_id / session_id / name / status / turn_id / turn_status /`
`last_event_kind / last_event_at / last_event_age_s / pending_deliveries /`
`last_delivery_status / stale`

UI 映射：

| 条件 | 文案 |
|---|---|
| `session_status=running` | 正在生成 |
| `session_status=tool` | 正在执行工具 |
| `session_status=queued` | 排队中 |
| `idle` + `turn_status=completed` | 已完成 |
| `paused / failed` | 已暂停 / 失败 |
| `running/tool` 超过 `SIGNAL_STALE_AFTER_S=20s` 无新事件 | 状态未知 |

`assistant_delta`、`tool_call`、`tool_result` 只刷新活跃度和工具状态，不创建模型 Turn，也不产生持久投递。

## Agent 工具

`tools/collaboration_tools.py::get_peer_status`：

- 只在 `mode=active` 且当前协作 `running` 时注册。
- 只读快照；不等待、不轮询、不唤醒对方。
- 返回 `{"status":"success","peers":[...]}`；越权目标返回 `denied`；无协作或通道未就绪返回 `error`。
- `relay` 模式不注册该工具，避免与自动转发混淆。

## UI

同一份快照被三处消费：

- 工作台聊天头部 `PeerStatusPill`：单对端显示 `名称 · 状态`；多对端显示汇总。
- 独立 Agent 窗口头部同一 Pill；跨 session 的 peer 事件只刷新状态，不碰聊天内容。
- 拓扑画布 `AgentNode.set_signal()`：状态点使用原始 `status_key`，不再用本地化文本匹配；Tooltip 显示最后更新时间和待处理投递数。

`PEER_SIGNAL_EVENTS` 包含 `session_status / turn_started / turn_finished / delivery / collaboration / tool_call / tool_result`。

## 验证

```powershell
cd G:\AgentWorkbench
.\.venv\Scripts\python.exe -m pytest -q tests\test_signal_hub.py
.\.venv\Scripts\python.exe -m pytest -q
```

当前覆盖：

- 有向边邻居可见、跨邻居不可见、指定越权目标 `denied`。
- `turn_started / tool_call / turn_finished` 状态推进。
- `paused` 遮罩、`resumed` 归一化。
- `close` 后不可见、惰性 fallback 不重新打开已关闭协作。
- 20 秒 stale 判定。
- `get_peer_status` 成功/拒绝路径。

真实桌面 UI 截图与快照 JSON 位于 `artifacts/acceptance/signal_hub/`。
