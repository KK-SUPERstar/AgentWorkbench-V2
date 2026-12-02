# AgentWorkbench 后端契约（Contract）

> 单一事实来源：REST API、WebSocket 事件、数据结构、状态机。
> 前端（Flutter / Web）适配以本目录为准；与代码冲突时先修代码再修文档。
> 最后核对：2026-12-02，HEAD `task/backend-completion-20261202-HHMMSS`。

## 文档索引

| 文档 | 内容 |
|---|---|
| [state-machines.md](state-machines.md) | 会话 / 轮次 / 投递 / 统一消息 / 协作状态机与合法迁移 |
| [ws-events.md](ws-events.md) | WebSocket `/events` 协议：帧格式、事件注册表、过滤、关闭码 |
| [rest-api.md](rest-api.md) | REST 约定、鉴权、变更面接口与真实请求响应样例 |
| [lifecycle.md](lifecycle.md) | 进程生命周期：所有权、关闭权限、graceful drain、孤儿清理 |
| [changelog.md](changelog.md) | 字段级变更记录：新增 / 修改 / 废弃 + 前端适配要求 + 测试证据 |

## 约定

- 时间字段一律 ISO-8601 本地时区字符串（`occurred_at` / `ts`），前端按字符串展示。
- 事件负载 `data` 为 JSON 对象；`event_id` 幂等去重，`seq` 断线回归检测。
- REST 错误统一 `{"detail": "..."}`（FastAPI 口径）；业务错误走 WS `turn_error` 事件。
- 密钥永不出现在任何响应、日志、事件中（`utils/redact` 兜底）。
