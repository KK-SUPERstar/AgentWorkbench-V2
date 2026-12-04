# CodeGraph Canvas V2 最终收口报告（T6，基线 d3f4442 之后）

日期：2026-12-05。分支：`fix/codegraph-provider-integration`（未合并 main）。

## A01–A18 验收矩阵

| ID | 条件 | 状态 | 证据 |
|---|---|---|---|
| A01 | Python 真实 File/Class/Function、调用边、源码定位 | **PASS** | `scripts/acceptance_canvas_v2.py`：File=2、Function=5、Class=1；CALLS handler_a→helper_b、run→handler_a；`line_number` 实测 |
| A02 | TS/TSX 真实事实 | **PASS** | File=4、Function=3（entryPoint/routeTo/constructor）、Class=1（Gateway）；grammar 离线就位 |
| A03 | 两 workspace 物理隔离、同名不泄漏 | **PASS** | 隔离绑定 verified；py/ts 符号集不交叉；负例全拒（`test_codegraph_isolation.py` 5 例） |
| A04a | 软件执行链路（ToolRegistry/Runtime/落库/WS/画布） | **PASS** | `test_canvas_a04a_e2e.py` 3/3：真实 ToolRegistry + 真实 CGC Worker + 落库 + 事件 + 引用注入 |
| A04b | 真实模型自主决策 | **NOT_RUN（已批准暂缓）** | 无授权模型凭证；不阻塞交付 |
| A05/A11 | job 状态机、原子发布、失败保留旧代、stale | **PASS** | `test_canvas_lifecycle_r4.py` 9/9 真实故障注入 |
| A06/T2 | 浏览器真实交互 | **PASS** | `scripts/browser_e2e_t2.py` **13/13**（Playwright Chromium + 真实后端 + SQLite + 真实 CGC）：页签、文档渲染、节点源码、折叠保存、缩放平移（viewport transform）、宽度拖动 480→520、业务导图新建/编辑/撤销、会话隔离、浅深色主题、节点引用、重启恢复；截图 `artifacts/acceptance/canvas-v2/t2/screenshots/` |
| A07 | 用户引用 → 服务端校验注入 | **PASS** | 过期/跨会话/未知节点 → 409（`acceptance_canvas_real.py`） |
| A08 | 业务图编辑/撤销/重启恢复 | **PASS** | PATCH/CAS、revision 只增、undo 以新 revision 恢复；浏览器 E2E revision 2→3→4 |
| A09 | 无 read/canvas_edit/跨工作区/路径穿越全拒绝 | **PASS** | 双层授权 + 负向 REST/工具测试 |
| A10 | 重复 request_id 幂等、并发 CAS | **PASS** | 幂等记录 + CAS；视图保存幂等验证 |
| A12/T4 | worker 超时/取消/强杀/重启、无孤儿 | **PASS** | `test_process_lifecycle_e2e.py` 4/4（修复 shutdown drain_timeout + 孤儿握手清理）；`test_windows_process_lifecycle_t4.py` 6/6（超时回收、非零退出、崩溃 interrupted、锁释放、并发发布、用户取消） |
| A13 | 两会话切换/解绑/权限撤销不弹错图 | **PASS** | 跨会话引用拒绝；事件只失效对应会话 |
| A14 | CGC 缺失/协议/超时/空结果真实降级 | **PASS** | provider 缺失真实失败（CGC_UNAVAILABLE）；空结果警告不证明无依赖 |
| A15 | 浅深色/拖宽/窄屏/键盘/可读 | **PASS（浏览器级）** | T2：data-theme 切换 --canvas #f3f4f0↔#0b0d0e；宽度拖动；aria-label 就位 |
| A16 | 现有功能回归无回退 | **PASS** | 全量 pytest（见下） |
| A17 | .env/密钥/恶意注释不泄露不执行 | **PASS** | 快照排除规则 + 源码预览转义 |
| A18/T3 | 当前仓库全量索引 ≥5+5 符号 | **PASS** | 见性能报告 |

## 全量索引性能报告（T3）

- 快照：后端 143 文件（Python）+ 前端 114 文件（TS/TSX，含 75 个 .tsx）= **257**
- 覆盖率：**100%**（257/257 入库）
- 节点：**File 257、Function 2392、Class 254**
- 边：**CALLS 4649、IMPORTS 1959**
- 索引时间：**1556.2s**（26 分钟，257 文件）
- DB 体积：**144.12 MB**（Kuzu）
- 查询延迟：Function 样本 **3.25–4.06s**、CALLS 样本 **3.42–4.89s**（含 CLI 子进程冷启动）
- 符号人工核验：后端 5/5（RuntimeManager/SessionWorker/CanvasService/ExecutionPipeline/ToolRegistry）；
  前端 8 个（App、createQueryClient、useSessionMetrics/useGroups/useEdges 等 Hooks×60、request、getToken、WsClient）
- TSX React 组件/Hooks/模块导入/静态调用边均真实产出；动态调用未伪造

## 模型协议级 E2E 证据（T1）

`tests/test_canvas_protocol_e2e.py`：用户自然语言 → Runtime 真实 HTTP 请求 Fake LLM →
流式 Tool Call（codegraph_index → canvas_open）→ 真实 CGC 图谱落库 → 文档 ready →
第二轮用户消息携带节点引用 → Fake LLM 收到含引用的真实上下文（44.5s）。

## Windows 进程生命周期报告（T4）

- 挂起根因（既有）：`AppService.shutdown()` 不接受 `drain_timeout` → TypeError + teardown 挂起；
  `_cleanup_stale_handshakes` 从未实现 → ImportError。均已修复。
- 超时 kill 回收（owner 语义）、非零退出 fail-closed、崩溃 interrupted（不伪造 ready）、
  DB 锁释放（索引后真实可查询）、新旧 generation 并发发布（两代保留）、用户取消。
- 只操作测试自建进程；未触碰用户数据库与其他应用进程。

## 离线部署（T5）

- `install_cgc_offline.ps1`：独立 venv → 锁定依赖 → grammar 归档 v1.29.0（23,231,098 字节）
  → SHA-256 `EF6F92397F3807022FD92B7A338DD74EA8B0454429F5D032544E819F6F04364D`
  → 解压 → `cgc --version`/`context list` 自检。
- 空白环境重部署：`%TEMP%\aw-blank-cgc-venv` 全新 venv **PASS**（报告
  `artifacts/acceptance/canvas-v2/t5/blank-env-report.json`）。
- `check_cgc_grammar.ps1` 启动前检测 rc=0（READY：python/typescript/tsx grammar + SHA-256）。
- 许可证记录：`docs/canvas/v2/dependency-lock.md`。

## 回归与门禁

- 全量 `pytest -q`（含进程级 e2e，不再排除）：**701 passed / 0 failed**（610s）
- `check_boundaries --strict-size`：PASS（服务层无 SQL）
- `check_feature_parity`：PASS（182 路由/缺口 0）
- `npm run build`（web）：通过（T2 修复后重建）

## 交付物清单

- 本报告：`docs/canvas/v2/final-report-t6.md`
- 全量索引报告：`artifacts/acceptance/canvas-v2/r3-fullrepo/fullrepo-report.json`
- 浏览器截图：`artifacts/acceptance/canvas-v2/t2/screenshots/`（01–08）
- T2 报告：`artifacts/acceptance/canvas-v2/t2/report.json`
- T5 报告：`artifacts/acceptance/canvas-v2/t5/blank-env-report.json`
- 依赖锁定：`docs/canvas/v2/dependency-lock.md`、`docs/canvas/v2/grammar.sha256`
- 离线部署说明：`docs/canvas/v2/offline-deployment.md`

## Git 提交清单（本轮 T1–T5，基线 d3f4442 之后）

| 提交 | 内容 |
|---|---|
| `104fae3` | T1 模型协议级 E2E（Fake LLM HTTP → Runtime → 真实工具 → CGC → 引用注入） |
| `98ff533` | T2 浏览器 E2E 修复 + 验收 13/13（React 无限渲染/折叠/宽度/视图 SQL） |
| `8c39936` | T4 进程生命周期修复（shutdown drain_timeout + 孤儿握手清理） |
| `de258ae` | T5 grammar 离线部署工程化（安装/校验/探针/文档/许可证） |
| `3e4636e` | E2E fixture 隔离修复（tmp_path 独立 fixture，消除跨测试污染） |

## 回滚方案

- 本轮所有修复均为独立提交；`git revert 104fae3 de258ae 8c39936 98ff533`（按序）可整体回滚。
- 前端修复（CanvasPanel/CodeGraphView/RightDock/store）随 `98ff533`；revert 该提交后
  需在 `web/` 重新 `npm run build`。
- 进程 e2e 修复（service.py/server.py）随 `8c39936`；revert 后进程级挂起回归（既有问题）。
- 数据均为测试自建（tmp_path / 实验根），无用户数据库改动。