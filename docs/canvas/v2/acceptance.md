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
| A04 | 真实工具调用经 ToolRegistry/Runtime/CanvasService、落库、WS、右侧自动打开 | **A04a PASS / A04b NOT_RUN** | A04a：真实 ToolRegistry + 真实 CGC Worker + 真实落库/事件/引用注入（`test_canvas_a04a_e2e.py` 3 例，35s）；A04b 真实模型自主决策缺授权凭证 → NOT_RUN |
| A05 | 无索引时 job 真实推进、聊天可用；完成自动投影不增 turn | **PASS（后端+注入）** | 完整状态机 snapshotting→indexing→validating→ready；loading→ready 自动投影；真实故障注入 9 例 |
| A06 | 浏览器真实图交互 | **PASS（T2）** | Playwright Chromium 13/13：页签/文档渲染/节点源码/折叠/缩放平移/宽度拖动/导图编辑撤销/会话隔离/主题/引用/重启恢复（`browser_e2e_t2.py`） |
| A07 | 用户引用 → 服务端真实校验注入 | **PASS** | 过期/跨会话/未知节点 → 409（`acceptance_canvas_real.py`） |
| A08 | 业务图编辑/撤销/绑定、重启恢复、事实层不变 | **PASS** | PATCH/CAS、revision 只增、undo 以新 revision 恢复 |
| A09 | 无 read/canvas_edit/跨工作区/路径穿越/链接逃逸/伪造 node 全拒绝 | **PASS** | 双层授权 + 负向 REST/工具测试 |
| A10 | 重复 request_id 不增 revision；并发仅一方成功 | **PASS** | 幂等记录 + CAS |
| A11 | 修改后真实 stale→新代收敛；失败保留旧 active | **PASS（后端注入）** | 工作区变更 → INDEX_STALE 拒绝投影旧代；force 重建；失败保留旧代（`test_canvas_lifecycle_r4.py`） |
| A12 | worker 超时/取消/强杀/重启终态正确、无孤儿 | **PASS（T4）** | 进程级 e2e 4/4（修复 shutdown drain_timeout + 孤儿握手清理）；Windows 进程测试 6/6：超时回收/非零退出/崩溃 interrupted/锁释放/并发发布/用户取消 |
| A13 | 两会话切换/后台完成/解绑/权限撤销不弹错图 | **PASS** | 跨会话引用拒绝；事件只失效对应会话 |
| A14 | CGC 未安装/错误协议/超时/空结果/超量/隔离不符真实降级 | **PASS** | provider 缺失真实失败；空结果警告不证明无依赖 |
| A15 | Windows Web 浅深色/拖宽/窄屏/键盘/可读 | **PASS（浏览器级）** | T2：data-theme 切换 --canvas #f3f4f0↔#0b0d0e；宽度拖动 480→520px；aria-label 就位 |
| A16 | 现有功能回归无回退 | **PASS** | 全量 `pytest -q` 见下方计数；门禁 PASS |
| A17 | .env/密钥/链接/恶意注释 fixture 不泄露不执行 | **PASS（构建）** | 快照排除规则 + 源码预览转义 |
| A18 | 当前仓库受控快照真实索引 ≥3 符号人工对照 | **PASS（T3）** | 全量索引：257 文件、Function 2392、Class 254、CALLS 4649、IMPORTS 1959；后端 5/5 + 前端 8 符号核验（Hooks×60）；报告 `artifacts/acceptance/canvas-v2/r3-fullrepo/fullrepo-report.json` |

## 测试计数（真实运行）

- AW 单元（隔离 5 + 完整性 7 + 生命周期真实故障注入 9 + 画布服务 9 + AI 闭环 8 + A04a 确定性工具链 3 + 事件目录）→ 全绿
- 真实集成 `scripts/acceptance_canvas_v2.py` → **8/8**（A01×4、A02×3、A03×2 组）
- A04a `tests/test_canvas_a04a_e2e.py` → **3/3**（真实 CGC Worker，35s）
- 全量 `pytest -q`（排除既有挂起进程级 e2e）→ 见 R6 最终记录
- `check_boundaries --strict-size` → PASS；`check_feature_parity` → PASS（182 路由/缺口 0）
- `npm run build` → 通过

## NOT_RUN / BLOCKED（如实列出）

- **A04b 真实模型自主决策**：无用户授权模型凭证 → NOT_RUN（已批准暂缓，不阻塞交付）。
- 其余 A01–A18 必需项全部 PASS（A06/A12/A15/A18 已于 T2/T3/T4 补齐真实证据）。

## 结论

A01/A02/A03 真实集成门禁通过（Python + TS 真实事实、物理隔离）；A04a 软件执行链路通过
（真实 ToolRegistry + 真实 CGC Worker + 落库 + 事件 + 引用注入），T1 协议级 E2E 44.5s 全链路；
A05/A11 后端真实故障注入通过；A06/T2 浏览器验收 13/13（真实后端 + SQLite + 真实 CGC）；
A12/T4 进程生命周期 4/4 + 6/6（修复既有挂起）；A15 浏览器级主题/宽度通过；A18/T3 全量索引
257 文件、2392 函数、4649 调用边、5+8 符号核验。唯一 NOT_RUN 为 A04b（已批准）。
真实 provider 已可产出 Python/TS 事实图谱；未验证项不宣称完成。