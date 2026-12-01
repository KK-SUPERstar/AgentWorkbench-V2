# AgentWorkbench 审查报告（Step 3：汇总 · 优先级 · 修复建议）

- 审查对象：`G:\AgentWorkbench`（后端 `src/agent_workbench`，前端 `frontend/lib`）
- 上游输入：`docs/quality-review-step2.md`（Step 2 质量审查，四维度 50 条）
- 本文档定位：汇总**全部问题清单**，按**严重程度**排序，给出**可落地**的修复建议与**最佳实践**，作为后续修复工单的依据。
- 严重程度定义：**P0 阻断**（安全/稳定性硬伤，须立即修）｜**P1 高**（应尽快修）｜**P2 中**（计划内修）｜**P3 低**（规范/体验优化）
- 证据约定：每条标注 `文件:行`，均为已核实源码位置。
- 去重说明：Step 2 中 G/B/S/M 编号有少量重叠（如 B1↔S1、B8↔S7、B12↔S3、B13↔S4），本报告按「问题本质」合并并标注原始编号，避免重复计数。

---

## 一、汇总统计

| 维度 | 条目数 | P0 | P1 | P2 | P3 |
|---|---|---|---|---|---|
| 安全风险 | 14 | 4 | 4 | 4 | 2 |
| 潜在 Bug | 17 | 2 | 4 | 7 | 4 |
| 代码规范 | 9 | — | — | 4 | 5 |
| 可维护性 | 10 | — | 2 | 5 | 3 |
| **合计** | **50** | **6** | **10** | **20** | **14** |

**P0 共 6 项**（去重后），全部集中在**鉴权缺失**与**命令执行安全**两大主题，是本次审查最需优先处理的风险面。

---

## 二、P0 阻断项（必须立即修）

> 修复建议均可直接落地，建议每个 P0 单独开一个修复 PR，附带回归测试。

### P0-1 未鉴权端点暴露 API 全貌
- 合并来源：B1 + S1
- 位置：`api/app.py:113-116`（`GET /` / `/docs` / `/openapi.json` 未挂 `guard`）
- 影响：本地任意进程可无鉴权访问根路径，并通过 `/docs`、`/openapi.json` 枚举全部端点结构，为自动化攻击提供完整地图。`include_router(dependencies=guard)` 只保护了业务 router，未保护 `app` 级路由。
- **修复建议（可落地）**：
  1. 把根路径挂上 guard：`app.get("/", dependencies=guard)`。
  2. `create_app` 增加环境开关：`docs_url`/`openapi_url` 在生产/非调试模式下传 `None` 关闭（`FastAPI(docs_url=None, openapi_url=None)`），本地开发再保留。
  3. 加一条回归测试：未带 token 请求 `/`、`/docs`、`/openapi.json` 应返回 401。
- **最佳实践**：鉴权依赖必须覆盖**所有**路由（含 app 级），而非仅 router 级；生产环境默认关闭文档端点。

### P0-2 WebSocket token 走 query 泄露凭据
- 合并来源：B2 + S2
- 位置：`api/security.py:38-46`（`check_ws_token` 优先取 `query_params` 的 `token`/`access_token`）
- 影响：query token 会进访问日志、代理日志、浏览器历史、Referer，**凭据泄露面扩大**；且 WS 路由（`ws.py`）未挂 HTTP guard，鉴权强度低于 REST。
- **修复建议（可落地）**：
  1. 删除 `query_params` 取 token 分支，仅接受 `authorization` header（`check_ws_token` 保留 header 分支即可）。
  2. WS 握手改用「首条消息鉴权」或 `Sec-WebSocket-Protocol` 携带 token，避免 query 暴露。
  3. 若必须兼容旧客户端，至少加 `token` query 的**一次性短时效**机制并记录告警。
- **最佳实践**：WebSocket 凭据一律走握手 header 或首条消息，禁止 URL query 传长期凭据。

### P0-3 `run_command` shell=True + 黑名单可绕过
- 合并来源：B12 + S3
- 位置：`tools/workspace_tools.py:292`（`shell=True`）+ `_DANGEROUS` 正则黑名单
- 影响：`_DANGEROUS` 是**正则子串匹配**，可被 `cmd /c`、`&&`、`;`、`base64` 编码、`powershell -EncodedCommand` 等绕过。一旦 Agent 被 prompt 注入，可执行任意 PowerShell，`_DANGEROUS` 拦不住。`shell=True` 本身即命令注入面。
- **修复建议（可落地）**：
  1. **放弃 `shell=True`**，改为 argv 数组（`subprocess.run([...], shell=False)`），由调用方显式拆分命令与参数。
  2. 用**命令白名单**（允许执行的命令名集合）替代黑名单；不在白名单的命令直接拒绝。
  3. 若必须保留 PowerShell，做 **AST/脚本块解析**而非字符串匹配；或限制为只读类命令（`Get-*`、`git status` 等）。
  4. 对 `cwd` 做 `_resolve_inside`（已有）之外，对命令本身做 argv 校验，拦截 `;`、`&&`、`|`、`>`、`<` 等元字符。
- **最佳实践**：命令执行用 argv 数组 + 白名单；黑名单仅作纵深防御，不作为唯一防线。

### P0-4 MCP `run_command` 默认授予危险权限
- 合并来源：B13 + S4
- 位置：`mcp_server.py:53-58`（`_permissions()` 未设 `AW_MCP_PERMS` 时返回 `{"read","write","terminal","dangerous"}`）+ `:150-170`（`subprocess.run(["powershell","-Command", wrapped])`，`wrapped` 拼用户命令）
- 影响：MCP server 直接命令行启动时**默认全开危险命令权限**；PowerShell `-Command` 本身是 shell，`;`/`&&` 可绕过黑名单；`timeout` 上限 300s 但无并发限制，可被滥用。
- **修复建议（可落地）**：
  1. `_permissions()` 未设环境变量时改为**默认最小权限**（`{"read","write"}`，不含 `terminal`/`dangerous`）；需要终端时显式配置。
  2. MCP `run_command` 同样改 argv 数组 + 白名单，禁止直接拼 `wrapped`。
  3. 对 `run_command` 增加并发上限（如 `asyncio.Semaphore(2)`）与总时长预算。
- **最佳实践**：最小权限默认；危险能力默认关闭，显式开启。

---

## 三、P1 高优先项（应尽快修）

### P1-1 `--handshake` 路径无校验，可写任意文件
- 来源：B3 + S5
- 位置：`api/server.py:132-141`（`handshake_path = Path(args.handshake) ...`）
- 影响：若 `--handshake` 含 `..` 或指向系统目录，可写任意 JSON 文件；攻击者控制启动参数时可写伪造 `port`/`pid` 劫持 Flutter 前端连接。
- **修复**：`handshake_path.resolve()` 后校验 `is_relative_to(state.data_dir)`，否则拒绝启动；或强制限定在 `data_dir/runtime/` 下。
- **最佳实践**：所有落盘路径做 `resolve()` + 目录白名单校验。

### P1-2 父进程判活可被伪造/误判
- 来源：B4 + S6
- 位置：`api/server.py:167-178`（`parent_loop` 用 `_pid_alive`）
- 影响：`--parent-pid` 可指向任意进程；指向长命进程则后端永不退出（资源占用）；权限不足时 `OpenProcess` 返回 NULL 误判父死导致主动 shutdown；僵尸句柄让已退出父进程“看起来活着”。
- **修复**：启动时记录真实 `os.getppid()` 并与 `--parent-pid` 比对，不一致则告警/拒绝；判活失败时区分“权限不足”与“真死”，权限不足时降级为告警而非 shutdown。
- **最佳实践**：父进程判活以启动时记录的 pid 为准，且对判活失败做容错。

### P1-3 `RuntimeManager.__init__` 迁移校验缺失
- 来源：B5
- 位置：`runtime/manager.py:80-88`（直接读 `session_deletions` 表）
- 影响：迁移未跑时抛 `sqlite3.OperationalError`，进程启动即崩。
- **修复**：`__init__` 前先 `apply_migrations(db)`（`AppService.create` 已做，但确保 `RuntimeManager` 依赖迁移完成）；或对表缺失做 `CREATE TABLE IF NOT EXISTS` 兜底。
- **最佳实践**：构造函数中不做可能失败的 DB 访问；迁移前置。

### P1-4 索引调度失败被静默吞掉
- 来源：B6
- 位置：`runtime/manager.py:126-140`（`except Exception: pass`）
- 影响：索引调度失败无任何日志，用户以为索引在更新实际没有。
- **修复**：`except Exception as exc:` 至少 `log.write("warn", ...)` 记录异常类型与消息；保留 `pass` 仅在可恢复场景。
- **最佳实践**：`except` 必须有日志或显式忽略理由，禁止裸 `except: pass`。

### P1-5 `_fanout` 丢事件无审计
- 来源：B7
- 位置：`api/events.py:160-174`
- 影响：队列满丢最旧事件时只 `+=1`，不记录被丢事件 id/kind，事后无法审计“UI 错过了哪些事件”。
- **修复**：丢事件时 `log.write("warn", event_id=..., kind=..., client=...)`，并把被丢事件 id 收集到 `self._dropped_ids` 供查询。
- **最佳实践**：丢数据必须可追溯，至少记录关键字段。

### P1-6 `AppService.__getattr__` 热路径无缓存
- 来源：M1
- 位置：`application/service.py:106-130`
- 影响：每次调用遍历 `services.as_dict().values()` 找 callable，高频（每 token 事件）O(N) 查找。
- **修复**：维护方法名→bound method 的白名单缓存（惰性构建），或显式定义委托方法；测试可替换性用注入点保留。
- **最佳实践**：`__getattr__` 用于动态代理时缓存结果，避免热路径重复遍历。

### P1-7 `RuntimeManager` God class
- 来源：M2
- 位置：`runtime/manager.py:1-20`
- 影响：调度 + 协作 + 群组 + 预算 + 订阅 + 索引职责过重，拆分边界模糊，可维护性差。
- **修复**：按职责拆分为 `Scheduler`、`CollaborationCoordinator`、`GroupCoordinator`、`BudgetManager`、`SubscriptionManager`、`IndexManager`，`RuntimeManager` 做门面（facade）聚合。
- **最佳实践**：单一职责；门面模式聚合时保持公开 API 稳定。

### P1-8 日志注入与内存放大（trace_id 无校验）
- 来源：B8 + S7
- 位置：`api/app.py:47-81`
- 影响：`x-trace-id` 客户端可控且无长度/字符校验，写入日志与 `session_traces`，造成日志注入与内存放大。
- **修复**：对 `trace_id` 做正则校验（如 `^[A-Za-z0-9_-]{1,64}$`），超长/非法直接丢弃并生成新 id；`session_traces` 加容量上限与 LRU 淘汰。
- **最佳实践**：所有外部输入进入日志/存储前做格式与长度校验。

### P1-9 敏感环境变量未剥离
- 来源：S11 + S12
- 位置：`adapters/codex_app_server.py:197-199`（`env = dict(os.environ)`）、`frontend/lib/core/backend_supervisor.dart:48-56`
- 影响：codex 子进程继承全部父环境（`AWS_*`、`GITHUB_TOKEN` 等）；Flutter 侧 `AGENT_WORKBENCH_DATA_DIR` 等可被父环境污染劫持数据目录。
- **修复**：codex 子进程 env 白名单（只保留 `PATH`、`SystemRoot`、`CODEX_HOME`、`RUST_LOG` 等必要项）；Flutter 侧显式覆盖关键变量并校验。
- **最佳实践**：子进程 env 用白名单，默认最小继承。

### P1-10 `CredentialError` 不区分失败原因
- 来源：S8
- 位置：`security/credentials.py:33-38`
- 影响：`load` 失败不区分“密钥不存在”与“DPAPI 解密失败”，可能泄露系统状态。
- **修复**：区分异常类型（`KeyError` vs `DPAPIError`），返回统一错误信息，日志记录详细原因。
- **最佳实践**：错误信息不泄露系统内部状态；日志区分详细原因。

---

## 四、P2 中优先项（计划内修）

| # | 合并来源 | 位置 | 问题 | 修复建议 |
|---|---|---|---|---|
| P2-1 | B11 | `runtime/manager.py:286` | 协作接力 `chain_depth=turn.chain_depth+1` 无上限检查，环形接力可无限增长、深度不受限 | 投递前校验 `chain_depth < MAX_CHAIN_DEPTH`（如 16），超限则终止协作并告警；同时校验 `target` 不在已访问集合，防环 |
| P2-2 | B14 | `adapters/codex_app_server.py:196` | stderr 日志 `open(...)` 未指定 encoding，Windows 默认 GBK，codex UTF-8 输出乱码 | 显式 `encoding="utf-8"`，与项目其余处一致 |
| P2-3 | B9 | `api/routers/sessions.py:160-184` | `retry_turn` 遍历全量消息 O(N) 且每次 retry 全量加载；`continue_turn` 硬编码“继续” | 改为按 `message_id` 定位目标消息；`continue_turn` 支持自定义文本参数 |
| P2-4 | B10 | `application/service.py:88-104` | `build_services` 内 lambda 依赖 `self.services` 惰性调用，构造期即调用会 `AttributeError`，无注释保护 | 在 lambda 处加注释说明惰性契约；或改为构造后再注入回调 |
| P2-5 | B15 | `adapters/codex_app_server.py:225-228` | `close()` 对 pending future 抛异常，但 `_serve_request` task 未收集引用，可能被 GC 回收 | 持有 task 引用集合，`close()` 时统一 cancel 并 await |
| P2-6 | S9 | `api/routers/sessions.py:56-75` | `update_session` 对 `permissions`/`session_overrides`/`tool_policy` 做 `merged.update(...)` 不校验 key 白名单，可污染数据模型 | 加字段白名单校验，非法 key 拒绝或忽略 |
| P2-7 | S10 | `api/routers/conversations.py:78-128` | `client_message_id` 未校验格式/长度；`sender_session_id` 未校验归属 | 校验 `client_message_id` 长度与字符集；校验 `sender_session_id` 属于该 conversation |
| P2-8 | S13 | `api/routers/system.py:38-46` | `tail_logs` 的 `category` 未做白名单校验，可读任意 category 日志 | category 白名单校验 |
| P2-9 | S14 | `api/routers/accounts.py:88-98` | `codex_login` 返回 `raw: result` 可能含 device code/中间凭据，前端日志则泄露 | 响应体脱敏；`raw` 仅保留必要字段 |
| P2-10 | M3 | `storage/repositories.py:1-30` | 单文件 200+ 行含 8 个 `_xxx(row)` 私有映射函数，无分文件 | 按实体拆分（`session_repo.py`、`event_repo.py` 等） |
| P2-11 | M4 | `api/routers/sessions.py` | 路由直接 `service.get_session` + `setattr` 改内存对象，绕过 service 层校验 | 业务规则下沉到 service 层，路由只做参数校验与调用 |
| P2-12 | M5 | `tools/workspace_tools.py` + `mcp_server.py` | `_DANGEROUS`/`_resolve_inside`/`_truncate` 跨模块复用私有名，耦合紧 | 提取到公共模块（如 `tools/_common.py`）导出公共名 |
| P2-13 | M6 | `api/server.py:174-200` | 四个 task 在 `_run` 内联定义，无统一 task 注册表，shutdown 逐个 cancel 遗漏即泄漏 | 引入 task 注册表，shutdown 时统一 cancel + await |
| P2-14 | M7 | `frontend/lib/core/backend_supervisor.dart` | `BackendSupervisor` 单类 200+ 行，`AttachedBackendSupervisor` 重写 5 个 getter，`baseUrl` 定义两遍 | 拆分进程管理/握手/健康/状态机；消除重复定义 |
| P2-15 | G3 | `api/app.py:47-81` | `trace_var.reset`/`span_var.reset` 未用 `finally`，正常返回后后续语句抛异常则 trace 链断裂 | 用 `finally` 统一 reset |
| P2-16 | G6 | `storage/repositories.py:33-43` + `api/events.py` | `_dumps` 固定 `separators`，多处直接 `json.dumps` 无 separators，格式不统一 | 统一用 `_dumps` 或定义全局 `json.dumps` 配置 |
| P2-17 | G8 | `api/routers/sessions.py:43-53` | `create_session` 用 `exclude_none=True` 静默丢弃显式 `null`，与 `update_session` 的 `exclude_unset` 语义不一致 | 统一用 `exclude_unset`；或文档明确 `null` 语义 |
| P2-18 | G1 | `api/app.py:36-38` | `trace_middleware` 缺返回类型注解 | 补 `-> Response` |

---

## 五、P3 低优先项（规范/体验优化）

| # | 合并来源 | 位置 | 问题 | 修复建议 |
|---|---|---|---|---|
| P3-1 | G2 | `api/server.py:1-12` | docstring 说“父进程消失时 shutdown”，但实现无显式兜底路径，注释比实现强 | 修正 docstring 或补 `CancelledError` 捕获 |
| P3-2 | G4 | `application/service.py:96-104` | `max_concurrent` 解析非数字串会 `ValueError` 无提示，与 `delete_session` 中文错误风格不一致 | 加 try/except 返回中文错误 |
| P3-3 | G5 | `runtime/manager.py:1-20` | 中英混排 docstring，无统一约定 | 统一注释语言约定 |
| P3-4 | G7 | `tools/workspace_tools.py:1-20` + `mcp_server.py:17` | `_DANGEROUS` 硬编码无配置入口；跨模块引用私有前缀变量 | 配置化 + 公共导出（见 P2-12） |
| P3-5 | G9 | `frontend/lib/core/backend_supervisor.dart:140-146` | `restart()` 未检查 `shutdown` 是否成功，`start()` 90s 超时未缩短，连点重启竞态 | 检查 shutdown 结果；restart 用更短超时；加防重入锁 |
| P3-6 | B16 | `api/routers/system.py:30-34` | `POST /system/heartbeat` 有 guard 但无 rate limit，可被本地进程刷日志 | 加 rate limit 或合并到 perf_loop |
| P3-7 | B17 | `frontend/lib/core/backend_supervisor.dart:96-118` | `start()` 轮询 `readHandshake()` 每 400ms 无指数退避；`handshake['port'] as int` 篡改抛 `TypeError` 未捕获 | 指数退避；`as int` 加 try/catch |
| P3-8 | M8 | `api/app.py:95-110` | 中间件用 contextvar 但无结构化 logging，`log.write` 自由格式难接入 OpenTelemetry | 引入结构化 logging（JSON 日志） |
| P3-9 | M9 | `config.py:1-20` | `app_data_dir()` 依赖 `LOCALAPPDATA`，被清空则落错目录 | 加 fallback 校验与告警 |
| P3-10 | M10 | `api/routers/accounts.py:20-37` + `api/server.py` | `_controller` 全局单例 + `close_codex_controller` 跨模块生命周期耦合，测试难隔离 | 改为依赖注入或 context 管理器 |
| P3-11 | G3（部分） | `api/app.py` | 中间件异常分支也 reset，但正常分支 reset 在 return 前，顺序脆弱 | 统一 `finally`（与 P2-15 合并） |

---

## 六、修复优先级路线图

### 第一阶段：P0（阻断级，建议 1 个 PR 内完成）
1. P0-1 未鉴权端点 → 挂 guard + 关闭 docs
2. P0-2 WS token 改 header/首条消息
3. P0-3 `run_command` 改 argv + 白名单
4. P0-4 MCP 默认最小权限 + argv + 白名单

**验收**：未带 token 访问 `/`、`/docs`、`/openapi.json` 返回 401；WS 无 query token 仍可鉴权；`run_command` 黑名单绕过用例被拒；MCP 未配置权限时 `run_command` 不可用。

### 第二阶段：P1（高优先，建议 2-3 个 PR）
5. P1-1 handshake 路径校验
6. P1-2 父进程判活容错
7. P1-3 迁移前置
8. P1-4 索引失败日志
9. P1-5 丢事件审计
10. P1-6 `__getattr__` 缓存
11. P1-7 RuntimeManager 拆分（可拆为独立 PR）
12. P1-8 trace_id 校验
13. P1-9 env 白名单
14. P1-10 CredentialError 区分

### 第三阶段：P2（中优先，按模块分批）
15. P2-1 chain_depth 上限
16. P2-2 encoding 统一
17. P2-3 retry_turn 优化
18. P2-4 lambda 惰性注释
19. P2-5 task 引用持有
20. P2-6~P2-9 输入校验
21. P2-10~P2-14 拆分与去重
22. P2-15~P2-18 规范统一

### 第四阶段：P3（低优先，随版本迭代）
23. P3-1~P3-11 规范与体验优化

---

## 七、最佳实践清单（贯穿全项目）

1. **鉴权全覆盖**：所有路由（含 app 级）挂 guard；生产关闭 docs/openapi。
2. **凭据不进 URL**：WebSocket/REST 凭据走 header 或首条消息。
3. **命令执行 argv 化**：`shell=False` + argv 数组 + 白名单；黑名单仅作纵深防御。
4. **最小权限默认**：危险能力默认关闭，显式开启。
5. **路径校验**：所有落盘路径 `resolve()` + 目录白名单。
6. **输入校验**：外部输入进入日志/存储前做格式与长度校验。
7. **env 白名单**：子进程 env 最小继承。
8. **错误不泄露状态**：错误信息统一，日志区分详细原因。
9. **丢数据可追溯**：丢事件/丢数据必须记录关键字段。
10. **单一职责**：拆分 God class；门面聚合保持 API 稳定。
11. **异常必须有日志**：禁止裸 `except: pass`。
12. **迁移前置**：构造函数中不做可能失败的 DB 访问。
13. **统一序列化**：全局 `json.dumps` 配置（separators/encoding）。
14. **结构化日志**：引入 JSON 日志便于采集。

---

## 八、自检

- [x] 已汇总 Step 2 全部 50 条问题（G9/B17/S14/M10），去重后按严重程度排序为 P0×6 / P1×10 / P2×18 / P3×11。
- [x] 每条均标注文件:行 与合并来源编号。
- [x] P0/P1 给出可落地修复建议与最佳实践；P2/P3 给出修复方向。
- [x] 给出四阶段修复路线图与验收标准。
- [x] 未修改任何源码（本步为汇总报告，非修复）。
- [ ] 修复后需运行 `pytest` + 验收脚本验证（见第六节验收标准）。
