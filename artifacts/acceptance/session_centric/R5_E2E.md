# R5 真实端到端验收记录

日期：2026-11-30。全部使用隔离临时数据库，不读写用户真实库；模型为真实 Codex（ChatGPT 账号
`codex-app-server`），不是 Mock。

## R5-1 真实模型单轮

脚本：`artifacts/acceptance/session_centric/real_codex_one_turn.py`

结果：

```text
SESSION sess_8e9634457c0e7dbd codex codex-app-server
TURN turn_0ceddc25dde1119a running None
TURN turn_0ceddc25dde1119a completed None
MESSAGES [{"role":"user",...,"content":"只回复两个字：收到。不要调用任何工具。"},
          {"role":"assistant","kind":"text","content":"收到"}]
SESSION_STATUS idle
```

结论：真实模型流式回合成功，消息落库，不是 402/失败路径。

## R5-2 同 Agent 多会话、跨 Agent 多会话、多协作、空闲监听、自动唤醒、持续多轮

脚本：`artifacts/acceptance/session_centric/real_multi_session_e2e.py`

本次运行关键输出：

```text
AGENT_PROFILE_FREEZE_OK sess_c9f0b4f69d929af6 sess_18584755e9947d92 sess_0967dc310dbdaa13
SUBSCRIPTIONS sub_5f29beb767426593 sub_7fe6efd1732ec44d
IDLE_LISTEN_NO_MODEL_CALL_OK
B_FIRST [('turn_8e1663e28ec8453a', 'completed', None)]
A_FIRST_WAKE [('turn_b38039e4b0ea1548', 'completed', 'sub_5f29beb767426593', 'collab_cced857a23387b9e')]
C_FIRST [('turn_f52b93e4786f401e', 'completed', None)]
A_WAKE_TURNS [('turn_b38039e4b0ea1548', ..., 'collab_cced857a23387b9e'),
              ('turn_56939f9a9ce223a2', ..., 'collab_d75fcc996deb61cb')]
A_CONNECTION connected
MULTI_COLLAB_WAKE_OK 2
B_SECOND [('turn_8e1663e28ec8453a', 'completed'), ('turn_963a5752bdf684ae', 'completed')]
A_SECOND_WAKE [... 3 个 completed subscription turns ...]
EVENT_WHILE_STOPPED 54
RESTART_CATCHUP_TURNS [... 4 个 completed subscription turns ...]
RESTART_CATCHUP_OK
```

覆盖：

- A、B 来自同一个 AgentProfile；C 来自另一个 AgentProfile；三个 Session 独立。
- AgentProfile 修改后，已创建 Session 的 `system_prompt` 快照不变。
- A 同时加入 A-B、A-C 两个 active 协作，两个订阅分别监听 B、C 的 `turn_finished`。
- 8 秒空闲期间 A 没有模型调用；B 完成后 A 自动唤醒并真实执行 Codex 回合；C 同理。
- B 第二次真实回合再次唤醒 A，验证持续多轮协作。
- A 的 `connection_state=connected`，不是伪造的固定值。

## R5-3 程序重启续读（两个独立 Python 进程）

脚本：`real_restart_phase1.py` → `real_restart_phase2.py`，使用同一隔离数据库，phase1 进程退出后
phase2 重新启动 RuntimeManager。

```text
PHASE1_B_TURN turn_0c4427eb60f5d643 completed None
PHASE1_CURSOR 0
PHASE1_LATEST 10
PHASE1_DONE C:\Users\admin\AppData\Local\Temp\aw_restart_jxszqpnw
PHASE2_SUB sub_5fc7df1e5a7c4509 cursor 0
PHASE2_A_TURNS [('turn_8a5af247e2f3476b', 'completed', 'evt_ab690b377a0f111b')]
PHASE2_CURSOR 10
PHASE2_OK
```

结论：phase1 内 B 的真实 `turn_finished` 已在 journal 中，订阅因暂停未消费；进程退出后，phase2
启用订阅并启动 Runtime，`RuntimeManager.start` 按持久游标自动追平，A 的真实 Codex 回合完成。

## R5-4 回归

- 全量：`109 passed in 42.88s`；compileall 通过。
- 新增 `test_runtime_start_catches_up_durable_events_after_process_gap`。
- 未完成边界：本轮是 Windows 桌面 Runtime + 真实 Codex，但 UI 交互仍以 offscreen 冒烟为主；
  真实鼠标拖动拓扑、托盘、多窗口手工操作没有自动化。外部 Codex/Web 适配器的真实断线/重连
  仍依赖 Adapter 上报，未做网络故障注入。

## R5-5 补充：真实崩溃窗口（R6 补齐）

监督复核指出 R5 原证据缺真实“运行中强杀 → pending 核验、不自动重放”。补测使用两个独立
Python 进程：phase1 启动真实 Codex 回合，进入 `running` 后由父进程 `taskkill /T /F` 强杀整棵
进程树；phase2 启动新 Runtime 读取同一隔离库。

```text
PHASE1_ENQUEUED sess_2255330e898e0231
PHASE1_TURN_RUNNING turn_6ed01c1f398cd516
PHASE2_BEFORE {"turns": 1, "status": "running"}
PHASE2_AFTER_START {"turns": 1, "status": "interrupted", "verification_count": 1, "adapter_instances": 0}
PHASE2_STABLE {"turns": 1, "status": "interrupted", "verification_count": 1, "running_or_queued": 0}
CRASH_RECOVERY_OK turn_6ed01c1f398cd516
```

保留库直接查询：

```json
[{"id":"turn_6ed01c1f398cd516","status":"interrupted","error":"应用上次退出时该轮次未完成，需人工确认","usage_json":null}]
[{"turn_id":"turn_6ed01c1f398cd516","reason":"crash_mid_turn","status":"pending","resolved_at":null}]
```

结论：Turn 总数保持不变，无 `running/queued`、无自动重放、无 Adapter 实例；核验记录为
`crash_mid_turn/pending`，等待人工确认。证据：`crash_recovery.log`；保留库
`C:\Users\admin\AppData\Local\Temp\aw_crash_b0f4fedf\workbench.db`。

## R5-6 补充：10 分钟空闲 Observe（R6 补齐）

脚本：`real_idle_soak.py`；日志：`idle_soak.log`。A/B 建立 active 协作，A 对 B 建 `observe`
订阅但不授权 Wake；真实 Runtime 空闲 600 秒，不发送任何 Turn、不触发来源事件。

```text
SOAK_START {"duration_s": 600, "a": "sess_ee3817056ce021ca", "b": "sess_3575a29fa39da0c0",
            "collab": "collab_99c6091283f2e0ad", "sub": "sub_5d098353a6999882"}
SOAK_FINAL {"elapsed_s": 600.0, "turns": 0, "messages": 0, "usage_rows": 0, "tool_calls": 0,
            "inbox": 0, "worker_count": 2, "adapter_instances": 0, "model_events": 0}
IDLE_SOAK_OK 600.0
```

结论：10 分钟空闲期间无 Turn、无消息、无 usage、无工具调用、无 Adapter 实例、无模型事件；
SessionWorker 常驻但未发起任何模型请求，满足长期空闲监听不调用模型。
