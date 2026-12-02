# Session-Centric R6 收尾与最终验收

日期：2026-11-30。仓库 `G:\AgentWorkbench`，分支 `main`。本批只补验收证据、文档与 Git 收尾，不改运行时语义。

> 监督复核状态：R6 首轮裁决不通过（B1 PROGRESS 过期、B2 patch 缺二进制、C1 快照 CRLF）；三项阻塞修复后，独立监督 Agent 已于 2026-11-30 复验通过。最终结论：**R0–R6 通过，五项已知边界未验收**。首轮问题与修复过程保留在下方，作为审计记录。

## 1. 决策与范围确认

- AgentProfile 是可复用配置层；Session 创建时冻结 `agent_snapshot`，可显式覆盖模型、提示词、工具配置；权限默认只能收紧，提升走独立授权。
- 同一 Session 支持多个独立 active 协作、多个订阅来源；同一 Agent 的不同 Session 可互相通信。通信关系并行，Turn 仍由 `SessionWorker` 统一队列串行。
- 默认 Observe；Wake 必须显式授权，并有事件过滤、冷却、批处理、优先级、限流、预算与链深控制。
- 默认会话记忆隔离；Agent/Workspace/协作级共享记忆需显式授权。
- 每个旧 Session 生成独立 Legacy Agent，不自动合并。
- UI 以会话为中心，Agent 只是配置资源。
- 保留现有 Runtime、SessionWorker、EventBus、Delivery 与通信表；通信拓扑用通用有向图表达单向、双向、广播、汇聚、循环、网状。

## 2. 批次结果

| 批次 | 内容 | 结果 |
|---|---|---|
| R0 | 基线、真实库 Migration 8、未提交代码快照 | 有条件通过；快照偏差按裁决 A 接受 |
| R1 | 冷协作领取、blocked 去重、连接状态词表、unarchive 语义 | 通过 |
| R2 | wake ledger 清理、冷却跨重启、priority、关键事件 journal、连接状态落库、跨订阅去重、按批唤醒 | 通过 |
| R3 | 多协作拓扑平行边、delivery trace/chain、拓扑冒烟 | 通过 |
| R4 | 会话中心命名、订阅创建/恢复、Wake/历史补读/Recovery 冒烟、回复 delivery 断言 | 通过 |
| R5 | 真实 Codex 单轮、多会话/多协作/自动唤醒/多轮、跨进程重启续读 | 有条件通过；R6 补长时间空闲与崩溃窗口 |
| R6 | 10 分钟空闲 soak、真实强杀恢复、文档、快照、Git | **通过（监督复验）** |

## 3. R6 补充验收

### 3.1 10 分钟空闲 Observe

脚本：`artifacts/acceptance/session_centric/real_idle_soak.py`
日志：`artifacts/acceptance/session_centric/idle_soak.log`

设置：同一 Session A 与 B 建立 active 协作，A 对 B 建 `observe` 订阅（未授权 Wake）；真实 Runtime 启动后空闲 600 秒。期间不发送任何用户 Turn，不触发来源事件。

结果：

```text
SOAK_START {"duration_s": 600, ..., "baseline": {"turns": 0, "messages": 0, "usage_rows": 0, "tool_calls": 0, "inbox": 0}}
SOAK_HEARTBEAT 60.3s/120.7s/180.9s/241.2s/301.8s/362.4s/422.5s/482.5s/542.5s: turns=0, adapter_instances=0, worker_count=2
SOAK_FINAL {"elapsed_s": 600.0, "turns": 0, "messages": 0, "usage_rows": 0, "tool_calls": 0, "inbox": 0, "worker_count": 2, "adapter_instances": 0, "model_events": 0}
IDLE_SOAK_OK 600.0
```

判定：`turns=0`、`messages=0`、`usage_rows=0`、`tool_calls=0`、`adapter_instances=0`、模型事件 0；SessionWorker 存在但从未创建 Adapter，未发起模型请求。满足“空闲监听不调用模型”。

### 3.2 真实崩溃窗口

脚本：`real_crash_phase1.py` → `real_crash_phase2.py`；phase1 为独立 Python 进程，Codex 回合进入 `running` 后由父进程 `taskkill /T /F` 强杀整棵进程树；phase2 在另一个 Python 进程打开同一隔离库。

日志：`artifacts/acceptance/session_centric/crash_recovery.log`；保留库：`C:\Users\admin\AppData\Local\Temp\aw_crash_b0f4fedf\workbench.db`。

```text
PHASE1_ENQUEUED sess_2255330e898e0231
PHASE1_TURN_RUNNING turn_6ed01c1f398cd516
PHASE2_BEFORE {"turns": 1, "status": "running"}
PHASE2_AFTER_START {"turns": 1, "status": "interrupted", "verification_count": 1, "adapter_instances": 0}
PHASE2_STABLE {"turns": 1, "status": "interrupted", "verification_count": 1, "running_or_queued": 0}
CRASH_RECOVERY_OK turn_6ed01c1f398cd516
```

直接查询保留库：

```json
[{"id":"turn_6ed01c1f398cd516","status":"interrupted","error":"应用上次退出时该轮次未完成，需人工确认","usage_json":null}]
[{"turn_id":"turn_6ed01c1f398cd516","reason":"crash_mid_turn","status":"pending","resolved_at":null}]
```

结论：强杀后启动将运行中 Turn 标为 `interrupted`，生成 `turn_verifications.pending`，Turn 总数不变、无 `running/queued`、无自动重放、无模型 Adapter 实例。等待人工核验。

## 4. 真实库与回归

- 真实库仍为 Migration 8；本轮补充验收全部使用隔离临时库，不写用户真实库。
- 全量测试与 `compileall` 结果：`109 passed in 49.61s`；`COMPILEALL_OK`。日志 `R6_pytest.txt`。
- 既有 R5 证据：Codex 单轮 `sess_8e9634457c0e7dbd / turn_0ceddc25dde1119a`；多会话 `sess_c9f0b4f69d929af6 / sess_18584755e9947d92 / sess_0967dc310dbdaa13`；跨进程 `turn_8a5af247e2f3476b`。

## 5. 已知边界（未冒充已验收）

- UI 复杂交互仍以 offscreen 冒烟为主；真实鼠标拖动拓扑、托盘、多窗口手工路径未自动化。
- 外部 Codex/Web 断线、重连、授权过期依赖 Adapter 上报；未做网络故障注入。
- `wake_ledger` 24h 清理未做长时运行；逻辑有单测。
- 拓扑仍是 Session 节点 + 每协作平行边，不是每协作独立图层。
- `idx_inbox_collab_event` 由 `InboxRepository.__init__` 在启动时创建，是临时兼容措施，未纳入 Migration 8；不改变 schema 版本，Migration 9 必须正式纳入迁移体系。
- DeepSeek 账号仍 402；真实成功回合使用本机 Codex ChatGPT 账号。

## 6. Git 与快照

- 功能提交：`61b937b feat(session-centric): add agent profiles, durable subscriptions, and collaboration graph`（178 files, +29100/-271）。
- 最终修复提交：本文件所在提交（`git log -1`）。
- 最终快照：`.snapshots/session-centric-final-20261130-111331/session-centric-final.zip`、`final.patch`、`manifest.sha256` 与 `README.md`，由最终 HEAD 生成；恢复方法和校验值见快照 README。
- 工作树提交范围：P6–P9 源码/测试/文档、Session-Centric 源码与测试、验收脚本与证据；排除 `.venv`、`.snapshots`、运行数据、真实数据库与含个人邮箱的未脱敏账号截图。


## 7. 监督阻塞修复（B1/B2/C1）

### B1 PROGRESS 过期状态

- 删除“P6 改动未提交”和硬编码旧提交，改为以 `git log -1` 为准。
<<<<<<< HEAD
- 当前阶段改为 P0–P9 通过（P5 三项待补测、P8 模型回合已真实通过）；修复阶段曾明确为 R0–R5 通过、R6 修复完成待复验，复验通过后已更新为 R0–R6 通过。
=======
>>>>>>> feature/web-frontend
- 当前阶段改为 P0–P9 通过（P5 三项待补测、P8 模型回合已真实通过）；修复阶段先保留 R6 待复验状态，复验通过后才更新为 R0–R6 通过。
- 阶段门禁新增 Session-Centric 行；修复阶段不提前写“通过”，复验后才更新为通过。

### B2 final.patch 缺二进制

- 使用 `git diff --binary --full-index 625c91e..<final-head> --output=final.patch` 重新生成。
- 在独立临时目录 `git apply --binary --check` 后实际应用，并用 `git write-tree` 与目标 HEAD tree 比对。
- 42 个二进制文件（PNG 等）全部包含在 patch 中，不再出现 `cannot apply binary patch`。

### C1 快照 CRLF

- 不再使用会触发换行转换的打包方式；按 `git ls-files` 从工作树逐文件读取原始字节写入 ZIP，保留 LF。
- ZIP 解压后逐文件 SHA256 与 HEAD blob 比对；`PROGRESS.md`、`runtime/subscriptions.py`、`R6_FINAL.md`、ADR 的 CRLF 计数为 0。
- 快照 README 记录基线、目标提交、恢复命令、SHA256、验证结果与排除目录。

## 8. 监督复验结论

2026-11-30，独立监督 Agent 对 B1/B2/C1 修复后的 HEAD 复验，结论为 **R6 通过，R0–R6 全部通过；五项已知边界未验收**。

- B1：`PROGRESS.md` 的旧提交、P6 未提交、P8 两处“联网后完成”待办均已清除；当前阶段与阶段门禁改为 R0–R6 通过，最近提交改为动态 `git log -1`。
- B2：`final.patch` 使用 `git diff --binary --full-index 625c91e..<final-head> --output=final.patch` 生成；42 个 `GIT binary patch` 块，独立克隆实际 apply 后 `write-tree` 与目标 HEAD tree 一致，278/278 文件。
- C1：ZIP 按 HEAD blob 原始字节写入，278/278 条目，与 `manifest.sha256` 全量 SHA256 匹配，文本 CRLF 为 0。
- 五项边界保持未验收：UI 复杂交互仍 offscreen 冒烟；外部 Adapter 断线未做网络故障注入；`wake_ledger` 24h 未长跑；拓扑未升级每协作独立图层；`idx_inbox_collab_event` 仍是启动时临时兼容措施，Migration 9 正式纳入迁移体系。
- 600 秒空闲 soak 只证明空闲不调用模型，不等同真实账号长期通信验收。
- 本节状态更新提交后，按同一流程重新生成补丁、ZIP、manifest 与快照 README；最终目标提交与校验值以快照 README 为准，避免收尾工件与 Git 提交循环依赖。
