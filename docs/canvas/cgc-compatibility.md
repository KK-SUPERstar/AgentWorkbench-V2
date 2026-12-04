# CGC 兼容性验证报告（G0）· 2026-12-04

- 结论：**CGC 0.6.13 在本机 Windows/Python 3.12.16 环境下无法提供可验证的代码事实图谱**。索引作业"成功"但图谱只有 `Repository` 节点，没有 File/Class/Function 事实；HTTP gateway 的后台索引作业永远停在 `pending`。按规格 §0/§14，未通过 G0 门禁，**不得宣称 CGC 可用**；A01/A02/A03/A18 的真实集成验收阻塞，本文给出可复现证据与修正方案。AW 侧画布架构按"provider 抽象 + 真实契约适配器"继续建设，真实集成以 fixture 修复为前提。

## 环境

| 项 | 值 |
|---|---|
| CGC 版本 | `codegraphcontext==0.6.13`（PyPI 最新） |
| Python | 3.12.16（独立 venv：`%LOCALAPPDATA%\AgentWorkbench\tools\cgc-venv`） |
| 平台 | Windows 11 x64 |
| 数据库后端 | `falkordb`（配置 `database: falkordb`；实际落盘为**全局嵌入式 Kuzu DB**：`%USERPROFILE%\.codegraphcontext\global\db\kuzudb`，1.4MB） |
| 关键依赖 | kuzu 0.11.3、ladybug 0.19.1、falkorDB 1.2.0、neo4j 6.4.1、mcp 1.30.0、tree-sitter 0.25.2 |

锁定文件：`docs/canvas/cgc-lock.txt`（pip freeze 摘录）。

## 真实契约捕获（G0 冻结）

- `cgc --version` → `CodeGraphContext 0.6.13`
- `cgc api start --help` → `--host`（默认 `0.0.0.0`）、`--port`（默认 8000）、`--reload`
- gateway 启动后：
  - `GET /health` → `{"status":"ok"}`
  - `GET /api/v1/status` → `{"status":"ok","message":"Connected","data":{"database":"falkordb"}}`
  - `GET /api/v1/tools` → 工具目录（`add_code_to_graph`、`check_job_status`、`find_code`、`analyze_code_relationships`、`execute_cypher_query` 等）
  - `GET /openapi.json` → 8433 字节；路径：`/api/v1/status`、`/api/v1/tools`、`/api/v1/tools/call`、`/api/v1/index`、`/api/v1/query`、`/api/v1/repositories`、`/health`、`/api/v1/mcp/sse`、`/api/v1/mcp/messages`
- 请求 envelope（OpenAPI components/schemas 实测）：
  - `POST /api/v1/tools/call`：`{"name": "add_code_to_graph", "arguments": {"repo_path": "<abs>"}}`
  - `POST /api/v1/query`：`{"query": "<cypher>", "params": {}}`（服务端工具名 `execute_cypher_query`，参数 `cypher_query`/`params`）
  - `POST /api/v1/index`：`{"path": "<abs>", "repo_name": null, "branch": "main", "force": false}`
- 未启用 API key（日志：`running WITHOUT authentication`）——AW 侧必须自行加 loopback + 最小 allowlist。

## 阻塞证据（可复现）

### B1：HTTP gateway 索引作业永不推进

```
POST /api/v1/index {"path": "<fixture>"}
→ {"success": true, "job_id": "...", "status": "pending", "processed_files": 0}
轮询 check_job_status × 30（60s）→ 始终 pending / processed_files=0
```

源码定位：`tools/handlers/indexing_handlers.py:89` 用
`asyncio.run_coroutine_threadsafe(coro, loop)` 调度后台索引；gateway 进程里 `loop`
来自 `MCPServer.__init__`（`api/server.py:231-238`），HTTP 请求路径上该 loop 没有运行
驱动，协程永远不执行。CLI（`cgc index <path>`）在独立进程里有自己的循环，因此能跑完。

### B2：索引"成功"但不产生代码事实

```
$ cgc index <fixture-ws-python>     # returncode 0，"Successfully finished indexing ... in 69.28 seconds"
$ cgc query "MATCH (n) RETURN labels(n) AS label, count(*) AS cnt"
→ [{"label": "Repository", "cnt": 1}]
$ cgc query "MATCH (n:File) RETURN count(n)"   → 0
$ cgc query "MATCH (n:Function) RETURN count(n)" → 0
$ cgc query "MATCH (n:Class) RETURN count(n)"  → 0
$ cgc query "MATCH (a)-[r]->(b) RETURN type(r) AS rel, count(*) AS cnt" → []
```

fixture 含可解析的 Python（`app.py`：`handler_a` 调用 `helper_b`，`TinyService` 类）与
TypeScript（`src/gateway.ts`：`entryPoint` 调用 `routeTo`，`Gateway` 类），但图谱里没有任何
File/Class/Function 节点与 CALLS 边。**A01（真实调用边）、A02（TS 事实）、A18 全部阻塞**。

### B3：数据库非按工作区隔离

默认 `database: falkordb` 实际打开**全局**嵌入式 Kuzu DB
（`%USERPROFILE%\.codegraphcontext\global\db\kuzudb`）。不同工作区共用同一物理库，
`A03` 要求的"实际 DB 路径独立"不成立；规格 §5.2 要求按 generation 隔离的独立 context，
G0 未发现可用的每仓库独立 DB 配置开关（`contexts/` 配置存在但未验证到独立文件路径生效）。

### B4：其他观察（不阻塞 AW 侧，但记录）

- `cgc doctor` 在 GBK 控制台崩溃（rich console 编码），诊断不可用。
- `cgc stats` 输出含 emoji，GBK 控制台同样崩溃（`PYTHONUTF8=1` 可绕过显示问题）。
- MCP SSE（`/api/v1/mcp/sse`）传输层可用（200 + event-stream），但 stdio 子进程管道在
  本 harness 下写入失败，未完成端到端 MCP 工具验证。

## 修正方案（按优先级）

1. **向 CGC 上游反馈 B1/B2**（gateway 后台索引不推进、索引无事实节点）——在修复前，
   AW 侧只把 CGC 当"不可用"处理，`codegraph_status` 返回真实 unavailable 状态。
2. 若必须继续：**AW 侧以 CLI 子进程（`cgc index <snapshot>` + `cgc query`）作为
   provider 实现**（进程内循环可跑完索引），并接受 B2 的"无事实"后果——画布只能展示
   Repository 级节点，**不满足 A01**，因此不作为 V1 交付，仅保留扩展位。
3. 隔离（B3）：在 CGC 支持 per-context 独立 DB 路径并经 fixture 验证前，**不启用**
   真实多工作区索引；单工作区也只允许受控快照。

## AW 侧已建设（不受阻塞）

- `src/agent_workbench/codegraph/`：provider Protocol、契约模型、snapshot、normalize、
  固定查询模板（按 G0 实测 schema 编写，`Repository` 标签已知）。
- `application/services/canvas.py` + `storage/canvas_repository.py` + Migration 27：
  画布文档/视图/操作幂等/索引代次，全部以 provider Protocol 注入；测试用**显式标注的
  fake provider** 验证 AW 侧状态机、CAS、授权与重放，真实集成测试在 CGC 修复后补跑。
- REST `api/routers/canvas.py` + 事件目录登记。

## 未解决问题清单

| ID | 现象 | 影响 | 建议 |
|---|---|---|---|
| B1 | gateway 后台索引 pending 不推进 | A04/A05 无法真实完成 | 上游修复；AW 侧不得伪造 ready |
| B2 | 索引后无 File/Class/Function 事实 | A01/A02/A18 阻塞 | 上游修复；期间画布最多 Repository 级 |
| B3 | 全局 Kuzu DB，非工作区隔离 | A03 隔离不成立 | 等待 per-context DB 验证 |
| B4 | doctor/stats GBK 崩溃 | 诊断不便 | 设置 PYTHONUTF8=1 绕过显示 |

复现命令见 `scripts/validate_cgc_g0.py`、`scripts/make_cgc_fixtures.py`（fixture 不入库）。