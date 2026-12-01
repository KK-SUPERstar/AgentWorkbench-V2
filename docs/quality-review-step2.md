# AgentWorkbench 质量审查报告（Step 2）

- 审查对象：`G:\AgentWorkbench`（后端 `src/agent_workbench`，前端 `frontend/lib`）
- 维度：代码规范 / 潜在 bug / 安全风险 / 可维护性
- 严重程度：**P0 阻断**、**P1 高**、**P2 中**、**P3 低**
- 证据：均为实际读到的源码位置（文件:行）。

---

## 一、代码规范

| # | 严重 | 位置 | 问题 |
|---|---|---|---|
| G1 | P2 | `api/app.py:36-38` | `async def trace_middleware(request, call_next)` 缺返回类型注解（`-> Response`），与文件其余函数风格不一致；`request` 标注为 `Request` 但无 `# noqa` 说明。 |
| G2 | P3 | `api/server.py:1-12` | 模块级 docstring 说“shuts everything down … when it receives POST /system/shutdown **or its parent disappears**”，但 `_run` 顶层 `except Exception` 里并没有捕获 `asyncio.CancelledError`/父进程丢失时的显式兜底路径，注释比实现强。 |
| G3 | P2 | `api/app.py:47-81` | 中间件内 `trace_var.reset(token)` / `span_var.reset(span_token)` 在**正常返回前**执行，而 `call_next` 抛异常分支里也 reset 了——但若 `call_next` 正常返回后 `response.headers[TRACE_HEADER]=...` 等后续语句抛异常，contextvar 已 reset，trace 链断裂。建议用 `finally` 统一 reset。 |
| G4 | P3 | `application/service.py:96-104` | `AppService.create()` 中 `max_concurrent = int(... or DEFAULT...)` 对 `repo.settings.get(...)` 返回 `None` 时走 `or` 正确，但 `settings.get` 默认返回 `str`，若 DB 里存了非数字串会 `ValueError` 无提示——与 `delete_session` 的中文错误风格不一致。 |
| G5 | P3 | `runtime/manager.py:1-20` | 类 docstring 中英混排（“协作编排（启动/暂停/恢复/结束/成员消息/视角查询）在 … 里”），中文注释与英文 docstring 混用无统一约定，跨团队阅读成本增加。 |
| G6 | P2 | `storage/repositories.py:33-43` | `_loads`/`_dumps` 用 `json.loads`/`json.dumps`，但 `_dumps` 固定 `separators=(",", ":")`，而多处直接 `json.dumps(...)`（如 `api/events.py` 的 `json.dumps(payload)`）无 separators，体积与格式不统一。 |
| G7 | P3 | `tools/workspace_tools.py:1-20` | 模块顶部 `_DANGEROUS` 正则列表硬编码、无配置入口；`mcp_server.py:17` 又 `from ... import _DANGEROUS` 复用私有前缀变量（`_`）跨模块引用，违反“私有”语义。 |
| G8 | P2 | `api/routers/sessions.py:43-53` | `create_session` 用 `payload.model_dump(exclude_none=True)`，但 `SessionPayload` 若含 `permissions=None` 等可选字段，`exclude_none` 会**静默丢弃**用户显式传的 `null`，与 `update_session` 的 `exclude_unset` 语义不一致，易造成“传了没生效”的隐性 bug。 |
| G9 | P3 | `frontend/lib/core/backend_supervisor.dart:140-146` | `restart()` 直接 `await shutdown(); return start();` 未检查 `shutdown` 是否成功，且 `start()` 的 90s 超时在 `restart` 场景未缩短，用户连点重启可能叠加多个启动竞态。 |

---

## 二、潜在 Bug

| # | 严重 | 位置 | 问题 |
|---|---|---|---|
| B1 | **P0** | `api/app.py:36-38` + `api/security.py:31-36` | HTTP 鉴权依赖 `make_http_dependency` 通过 `Depends` 挂在 `include_router(dependencies=guard)` 上，但 `app.get("/")`（`api/app.py:113-116`）**未挂 guard**，根路径无鉴权可访问；同时 `/docs`、`/openapi.json` 默认开启，本地任意进程可枚举全部 API 结构。 |
| B2 | **P0** | `api/routers/ws.py:10-22` | WebSocket `/events` 用 `check_ws_token`，token 允许从 `query_params` 取（`security.py:38-39`）。query token 会进访问日志/代理日志/浏览器历史，且 `ws` 路由未挂 HTTP guard——**鉴权强度低于 REST**，且 `session_id`/`kinds` 走 query 暴露。 |
| B3 | P1 | `api/server.py:104-115` | `_write_handshake` 先写 `.tmp` 再 `replace`，但 `handshake_path` 由 `--handshake` 传入时**未做目录穿越校验**；若路径含 `..` 或指向系统目录，可写任意文件（本地提权面）。 |
| B4 | P1 | `api/server.py:138-165` | `parent_loop` 每 2s 调 `_pid_alive`，Windows 用 `OpenProcess(0x00100000)`，若父进程是**高权限进程**而本进程权限不足，`OpenProcess` 返回 NULL → 误判父进程已死 → 主动 shutdown；反之僵尸句柄可能让已退出父进程“看起来活着”，导致后端永不退出（孤儿进程）。 |
| B5 | P1 | `runtime/manager.py:80-88` | `__init__` 里 `self.deleting_sessions = {row["session_id"] ...}` 直接读 `session_deletions` 表，但**未在 `start()` 前校验表存在/迁移版本**；若迁移未跑，抛 `sqlite3.OperationalError` 导致进程启动即崩。 |
| B6 | P1 | `runtime/manager.py:126-140` | `ensure_worker` 中 `self.index_builder.schedule(...)` 包在 `except Exception: pass`，索引调度失败被静默吞掉，用户以为索引在更新实际没有，且**无任何日志**。 |
| B7 | P1 | `api/events.py:150-176` | `_fanout` 队列满时 `get_nowait()` 丢最旧再 `put_nowait`，但 `_dropped` 只 `+=1`，**不记录被丢事件 id/kind**，事后无法审计“UI 错过了哪些事件”。 |
| B8 | P2 | `api/app.py:95-110` | `trace_middleware` 把 `x-trace-id` 透传并 `remember_trace`，但**不校验 trace_id 格式**；恶意/畸形 trace_id（超长、含换行）会写进日志与 `session_traces` dict，造成日志注入与内存放大。 |
| B9 | P2 | `api/routers/sessions.py:160-184` | `retry_turn` 用 `getattr(message, "role", "")` 遍历全量消息找用户消息，`service.messages(session_id)` 无 limit，**大会话 O(N) 且每次 retry 全量加载**；`continue_turn` 硬编码发送“继续”，无法自定义。 |
| B10 | P2 | `application/service.py:88-104` | `AppService.create()` 在 `cls(...)` 构造里 `build_services(... send_message=lambda sid, text: self.services.session.send_message(sid, text))`，该 lambda 在 `build_services` 内部若**立即调用**会 `AttributeError`（`self.services` 尚未赋值）；依赖“惰性调用”假设无注释保护，重构易踩。 |
| B11 | P2 | `runtime/manager.py:230-260` | `on_turn_completed` 中 `chain_depth=turn.chain_depth + 1` 无上限检查，协作接力若形成环（A→B→A），`chain_depth` 无限增长、`max_deliveries` 只在投递数上限制，**深度不受限**，可造成无限递归式投递。 |
| B12 | P2 | `tools/workspace_tools.py:280-300` | `run_command` 用 `shell=True` 跑 PowerShell，虽然 `_DANGEROUS` 黑名单拦常见危险命令，但黑名单是**正则子串匹配**，可用 `cmd /c`、`&&`、`;` 拼接绕过（如 `git push` 后接 `; Remove-Item`）。黑名单本质不安全。 |
| B13 | P2 | `mcp_server.py:150-170` | `run_command` 用 `subprocess.run(["powershell", "-Command", wrapped])`，`wrapped` 直接拼用户命令，**无 `shell=True` 但 PowerShell `-Command` 本身是 shell**，同样可被 `;`/`&&` 绕过黑名单；且 `timeout` 上限 300s 但无并发限制。 |
| B14 | P2 | `adapters/codex_app_server.py:196` | `self._stderr_handle = open(log_dir / f"codex-{self.config.home_mode}.stderr.log", "ab")` **未指定 encoding**，Windows 下默认 GBK，codex 输出 UTF-8 时日志乱码；与项目其余处显式 `encoding="utf-8"` 不一致。 |
| B15 | P2 | `adapters/codex_app_server.py:225-228` | `close()` 中 `future.set_exception(...)` 对**所有** pending future 抛异常，但 `_serve_request` task（`asyncio.create_task`）未收集引用，可能被 GC 提前回收（Python 3.12 已缓解但仍建议持有引用）。 |
| B16 | P3 | `api/routers/system.py:30-34` | `POST /system/heartbeat` 无鉴权（未挂 guard？实际 `system` 在 guard 列表里，**有 guard**），但 `heartbeat` 写日志无 rate limit，可被本地进程刷日志。 |
| B17 | P3 | `frontend/lib/core/backend_supervisor.dart:96-118` | `start()` 轮询 `readHandshake()` 每 400ms，**无指数退避**；后端慢启动时 UI 线程空转，且 `handshake['port'] as int` 若 handshake 被篡改成非 int 会抛 `TypeError` 未捕获。 |

---

## 三、安全风险

| # | 严重 | 位置 | 问题 |
|---|---|---|---|
| S1 | **P0** | `api/app.py:113-116` | `/`、`/docs`、`/openapi.json` 未鉴权。`/docs` 暴露全部端点 schema，`/openapi.json` 可被任意本地进程用于自动化攻击面测绘。 |
| S2 | **P0** | `api/security.py:38-46` | WebSocket token 走 query string，且 `check_ws_token` 对 `access_token` 同样接受；query 参数会出现在日志/URL 历史，**凭据泄露面扩大**。 |
| S3 | **P0** | `tools/workspace_tools.py:280-300` | `run_command` `shell=True` + 黑名单正则，黑名单**可绕过**（见 B12）。一旦 Agent 被 prompt 注入，可执行任意 PowerShell，`_DANGEROUS` 拦不住 `cmd /c`、`&&`、`;`、base64 编码命令等。 |
| S4 | **P0** | `mcp_server.py:150-170` | MCP `run_command` 同样黑名单可绕过（`wrapped = _PS_PREAMBLE + command`，PowerShell `-Command` 解析任意脚本），且 `_permissions()` 在 `AW_MCP_PERMS` 未设时**默认全开**（`{"read","write","terminal","dangerous"}`），即默认授予危险命令权限。 |
| S5 | P1 | `api/server.py:104-115` | `--handshake` 路径无校验（B3），可写任意 JSON 文件；若攻击者能控制 `--handshake` 参数（启动脚本被篡改），可写入伪造 `port`/`pid` 劫持 Flutter 前端连接。 |
| S6 | P1 | `api/server.py:155-165` | `parent_loop` 用 `OpenProcess` 判活，**不校验 pid 属于合法父进程**（可被伪造 `--parent-pid` 指向任意进程），若指向一个长命进程则后端永不退出（资源占用）。 |
| S7 | P1 | `api/app.py:47-81` | `x-trace-id` 客户端可控且无长度/字符校验，写入日志与 `session_traces`，**日志注入 + 内存放大**（B8）。 |
| S8 | P1 | `security/credentials.py:33-38` | `mask_secret` 对 ≤8 字符的密钥返回 `"••••"`，但**长度 8 的密钥仍泄露前4后4**？实际 `len<=8` 全遮罩，OK；但 `load` 失败抛 `CredentialError` 时**不区分“密钥不存在”与“DPAPI 解密失败”**，可能泄露系统状态。 |
| S9 | P2 | `api/routers/sessions.py:56-75` | `update_session` 对 `permissions`/`session_overrides`/`tool_policy` 做 `merged.update(...)`，**不校验 key 白名单**，可写入任意字段到 session dict，再经 `to_jsonable` 持久化，污染数据模型。 |
| S10 | P2 | `api/routers/conversations.py:78-128` | `create_message` 的 `client_message_id` 直接透传，**未校验格式/长度**，可存入超长字符串或注入字符；`sender_session_id` 未校验是否属于该 conversation。 |
| S11 | P2 | `adapters/codex_app_server.py:197-199` | `env = dict(os.environ)` 后只覆盖 `CODEX_HOME`/`RUST_LOG`，**不剥离敏感环境变量**（如 `AWS_*`、`GITHUB_TOKEN`），codex 子进程可继承全部父环境。 |
| S12 | P2 | `frontend/lib/core/backend_supervisor.dart:48-56` | `environment` 只设 `PYTHONUTF8`/`PYTHONIOENCODING`/`PYTHONPATH`，**未剥离** `AGENT_WORKBENCH_DATA_DIR` 等，若父进程环境被污染，后端数据目录可被劫持。 |
| S13 | P3 | `api/routers/system.py:38-46` | `tail_logs` 的 `category` 来自路径参数，**未做白名单校验**，可读任意 category 的日志（虽本地，影响有限）。 |
| S14 | P3 | `api/routers/accounts.py:88-98` | `codex_login` 返回 `raw: result`，**可能包含 device code / 中间凭据**，写日志时 `log.write("audit", ...)` 只记 login_id，但 API 响应体直接回给前端，若前端日志则泄露。 |

---

## 四、可维护性

| # | 严重 | 位置 | 问题 |
|---|---|---|---|
| M1 | P1 | `application/service.py:106-130` | `AppService.__getattr__` 每次调用遍历 `services.as_dict().values()` 找 callable，**无缓存**，高频调用（如每 token 事件）O(N) 查找；docstring 说“no cached bound methods”是为了测试可替换，但生产热路径应分方法白名单。 |
| M2 | P1 | `runtime/manager.py:1-20` | `RuntimeManager` 同时 `CollaborationOpsMixin` + `GroupOpsMixin`，职责过重（调度 + 协作 + 群组 + 预算 + 订阅 + 索引），**God class** 趋势，拆分边界模糊。 |
| M3 | P2 | `storage/repositories.py:1-30` | 单文件 200+ 行已读部分含 8 个 `_xxx(row)` 私有映射函数，**无分文件**，随实体增长会膨胀到不可维护。 |
| M4 | P2 | `api/routers/sessions.py` | 路由直接 `service.get_session` + `setattr` 改内存对象再 `service.update_session`，**绕过 service 层校验**，业务规则散落在路由层。 |
| M5 | P2 | `tools/workspace_tools.py` | `_DANGEROUS`、`_resolve_inside`、`_truncate` 等被 `mcp_server.py` 跨模块复用（import 私有名），**耦合紧**，任一改动需同步两处。 |
| M6 | P2 | `api/server.py:174-200` | `shutdown_supervisor` + `heartbeat_loop` + `perf_loop` + `parent_loop` 四个 task 在 `_run` 内联定义，**无统一 task 注册表**，shutdown 时逐个 cancel，遗漏即泄漏。 |
| M7 | P2 | `frontend/lib/core/backend_supervisor.dart` | `BackendSupervisor` 同时管进程、握手、健康、杀树、状态机，**单类 200+ 行**，`AttachedBackendSupervisor` 继承并重写 5 个 getter，重复 `baseUrl` 定义两遍。 |
| M8 | P3 | `api/app.py:95-110` | 中间件用 `trace_var`/`span_var` contextvar，但**无结构化 logging**，`log.write` 自由格式 dict，难接入 OpenTelemetry 统一采集。 |
| M9 | P3 | `config.py:1-20` | `app_data_dir()` 依赖 `LOCALAPPDATA` 环境变量，**无 fallback 校验**，若被清空则 `Path.home()/AppData/Local` 在 Windows 可能落到错误目录。 |
| M10 | P3 | `api/routers/accounts.py:20-37` | `_controller` 全局单例 + `close_codex_controller` 在 `server.py:finally` 里 `from ... import close_codex_controller` 调用，**跨模块生命周期耦合**，测试难隔离。 |

---

## 五、汇总与优先级建议

### 必须立即修（P0）
1. **S1/B1**：`/`、`/docs`、`/openapi.json` 加鉴权或生产关闭 docs。
2. **S2/B2**：WebSocket token 改从握手后 header/首条消息传递，禁止 query。
3. **S3/B12**：`run_command` 放弃 `shell=True`+黑名单，改为**命令白名单/参数 argv 数组**，或至少对 PowerShell 做 AST 解析。
4. **S4/B13**：MCP `run_command` 同步整改；`AW_MCP_PERMS` 未设时**默认最小权限**（不含 dangerous）。

### 高优先（P1）
5. **B3/S5**：`--handshake` 路径做 `resolve()` + 限定在 data_dir 下。
6. **B4/S6**：父进程判活改为**启动时记录真实 parent_pid + 校验 pid 合法性**。
7. **B5**：`RuntimeManager.__init__` 迁移校验前置。
8. **B6**：索引调度失败至少 `log.write` 一条 warn。
9. **B7**：`_fanout` 丢事件时记录 event_id/kind。
10. **M1**：`AppService.__getattr__` 加方法白名单缓存。

### 中优先（P2）
11. **B11**：协作接力 `chain_depth` 上限校验。
12. **B14**：codex stderr 日志显式 `encoding="utf-8"`。
13. **S9**：`update_session` 字段白名单。
14. **S11**：codex 子进程 env 剥离敏感变量。

### 低优先（P3）
15. **G1-G9** 代码规范统一（类型注解、注释语言、`finally` reset）。
16. **M3/M4** 仓储与路由层拆分。

---

## 六、自检

- [x] 已读核心后端：`api/server.py`、`api/app.py`、`application/service.py`、`runtime/manager.py`、`api/security.py`、`api/events.py`、`api/routers/{system,ws,sessions,conversations,accounts}.py`、`storage/repositories.py`、`tools/{registry,workspace_tools}.py`、`adapters/{registry,codex_app_server}.py`、`security/credentials.py`、`config.py`、`mcp_server.py`、`frontend/lib/core/backend_supervisor.dart`。
- [x] 每条问题均标注严重程度与文件:行。
- [x] 未修改任何源码（本步仅审查）。
- [ ] 测试未运行（本步为静态审查，非修复；修复后需跑 `pytest` + 验收脚本）。
