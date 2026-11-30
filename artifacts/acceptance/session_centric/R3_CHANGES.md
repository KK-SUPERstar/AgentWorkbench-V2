# R3 变更清单（监督复核用）

范围：多协作拓扑呈现、同 Agent 多会话/多协作的 delivery 归属与 trace 链、拓扑 UI 冒烟。

## R3-1 同一对会话的多条协作边不再被全局去重

文件：`src/agent_workbench/ui/topology_v2.py` `TopologyView.build()` 约 382-408 行
- 去重键从“源/目标会话”改为 `(collaboration_id, source, target)`；同一对会话参与两个协作时，
  两条协作边都会保留，不再被一个全局 `seen` 集合吞掉。
- `TopologyEdge` 增加 `lane` 参数（约 221 行），同一有序会话对的多条平行边按
  `lane_counts[(a, b)]` 递增偏移（约 382-406 行），curve 控制点 y 偏移 `lane * 18`。
- 边标签增加协作 id 后四位（约 272 行），可区分同一对会话上的不同协作。
- 标题副文案改为“会话数 / 协作数 / 有向边数”三计数（约 607-612 行）。

## R3-2 delivery 的任务、trace、因果链保持

文件：`tests/test_multi_collaboration.py` 新增
`test_multi_collaboration_delivery_keeps_task_trace_and_chain`（约 90 行）
- 同一个 Session A 同时参与 A-B、A-C 两个 active 协作，分别产生两个 turn。
- 两条 delivery 分别保留各自 `task_id`、`trace_id`、`chain_depth=1`；B 回复 A 的 delivery
  `chain_depth=2`，不会串到另一个协作。
- 与 `test_manager_accepts_same_session_in_two_collaborations`、
  `test_signal_hub_isolates_two_collaborations_of_one_session` 共同覆盖“通信关系并行、
  任务/trace 不混线”。

## R3-3 拓扑 UI 冒烟

脚本：`artifacts/acceptance/session_centric/topology_smoke.py`
- 真实 `TopologyPage(service)`、offscreen Qt；3 个 Session、2 个 active 协作、
  每协作双向两条边。
- 结果：`NODES 3`、`EDGES 4`、
  `TOPOLOGY_SMOKE_OK 3 4 3 个会话 · 2 个协作 · 4 条有向边`。
- 断言：节点 3、边 4、两条协作 id 均存在、同对会话 lane 为 0/1、副标题计数正确。

## 测试

- `tests/test_multi_collaboration.py`：`4 passed in 6.03s`。
- 全量基线沿用 R2 修复后的 `108 passed`；R3 只改 UI 与测试，未改 runtime。
- 边界：拓扑仍是“Session 节点 + 每协作平行边”，未升级为每协作独立图层；R4 已补
  节点协作数徽标、无显式边多成员协作守卫、lane 22px。真实桌面拖动、缩放、连线交互留 R5。
