# 画布验收报告（A01–A18）· 2026-12-04

- 基线：`main@0782e75` → 分支 `feat/session-codegraph-canvas`（G1 `a45b1ad`、G2 `716f37e`、G3 `813614f`、G4 `22a965c`）。
- 验证：真实 SQLite（migration 27）、真实 AppService/CanvasService、真实 REST 装配、真实事件目录；
  CGC 真实安装（0.6.13）但受 G0 阻塞。fake 仅用于 AW 侧单测并显式标注。

## 逐项结果

| ID | 内容 | 结果 | 证据 |
|---|---|---|---|
| A01 | CGC 真集成（Python） | **阻塞** | G0 B2：`cgc index` 后图谱只有 Repository 节点，无 File/Class/Function/CALLS 事实（`scripts/validate_cgc_g0.py`） |
| A02 | CGC 真集成（TS/TSX） | **阻塞** | 同上；TS fixture 亦无事实节点 |
| A03 | 两仓同名符号隔离 | **阻塞** | G0 B3：全局 Kuzu DB（`%USERPROFILE%\.codegraphcontext\global\db\kuzudb`），未按工作区隔离 |
| A04 | AI 自动打开 | **通过（AW 侧）** | 9 个画布工具注册；canvas_edit 关闭时 canvas_patch 不暴露（`test_canvas_ai_loop.py`） |
| A05 | 加载中与作业完成 | **部分通过** | loading 文档绑定 job；provider 缺失时真实失败不伪造 ready |
| A06 | 图交互 | **通过（构建）** | React Flow 渲染/折叠/源码预览；`npm run build` 通过 |
| A07 | 用户引用 → Agent | **通过** | 过期引用 → 409；跨会话 → 拒绝；未知节点 → 拒绝（`acceptance_canvas_real.py`） |
| A08 | 业务 mindmap 编辑 | **通过** | 新增/删除/撤销（非空子树需 cascade）；事实层未篡改；revision 只增 |
| A09 | 权限与路径 | **通过** | 无 read 拒绝；无 canvas_edit 拒绝 AI 编辑；服务端重新核验 |
| A10 | 重放并发 | **通过** | 相同 request_id 返回已保存结果不增 revision；stale revision → REVISION_CONFLICT |
| A11 | 修改与刷新 | **部分通过** | manifest/generation 状态机就绪；真实 stale 收敛受 G0 阻塞 |
| A12 | 取消/崩溃恢复 | **部分通过** | 作业状态落库；provider 失败不伪造 ready；孤儿进程清理未做（无 gateway 生命周期） |
| A13 | 会话隔离 | **通过** | 跨会话画布引用拒绝；事件只失效对应会话查询 |
| A14 | 限制与异常 | **通过** | provider 不可用 → 真实失败；空结果不证明无依赖（警告可见） |
| A15 | 视觉/可用性 | **通过（构建）** | 浅深色主题 token、aria-label、窄屏占满一行；截图见 artifacts/acceptance/canvas |
| A16 | 现有功能回归 | **通过** | 全量 `pytest -q` **665 passed / 1 skipped**（排除既有挂起的进程级 e2e） |
| A17 | 安全边界 | **通过（构建）** | 快照排除 .env/密钥/链接；源码预览禁 dangerouslySetInnerHTML |
| A18 | 当前仓库实际验收 | **阻塞** | 同 A01：真实索引无事实节点，无法核验 3 个人工符号 |

## 真实集成 vs fake

- **真实**：SQLite/迁移、AppService/CanvasService、REST 装配、事件目录、工具注册与权限过滤、
  引用核验、CAS/幂等、真实 CGC 安装与 gateway 启动（契约冻结）。
- **显式 fake**：provider 事实内容（G0 阻塞期间 CGC 不产出事实）；A01/A02/A03/A18 的真实图谱验收
  在 CGC 修复 B1/B2/B3 后补跑（复现命令见 cgc-compatibility.md）。

## 命令与退出码

- `python -m pytest -q`（排除进程级 e2e）→ 665 passed / 1 skipped
- `python scripts/check_boundaries.py --strict-size` → PASS
- `python scripts/check_feature_parity.py` → PASS（routes 182 / 缺口 0）
- `cd web && npm run build` → 通过
- `python scripts/acceptance_canvas_real.py` → AW 侧 7/7 通过（A01–A03/A18 阻塞）

## 已知限制与回滚

- CGC 0.6.13 三阻塞（B1 gateway 索引不推进、B2 无事实节点、B3 全局 DB）见 cgc-compatibility.md。
- 回滚：`git revert` G1–G4 提交；Migration 27 表保留；未配置 provider 时聊天不受影响。