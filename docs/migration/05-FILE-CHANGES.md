# 05 · 文件变更记录

> 每次提交前更新。`新增`/`修改`/`删除`；路径相对仓库根。

## S0（2026-12-01）

| 类型 | 路径 | 说明 |
|---|---|---|
| 修改 | `.gitignore` | 新增 `.tools/`（Flutter SDK 不入库） |
| 新增 | `docs/migration/00-PLAN.md` | 迁移总纲 |
| 新增 | `docs/migration/01-FEATURE-INVENTORY.md` | 原有功能清单（22 后端 + 68 前端 + 8 日志） |
| 新增 | `docs/migration/02-PROGRESS.md` | 开发进度 |
| 新增 | `docs/migration/03-ADR.md` | 架构决策 10 条 |
| 新增 | `docs/migration/04-API-CHANGES.md` | REST/WS 契约 |
| 新增 | `docs/migration/05-FILE-CHANGES.md` | 本文件 |
| 新增 | `docs/migration/06-ISSUES.md` | 问题修复记录 |
| 新增 | `docs/migration/07-TEST-ACCEPTANCE.md` | 测试与验收 |
| 新增 | `docs/migration/08-ROLLBACK.md` | 回滚记录 |
| 新增 | `docs/migration/MIGRATION-STATE.md` | 主 Agent 工作状态文档 |

仓库外（不入库）：`.tools/flutter`（Flutter SDK 3.50.1，3.3GB）、`.snapshots/pre-flutter-migration.bundle`（备份）。

## S1（2026-12-01）

| 类型 | 路径 | 说明 |
|---|---|---|
| 新增 | `src/agent_workbench/api/__init__.py` | 包入口（懒加载） |
| 新增 | `src/agent_workbench/api/server.py` | 后端进程入口与生命周期 |
| 新增 | `src/agent_workbench/api/app.py` | FastAPI 应用工厂、中间件、异常映射 |
| 新增 | `src/agent_workbench/api/state.py` | 运行时状态与 trace 索引 |
| 新增 | `src/agent_workbench/api/events.py` | EventBus→WebSocket 扇出 |
| 新增 | `src/agent_workbench/api/logging_setup.py` | 七类 JSONL 日志 + 关联 ID |
| 新增 | `src/agent_workbench/api/perf.py` | ctypes 性能采样 |
| 新增 | `src/agent_workbench/api/security.py` | Bearer token |
| 新增 | `src/agent_workbench/api/serializers.py` | dataclass/Row/Enum → JSON |
| 新增 | `src/agent_workbench/api/schemas.py` | 请求模型 |
| 新增 | `src/agent_workbench/api/deps.py` | 依赖注入 |
| 新增 | `src/agent_workbench/api/routers/*.py`（11 个） | 分域路由 |
| 新增 | `src/agent_workbench/server.py` | `python -m agent_workbench.server` 别名 |
| 修改 | `src/agent_workbench/runtime/events.py` | 新增 `set_trace_provider`（不改事件语义） |
| 新增 | `scripts/acceptance_api_s1.py` | S1 真实验收脚本 |

## 约定

- `src/agent_workbench/ui/` 在 S1–S6 期间**不删除**（r11），仅在 S7 验收后移除。
- `frontend/`（Flutter）整体入库，`frontend/build/`、`.dart_tool/` 由 `.gitignore` 排除（S2 补充规则）。
- 生成的日志目录 `logs/` 不入库（S1 补充 `.gitignore`）。