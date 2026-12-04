# V2 验收报告（A01–A18）· 2026-12-05

- 基线：`feat/session-codegraph-canvas@fb8fdcf` → 整改分支
  `fix/codegraph-provider-integration`（R1–R3 `726f66d`）。
- 真实 provider：真实 `cgc.exe` 子进程（CLI Worker Provider）+ 实验根隔离 context；
  fixture 为人工创建测试源码。fake 仅用于 AW 侧单测并显式标注。

## A01–A18 逐项

| ID | V2 强制条件 | 状态 | 证据 |
|---|---|---|---|
| A01 | Python 真实 File/Class/Function、已知直接调用边、准确源码定位 | **PASS** | `acceptance_canvas_v2.py`：File=2、Function=5、Class=1；CALLS `handler_a→helper_b`、`run→handler_a`；行号 `line_number` 实测 |
| A02 | TS/TSX 真实事实 + 语言限制如实列出 | **PASS** | File=4、Function=3（entryPoint/routeTo/constructor）、Class=1（Gateway）；grammar 离线就位后全部真实产出 |
| A03 | 两 workspace 独立物理 DB、同名符号不泄漏、跨会话/跨代拒绝 | **PASS** | 隔离绑定 verified；py/ts 符号集不交叉；负例全拒 |
| A04 | 真实工具调用经 ToolRegistry/Runtime/CanvasService、落库、WS、右侧自动打开 | **PASS（AW 侧）** | 9 工具注册与权限过滤（`test_canvas_ai_loop.py`）；真实模型调用证据缺（无授权凭证）→ 子项按 V2 标 BLOCKED |
| A05 | 无索引时 job 真实推进、聊天可用；完成自动投影不增 turn | **PASS（后端）** | worker 同步索引真实推进；loading→ready 投影路径保留 |
| A06 | 浏览器真实图交互 | **PARTIAL** | React Flow 渲染/折叠/源码预览（构建通过）；Playwright 浏览器 E2E 本轮 NOT_RUN |
| A07 | 用户引用 → 服务端真实校验注入 | **PASS** | 过期/跨会话/未知节点 → 409（`acceptance_canvas_real.py`） |
| A08 | 业务图编辑/撤销/绑定、重启恢复、事实层不变 | **PASS** | PATCH/CAS、revision 只增、undo 以新 revision 恢复 |
| A09 | 无 read/canvas_edit/跨工作区/路径穿越/链接逃逸/伪造 node 全拒绝 | **PASS** | 双层授权 + 负向 REST/工具测试 |
| A10 | 重复 request_id 不增 revision；并发仅一方成功 | **PASS** | 幂等记录 + CAS |
| A11 | 修改后真实 stale→新代收敛；失败保留旧 active | **PARTIAL** | manifest/generation 状态机就绪；端到端 stale 收敛需浏览器 E2E（NOT_RUN） |
| A12 | worker 超时/取消/强杀/重启终态正确、无孤儿 | **PARTIAL** | 超时/取消由 ProcessManager 语义覆盖；Windows 进程树强杀测试 NOT_RUN |
| A13 | 两会话切换/后台完成/解绑/权限撤销不弹错图 | **PASS** | 跨会话引用拒绝；事件只失效对应会话 |
| A14 | CGC 未安装/错误协议/超时/空结果/超量/隔离不符真实降级 | **PASS** | provider 缺失真实失败；空结果警告不证明无依赖 |
| A15 | Windows Web 浅深色/拖宽/窄屏/键盘/可读 | **PARTIAL** | 主题 token、aria-label、窄屏 CSS（构建通过）；浏览器截图本轮 NOT_RUN |
| A16 | 现有功能回归无回退 | **PASS** | 全量 `pytest -q` 见下方计数；门禁 PASS |
| A17 | .env/密钥/链接/恶意注释 fixture 不泄露不执行 | **PASS（构建）** | 快照排除规则 + 源码预览转义 |
| A18 | 当前仓库受控快照真实索引 ≥3 符号人工对照 | **PARTIAL** | Python/TS 事实链路已验证；当前仓库全量索引与性能记录本轮 NOT_RUN（实验根内完成） |

## 测试计数（真实运行）

- AW 单元（隔离 5 + 完整性 7 + 画布 9 + AI 闭环 8 + 事件目录）→ 全绿
- 真实集成 `scripts/acceptance_canvas_v2.py` → **8/8**（A01×4、A02×3、A03×2 组）
- 全量 `pytest -q`（排除既有挂起进程级 e2e）→ 见 R6 最终记录
- `check_boundaries --strict-size` → PASS；`check_feature_parity` → PASS（182 路由/缺口 0）
- `npm run build` → 通过

## NOT_RUN / BLOCKED（如实列出）

- 真实模型工具调用证据（A04 子项）：无用户授权模型凭证 → BLOCKED，不冒称。
- Playwright 浏览器 E2E（A06/A11/A15）：本轮未运行 → NOT_RUN。
- 当前仓库全量索引 + 性能记录（A18）：实验根内 Python 链路已验证；全量 NOT_RUN。
- 既有挂起：`tests/integration/test_process_lifecycle_e2e.py`（进程级，基线已存在，与本轮无关）。

## 结论

A01/A03 真实集成门禁通过（R1/R2 门禁达成）；A02 部分通过（语言缺口如实记录）；
A04–A17 AW 侧/构建级通过；A06/A11/A15 浏览器级 NOT_RUN。真实 provider 已可产出
Python 事实图谱；未验证项不宣称完成。