# 延迟选择项目工作区 — 后台审计与设计（AUDIT-and-DESIGN）

范围：后台与工具层。**本阶段不改任何 UI 文件**（`dialogs_v2.py` / `components.py` /
`main_window_v2.py` / `focus_window_v2.py` / `pages_v2.py` / `topology_v2.py` 等均不动），
不新增表、不写 Migration、不 git commit。UI 接线按本文「公开 API 签名清单」对齐。

基线：main 分支 HEAD `dde077b`；Python 3.12.16；pydantic-ai-slim 2.77.0 /
pydantic-ai-harness 0.77.0。

---

## 1. 审计结论

### 1.1 三处 `Path.cwd()` / `Path(".")` 静默回退（必须全部去掉）

| # | 位置（类名 + 方法名） | 现状 | 危害 |
|---|---|---|---|
| 1 | `runtime/session_worker.py` · `SessionWorker._run_agent` | `workspace = Path(session.workspace_path).expanduser() if session.workspace_path else Path.cwd()` | 会话未绑定目录时，工具根目录被静默落到**启动工作台的进程目录**（仓库目录或用户主目录）。用户以为「只聊天」，实际读写/命令工具可能触达工作台自身所在目录，违反「不得把任何目录（含仓库本身）自动当工作目录」的产品口径。 |
| 2 | `adapters/codex_native.py` · `CodexNativeAdapter._workspace` | `raw = getattr(self.session, "workspace_path", None); if raw: return Path(raw).expanduser(); return Path.cwd()`；`_run_inner` 用 `str(self._workspace())` 构造 `CodexLaunchConfig` | Codex 子进程在 cwd 回退目录里启动，目录之外的读写/命令边界完全丢失；且失败发生在子进程内部，表现为不可控的外部副作用。 |
| 3 | `adapters/web_agent.py` · `WebAgentAdapter._run` | `workspace = Path(self.session.workspace_path or ".").expanduser()`，随后传入 `LocalMCPClient(workspace, ...)` | 浏览器工具循环的本地 MCP 根目录落到进程 cwd；Web Agent 的本地文件/命令工具在无显式目录时越界访问。 |

附注（**不在本轮改动范围内**，仅标注）：`mcp_server.py` 的 `_root()` 在未设置
`AW_MCP_ROOT` 时回退 `os.getcwd()`，这是给「命令行/旧脚本直连 MCP Server」保留的独立入口；
Web Agent 路径始终显式传入 root。本轮不动该 standalone 行为。

### 1.2 现有 `grant_permission` 用法

- 表：`permission_grants(id, session_id, permission, granted_by, reason, granted_at,
  expires_at, revoked_at)`，`UNIQUE(session_id, permission)`，已有表（Migration 547 行附近），
  **不新增 Migration**。
- 仓储方法：`SessionRepository.grant_permission(session_id, permission, *, granted_by,
  reason=None)`，`ON CONFLICT DO UPDATE ... revoked_at=NULL`（重新授予时复位撤销标记）。
- 现存唯一调用点：`application/service.py` · `AppService.create_session`，仅在
  `permissions` 显式提权且 `allow_permission_elevation=True` 时写一条 grant。
- **现状没有任何 revoke 实现**：撤销标记 `revoked_at` 列存在但无写入方；
  `session.permissions` 与 grant 表之间也没有同步回读路径。本轮复用同一套表 +
  `session.permissions` 字典，不另建第二套权限体系。

### 1.3 假定工作区非空的调用点（复核结果）

| 调用点 | 假定方式 | 本轮处置 |
|---|---|---|
| `tools/context.py` · `SessionDeps.workspace_root: Path` | 类型标注非可选 | 改为 `Path \| None` |
| `tools/workspace_tools.py` · `write_file` / `run_command` / `apply_patch` | 直接 `_resolve_inside(deps.workspace_root, ...)`，root 为 None 时抛内部异常而非结构化 denied | 入口先判 `workspace_root is None`，返回 `NO_WORKSPACE` denied |
| `tools/workspace_tools.py` · `git_status` | `ctx.workspace.run(..., cwd=str(deps.workspace_root))`，None 时拼出 `"None"` 路径 | 入口同样先判 None |
| `runtime/agent_builder.py` · `build_agent` | `FileSystem` / `WindowsWorkspace` 已在 workspace 非空时才挂载（正确）；但 `run_command` / `write_file` / `apply_patch` / `git_status` 仅按 permission 挂载 | 挂载条件追加 `workspace is not None` |
| `application/service.py` · `create_session` | codex/web 无 workspace 直接 `ValueError`；无 workspace + write/terminal 拒绝 | codex/web 改为允许创建并标注能力边界；无 workspace + write/terminal 的拒绝保留 |
| `application/service.py` · `update_session` | 仅「有值才 resolve+mkdir」；无繁忙校验；无「清空工作区」语义；空值 + write/terminal 报错 | 补繁忙校验；清空语义复用新的 `set_session_workspace` 撤销逻辑；不复制两份 |
| `adapters/web_agent.py` · `LocalMCPClient` 构造 | root 来自 cwd 回退 | 无 workspace 时在 `_run` 开头直接失败，不构造 client、不开浏览器页面 |

### 1.4 快照读取位置核对

`SessionWorker._process` 在轮次开头（`runtime/session_worker.py:274`）重新
`self.repo.sessions.get(self.session_id)`，随后把该对象传入 `_run_agent`；
`SessionDeps` 在 `_run_agent` 内由该快照构建（`workspace_root`、`permissions=dict(...)`）。
**不存在持有旧 session 对象跨轮次复用的路径**；本轮保持该读取点为唯一快照来源，
运行中改库不回灌在途 worker 的 deps。

---

## 2. 工作区生效时机与快照语义

1. **快照时点**：一个 Turn 在 `_process` 开头从仓库读取 session（含 `workspace_path` 与
   `permissions`），据此构建 `SessionDeps`；该 Turn 内工作区根与权限集合不可变。
2. **变更只影响下一 Turn**：`set_session_workspace` / `authorize_session_permission` /
   `revoke_session_permission` 只写库并发事件；在途 worker 持有自己的快照，不被回灌。
3. **繁忙保护**：`status ∈ {running, queued, tool}` 时切换工作目录被拒
   （`ValueError("会话繁忙，请等待当前任务结束后再切换工作目录")`）。权限授予/撤销不阻塞
   在途轮次，但同样只在下一 Turn 生效。
4. **异常 / 中断不动配置**：`_finalize_cancelled` / `_finalize_failed` 只写 Turn、消息、
   副作用不确定标记；不回写 workspace_path、不改 permissions、不动 grant 表。
5. **移除工作区是全量收窄**：置 `workspace_path=NULL` 之前先撤销 write/terminal；
   不允许残留「无工作区 + 写/终端授权」的组合。
6. **目录校验**：非空路径走 `expanduser().resolve()`，`mkdir(parents=True, exist_ok=True)`，
   最后 `is_dir()` 校验；不是目录则 `ValueError`。

---

## 3. 权限矩阵

工具族：**读** = `read_file` / `list_files` / `search_files`（官方 FileSystem capability）
+ `git_status`；**写** = `write_file` / `apply_patch`；**Shell** = `run_command`。

| 工具族 | 有工作区 + 已授权 | 有工作区 + 未授权 | 无工作区 + 授权（后台不允许落库，兜底） | 无工作区 + 未授权 |
|---|---|---|---|---|
| 读 | FileSystem 挂载，read 工具可用；`git_status` 挂载并在根内执行 | 工具不挂 `git_status`；FileSystem 是否可见受 tool_policy allow/deny 控制；若被调用，自定义工具返回「未开启读取权限」denied | 工具不挂载；若被直接调用，返回 `NO_WORKSPACE` denied：「尚未选择项目工作区，无法访问文件或执行命令」 | 同左：不挂载；兜底 denied |
| 写 | `write_file` / `apply_patch` 挂载，经 `_resolve_inside` 后写根内文件 | 工具不挂载；直接调用返回「当前会话未开启写入权限」denied | 工具不挂载；兜底 `NO_WORKSPACE` denied。后台 `authorize_session_permission("write")` 在无 workspace 时直接抛 `ValueError("请先选择项目工作区")` | 同左 |
| Shell | `run_command` 挂载，cwd 解析到工作区根内；危险命令仍命中 `_DANGEROUS` 黑名单 | 工具不挂载；直接调用返回「当前会话未开启终端权限」denied | 工具不挂载；兜底 `NO_WORKSPACE` denied。后台授权 terminal 同样要求先有 workspace | 同左 |

UI 呈现口径（供下一阶段接线，本阶段不实现）：

- 无工作区：会话头/权限面板显示「仅聊天」，文件与命令权限开关置灰并提示先选目录；
  收到 `workspace_required` 事件时弹出「需要选择项目文件夹」提示。
- 有工作区但权限未开：对应工具族在面板显示「未授权」，不提示选目录。
- denied 结果入消息/工具审计，文案以工具返回的 `error` 字段为准。

已知约束（显式标注，不可在本轮夸大为已强制）：

- 官方 `FileSystem` capability 内部不回查 `session.permissions["read"]`；读工具的可见性
  由挂载条件（workspace 非空）与 `tool_policy` allow/deny 控制，session read 开关只约束
  自研 `git_status`。
- 写 / Shell 两道闸门：builder 挂载条件 + 工具入口权限判断 + 无 workspace 兜底，三层都在。

---

## 4. 各 Adapter 在「无工作区」时的行为

| Adapter | 无工作区能否创建会话 | 无工作区时执行行为 | 边界说明 |
|---|---|---|---|
| API Agent（`pydantic_ai`，`adapters/pydantic_ai.py`） | 可以 | 正常聊天；不挂载 `WindowsWorkspace` / FileSystem / 写 / Shell 工具；instructions 标注「未设置工作目录，仅聊天」 | 纯文本对话不受限；文件任务由工具缺失自然拒绝。 |
| Codex Native（`codex`，`adapters/codex_native.py`） | 可以创建（不再在 `create_session` 抛错），会话标注 `workspace_required=True` | `_run` 开头即判定无 workspace：`status=failed`，`_emit("error", message="未选择项目工作区：Codex/Web 文件任务需要先选择项目文件夹")`；**不**从进程池取子进程、不初始化 thread、不启动 turn | Codex 运行时自身进程必有 cwd，但我们在拉起子进程之前失败，不产生外部副作用。 |
| Web Agent（`web_playwright`，`adapters/web_agent.py`） | 可以创建（同上标注），仍要求先绑定 Web 账号 | `_run` 开头（账号校验之后）判定无 workspace：`status=failed` + 同样文案；**不**开浏览器页面、不构造 `LocalMCPClient`、不跑工具循环 | 网页对话本身可以走，但本地文件/命令工具需要目录；无目录时整轮明确失败。 |
| A2A | 保留占位，`create_adapter("a2a")` 抛 `AdapterNotAvailable` | 不涉及工作区 | 未实现路线，维持现状。 |

会话上的能力边界标注：`session_overrides["workspace_required"] = True`（codex/web 无
workspace 时写入），`tool_policy` 不额外改动；UI 阶段读该标记做降级展示。

无法在本层强制约束的部分（如实标注）：

- Codex 子进程一旦被拉起，其内部沙箱/审批策略由 Codex 运行时决定；我们只保证无目录时
  根本不拉起。
- Web 页面内模型自行发起的网页操作不属于本地工具边界；本地 MCP 工具受 root 约束。
- 独立命令行运行 `mcp_server` 时的 cwd 回退是 standalone 入口的保留行为。

---

## 5. 符号链接 / 绝对路径绕过防护

复用现有 `tools/workspace_tools.py · _resolve_inside(root, path)`，**不重写**：

1. `root_resolved = root.resolve()`（解析 root 自身符号链接）。
2. 候选路径 `expanduser()`；相对路径拼到 root 下。
3. `resolved = candidate.resolve(strict=False)`（链接目标在解析后比较，避免死链误判）。
4. `os.path.commonpath([root_resolved, resolved])`；跨盘符等抛 `ValueError("路径不在授权工作区内")`。
5. `os.path.normcase(common) != os.path.normcase(str(root_resolved))` → 同样拒绝
   （Windows 盘符大小写/卷标归一）。

覆盖的逃逸形态与测试点：

- **绝对路径逃逸**：候选解析后 commonpath 不等于 root → 拒绝。
- **`..` 逃逸**：相对路径上溯到 root 外 → resolve 后 commonpath 判定拒绝。
- **前缀兄弟目录**：`root2` 是 `root` 的兄弟/前缀近似目录 → normcase 比较拒绝。
- **符号链接逃逸**：root 内链接指向 root 外，resolve 后目标落在 root 外 → 拒绝。
  Windows 上创建符号链接可能需要开发者模式/管理员权限；测试用 `os.symlink`，
  若抛 `OSError`（权限受限）则跳过该用例并在测试内注明，不视为失败。

未覆盖（已知限制）：root 内不存在的深层路径（strict=False）只做词法 + 链接解析校验，
目录是否存在由后续读写步骤如实报错。

---

## 6. 本轮新增公开 API 签名（UI 阶段照此接线）

仓储层（`storage/repositories.py · SessionRepository`）：

- `revoke_permission(session_id: str, permission: str) -> None`：`revoked_at=utc_now()`。
- `list_permissions(session_id: str) -> list[dict]`：含 `revoked_at`，供面板展示授予/撤销历史。

应用层（`application/service.py · AppService`）：

- `set_session_workspace(session_id: str, workspace_path: str | None, *, reason: str | None = None) -> Session`
  - 繁忙校验：`running / queued / tool` → `ValueError("会话繁忙，请等待当前任务结束后再切换工作目录")`。
  - 非空：`_resolve_workspace`（expanduser + resolve + mkdir + is_dir 校验）。
  - 切到不同根：撤销该会话 write/terminal 授权（grant 置 revoked_at + `session.permissions`
    复位为 Agent 默认），清掉继承来的提权；返回/事件带 `revoked` 列表。
  - 传 `None`：先撤销 write/terminal，再置空 `workspace_path`。
- `session_permission_grants(session_id: str) -> list[dict]`
- `authorize_session_permission(session_id: str, permission: str, *, reason: str | None = None) -> Session`
  - 写 grant + `session.permissions[permission]=True`；不阻塞在途轮次；发
    `session_permission_granted`。`write` / `terminal` 在无 workspace 时抛
    `ValueError("请先选择项目工作区")`。
- `revoke_session_permission(session_id: str, permission: str) -> Session`
  - 置 `revoked_at` + permissions 复位 + 发 `session_permission_revoked`。

新增事件 kind（只增不删）：

- `session_workspace_changed`，data: `workspace_path`, `previous`, `revoked: list[str]`
- `session_permission_granted`，data: `permission`
- `session_permission_revoked`，data: `permission`
- `workspace_required`，data: `tool_name`, `reason`（工具结果缺工作区时由 worker 发出，仅提示不改执行逻辑）

## 7. 已知限制

- 运行中切换工作目录被繁忙校验拒绝；权限授予/撤销不阻塞在途轮次，下一 Turn 才生效。
- 官方 FileSystem 不回查 session read 开关（见 §3 约束说明）。
- Windows 符号链接测试可能因权限跳过；路径词法校验不替代后续真实读写的存在性检查。
- `mcp_server` standalone CLI 的 cwd 回退保留，本轮不改。
