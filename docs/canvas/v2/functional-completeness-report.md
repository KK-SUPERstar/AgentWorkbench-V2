# CodeGraph Canvas 功能一致性整改报告（P0-01~P0-06）

分支：`fix/canvas-functional-completeness`（基线 main@00f7bdd，未合并 main）
日期：2026-12-05

## 提交清单

| 提交 | 内容 |
|---|---|
| `44da992` | P0-01 真实关系传输 + 并发隔离（normalize 边透传、节点 ID 一致、按 generation 路由 context） |
| `dcc7856` | P0-02 占位工具补齐（search/relations/expand 真实 Provider 查询 + REST）+ P0-03 异步索引（受理即返回 queued、后台 Worker、loading 快返、自动投影） |
| `9473120` | P0-04 系统级画布工具策略 + P0-05 前端真实交互（搜索/展开/上下游查询，零模型请求） |
| `75f6a26` | 测试适配异步契约 + P0-06 真实浏览器验收 9/9 证据 |

## P0-01 真实关系传输

**根因**（三层断层）：
1. `normalize()` 恒返回 `edges: []`——CALLS/IMPORTS 在投影时被丢弃，浏览器画布永远没有连线；
2. function 节点 id 用 relative_path 重算、与边端点（全路径）哈希不一致——边永远匹配不到节点；
3. 共享 Worker 单 context——并发工作区索引/查询互相覆盖（串库）。

**修复**：
- normalize 透传 edges（kind 保留 calls/imports/contains）；
- 节点 id 直接沿用 project 已生成的 id（统一 `_node_id(ws,kind,path,name)` 规则）；
- Worker 按 generation 维护 context 注册表，project/_rows 按 generation_id 路由。

**实测**：P0-06 浏览器 CALLS 边渲染 edges=2（修复前 0）；并发两工作区符号集零交叉。

## P0-02 占位工具补齐

- `codegraph_search`：真实子串匹配（Function/Class/File）——此前返回固定空 results 冒充成功；
- `codegraph_relations`：真实 CALLS 邻接 BFS（callers/callees/impact，深度≤3、数量限制）——此前返回空 relations + "G0 阻塞"；
- `canvas_expand`：真实邻域子图并入画布（节点展开新增真实关联）——此前返回占位 note。

**实测**：搜索 handler_a 返回真实结果；展开节点 8→12（真实新增）。

## P0-03 真正异步索引

- `request_index` 受理即返回 `queued` + job_id（秒级），索引由独立后台 Worker（`_run_index_job`
  asyncio 任务）执行——不占用 Agent 轮次，不要求循环轮询；
- `canvas_open` 秒级返回 loading 文档 + 立即 `canvas.opened` 事件（open_intent=true）；
- 索引完成 → 原子发布 → 自动投影 ready + `canvas.updated`（无需新增 Agent 轮次）；
- 修复 `_materialize_pending` 漏 `await provider.project`。

**实测**：canvas_open <5s 返回 loading；索引后台完成后自动 ready。

## P0-04 系统级画布工具策略

agent_builder 统一注入 Canvas Tool Policy（无需每 Agent 单独配置）：
普通聊天绝不自动索引/开画布；用户要看结构/调用/影响范围时优先画布工具
（codegraph_index 一次 → canvas_open 绑定 job_id 秒级 loading → expand/search/relations）。

## P0-05 前端真实交互

- CanvasPanel 真实搜索（`canvas/search` REST，符号/文件子串匹配）；
- CodeGraphView 节点展开（`canvas expand` REST，新增真实关联节点）+ 上下游调用查询
  （`relations` REST，callers/callees）；
- 右侧面板隐藏时 canvas.opened（open_intent=true）自动开画布（既有 dispatcher 保留）；
- 所有手动查看/查询/展开/缩放/拖动均不启动模型推理。

## P0-06 验收（真实 CGC + 真实后端 + Playwright，9/9）

| # | 验收项 | 结果 |
|---|---|---|
| 1 | 索引未完成时右侧 loading 画布已显示 | PASS（秒级） |
| 2 | Agent 轮次与索引独立（open 秒级返回，轮次不阻塞） | PASS |
| 3 | 索引完成后画布自动更新（无需新增轮次） | PASS |
| 4 | 真实函数调用边浏览器可见 | PASS（edges=2） |
| 5 | 搜索指定函数返回真实结果 | PASS（handler_a） |
| 6 | 展开节点新增真实关联节点 | PASS（8→12） |
| 7 | 手动操作期间模型 API 请求增量 | PASS（0 次） |
| 8 | 普通聊天不触发索引/画布 | PASS（工具策略注入 + 零请求） |
| 9 | 不同工作区并发查询不串库 | PASS（符号集零交叉） |

证据：`artifacts/acceptance/canvas-v2/p06/`（report.json + 截图 01-loading/02-ready-edges/03-expanded）。

## 回归

- 画布全量（service/AI 闭环/生命周期 R4/A04a/协议级）：**30 passed / 0 failed**
- 前端构建（tsc + vite）：通过
- 既有进程级 e2e、隔离/完整性测试：不受影响（context 路由向后兼容）

## 保留的架构

数据库（Migration 27）、权限（canvas_edit 独立开关）、进程隔离（CLI 子进程）、
原子发布（publish_generation 同事务）、事件目录（canvas.opened/updated）均未改动。