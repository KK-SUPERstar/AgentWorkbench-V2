# 群组「人工触发 + 自动接力 + 持续循环 + 随时人工干预」独立复审

- 复审日期：2026-12-02
- 仓库/分支：`G:\AgentWorkbench`，`main`，HEAD `4158eca`（本轮改动全部未提交）
- 复审性质：**只读审查**。未修改任何源码、未执行 git 提交、未运行真实模型脚本、未启动桌面端（渲染截图未参与结论）。
- 复审人：独立监督者（非实现者）

---

## 0. 快照声明（必读）

**复审期间工作树被并发修改，且改动速度快于审查速度。** 本报告因此区分两个快照：

| 标记 | 时间 | `group_ops.py` SHA256 | 用例数 | 含义 |
|---|---|---|---|---|
| **快照 A** | 04:56:45 | `065A093F43C5C6E925F662E061333187E8CF6352828D00B3605F1F898464278E` | 26 → 29 | 你给我的 7 条宣称所对应的状态；§2 的「判定」以此为准 |
| 中间修订 | 05:00:04 / 05:05:46 | `58D7FB57…` / `624CF2DF…` | 29 → 34 | 实现方开始修复（见 §3.1） |
| **快照 B** | 05:12:51 | `3C0F6CC28440893DE2F9D4742B9CCBAB665E091511AD397A89F304419F257584` | 34 | 第一轮修复后的状态；§3.2 的「现状」以此为准 |
| **快照 C** | 05:19（后端未再变 / 前端 05:16:32） | `3C0F6CC2…`（同 B） | 34 | 第二轮复核快照：实现方按 §7 修复完成后的状态；§8 的全部结论以此为准 |
| **快照 D** | 05:39:56 / 05:39:47 | `19EA8D4B745D4AD8BFC22530375871D369B9B2278632054A04AC437BD72CC09B` | 31 + 4 = 35 | 第三轮复核快照：R2-1 / R2-2 修复后的状态；**§9 的全部结论、以及第 1 节的最终结论以此为准** |

复审过程中直接观测到的漂移证据：

```
04:54:45  group_ops.py 59,789 B
04:56:45  group_ops.py 59,622 B   （函数行号整体 +8，_finish_group :1165 → :1173）
05:00:04  group_ops.py 新增「人类用户不跑模型轮次」守卫
05:05:46  group_ops.py 新增 stop_collaboration / _interjection_mentions / max_rounds 改按轮次
05:12:51  group_ops.py 再次改动；tests/test_group_relay.py 05:10:56 改（26 → 34）
05:14:53  tests/test_group_relay.py 再次改动（修红用例）
05:16:32  frontend/lib/core/app_store.dart 改（事件前缀匹配）
05:39:47  storage/repositories.py 改（last_completed_speaker 弃用 seq，改按完成时间 + rowid）
05:39:56  runtime/group_ops.py 改（mention-extra 旁支早退 / _append_sidecar_output）
05:44:57  tests/test_group_relay.py 改（30 → 31，新增并列排序用例）
```

**读法**：§2 回答「你宣称的 7 条在快照 A 上是否成立」；§3.1 是「快照 A 上成立、但在 B 上已被修掉」的问题（保留，因为它们证明缺陷真实存在）；§3.2 是「快照 B 时仍开放」的问题；§8 是对第二轮修复的复核；**§9 是对第三轮修复的复核，第 1 节的结论已按快照 D 重写**。行号若与当前文件不符，请按函数名定位。

---

## 1. 结论

**可发布（代码层面）。** 第三轮把上一轮的两个阻塞 R2-1 / R2-2 都关掉了，我用探针逐条跑过、而且做了反例对照；7 条 P0/P1 在快照 D 上仍然关闭；`35 passed` 我自己重跑复现。剩下的全是 P2 级，包括一条本轮新发现的恢复错位（R3-1），不构成发布阻塞。

- **R2-1 已确认修复**（§9.1）：旁支那一棒跑完后，投递数 `2 → 2`、`round_no` 仍为 `0`、时间线同时留着 A 与 C 的输出。反例（把那一棒的 `source_delivery_id` 抹掉）立刻退回重复派发（3 条），说明判定真的在起作用，不是碰巧没触发。
- **R2-2 已确认修复**（§9.2）：四棒 `finished_at` 全置成同一毫秒时仍取到真实最后一棒 `s_b`；同一份数据用旧排序（`ORDER BY seq DESC`）实测返回 `s_a`，把上一轮的 bug 复现出来了 —— 你新增的那条用例不是空转。
- **新发现 1 条 P2：R3-1**（§9.4）：崩溃恢复的锚点在「主链投递已终结 + 旁支最后完成」的窄窗口里会落在旁支发言者身上，恢复接错一棒。只有 1 条投递，**不是重复派发，也不会自激**。
- **维持 P2**：R2-3（退避空窗双派发，你选择保留用户优先语义）、P2-2 / P2-3 / P2-4 / P2-5 / P2-7 / P2-8 / P2-9。其中 **P2-3 我下调了严重度**，理由见 §9.6。
- **证据缺口不变**：真实模型端到端仍然为零。**「可发布」是代码层面的判断，不等于「功能已验证」。**

一句话：**上一轮那两条会重复烧钱的新缺陷已经修实了，而且修法经得起反例检验；剩下的是 P2 和「没有真实模型证据」——可以发，但不能对外说已验证。**

---

## 2. 逐条核实表（以快照 A 为准）

| # | 宣称 | 证据 | 快照 A 判定 | 快照 B 现状 |
|---|---|---|---|---|
| 1 | 轮次只在接力回绕时 +1；`round_completed` 与 `task_completed` 分离 | `round_no` 唯一自增点 `_advance_group_relay`，前置 `resume_target is None and _is_new_round(...)`；`task_completed` 只在 `_finish_accepted`；用例 `test_round_increments_only_on_wrap`、`test_round_completed_event_is_distinct_from_task_completed` | **成立** | 成立 |
| 2 | 只有末位成员能提交；accepted 即终止整组并停止派活；陈旧快照 bug 已修 | 末位校验在 `record_group_verdict`（非末位 denied + `expected_session_id`）；工具层二次拦截 `group_tools.py:35-41`；陈旧快照已修：`_group_for_collaboration` 只缓存 id、每次 `repo.groups.get` 重读，`manager.on_turn_completed:259` 完成时取 | **部分成立**：授权与主路径成立；终态不彻底（P1-1） | **已补齐**：`_finish_accepted` 现在调用 `stop_collaboration(..., "群组验收通过")`，探针复验 `collab=ended / task=cancelled` |
| 3 | 运行中插话默认 safe 入队、不打断、下一棒拼进上下文；`mode=interrupt` 才打断 | 排队分支 + `queued_interjection` 返回；打断仅 `stop_current()`；拼接在 `_drain_interjections` | **部分成立**：插话「先标记后投递」会丢（P1-4） | **已修**：拆成 `_drain_interjections`（只取）+ `_mark_interjections_handled`（投递成功后调） |
| 4 | @ 成员是临时插入一次 turn，结束后回原 step、不推进轮次 | 派发写 `causation_id="mention:<gid>:<resume>"`；`_mention_resume_target` 回收；`resume_target is None` 才计新一轮；用例 `test_mention_turn_returns_to_original_position` | **部分成立**：直接派发成立；**运行中 safe 的 @ 被丢**（P1-3） | **代码已修、用例红灯**：新增 `_interjection_mentions`，但配套用例 `test_interjection_mention_target_gets_a_turn` 持续失败（见 §3.2-R1） |
| 5 | 失败指数退避、超上限 `retry_exhausted`、成功清零、退避期可打断 | 退避 `min(30, 2·2^(n-1))`；醒后复查 group/collab 状态；上限 `_finish_group(..., "retry_exhausted", status="stopped")`；成功清零 | **部分成立**：语义成立，但重试任务不可 cancel（P2-3） | 同左，未见取消逻辑 |
| 6 | 启动时 `recover_active_groups` 幂等恢复 | 启动顺序 `mark_interrupted → bus.recover_startup → scan_pending → recover_active_groups`；跳过条件为「有在跑 turn / 有 pending 投递」 | **部分成立**：固定回 `speakers[0]`、无持久化标记（P1-5） | **已修**：改为 `_last_completed_speaker` + `_delivery_exists(collab, "recover:<gid>:<round>:<target>")`；未见对应单测 |
| 7 | 前端有轮次/验收徽标、分隔条、插话开关、排队提示，系统消息不重复气泡 | 徽标 `groups_page.dart:548-585`；分隔条 `:806-821`；开关 `:592-611`（默认 `app_store.dart:61 = 'safe'`）；排队提示 `:565-591`、`:739-762` | **部分成立**：五件物都在、数据来自后端；但 `task_completed/round_completed` 零处理（P1-2） | **未修**（前端 dart 文件自 04:20 起未变） |

---

## 3. 缺陷清单

### 3.1 快照 A 上成立、快照 B 已修复（保留作回归依据）

#### P0-1（已修）人工消息双派发，用户私聊回复被写成群组 agent 消息

- 位置（快照 A）：`send_group_message` 末尾对发送者会话 `enqueue_user(text, collaboration_id=...)`，同时又给首棒投递；`_advance_group_relay` 只校验成员身份，不排除 `role="user"` / `trigger="user"`。
- 触发：用户发群消息 → 发送者会话跑一个 `trigger=user` 的 turn → 完成回调进入接力 → `_next_speaker(用户会话)` 回退 `speakers[0]` → 再投一条。
- 探针实测（快照 A）：

  ```
  [1] 建群后投递数: 0 []
  [2] 镜像 user turn 完成后投递数: 1
      recipient=s_a sender=s_user source_turn=turn_user_msg causation=turn_user_msg
  [5] 群组时间线: [('agent', 's_user', '这是用户会话自己的回复文本')]
  ```

- 现状（快照 B）：`send_group_message` 增加守卫——「人类用户（role=user）不跑模型轮次，只落群组时间线并把消息派给成员」，并用 `sender_member.role != "user"` 判断。
- **残留风险（P2，需保留）**：守卫加在**入口**而非**不变量**。`_advance_group_relay` 仍不检查 `turn.trigger`；一旦有别的路径让用户成员产生带 `collaboration_id` 的 turn（例如未来复用 `submit_user_message`、或某成员角色被误设为 speaker），双派发会原样复现。建议在接力入口补一行过滤，并加 §4-用例 1。

#### P1-1（已修）accepted 之后协作与任务仍是 running

- 位置（快照 A）：`_finish_accepted` → `_finish_group` 只写 group 字段 + `signals.close`，不调 `stop_collaboration`。
- 探针实测（快照 A）：`[A1] collab.status=running task.status=running`。
- 现状（快照 B）：`_finish_accepted` 内直接 `self.stop_collaboration(group.collaboration_id, "群组验收通过")`；探针复验：`[A1] collab.status=ended task.status=cancelled`。

#### P1-3 / P1-4（已修）运行中 safe @ 丢失；插话先标记后投递会丢

- 位置（快照 A）：`GroupInterjection(mention_session_ids=...)` 落库后，`_drain_interjections` 只拼 `content`，不读 mention；且先 `mark_interjection_handled` 再 `bus.enqueue`。
- 现状（快照 B）：拆分为 `_drain_interjections`（返回文本 + items）、`_mark_interjections_handled`（在 enqueue 成功后调用）、`_interjection_mentions`（按 mention 追加投递）。
- **但**：配套用例红灯，见 §3.2-R1——「代码改了」不等于「行为对了」。

#### P1-6（已修）`max_rounds` 与 `delivery_count` 量纲混用

- 位置（快照 A）：`if group.max_rounds > 0 and collab.delivery_count >= group.max_rounds`，而 `delivery_count` 是**每跳**计数、`max_rounds` 是**轮次**（`entities.py:383` 注释「0 = 不限」）。3 人组、`max_rounds=2` 会在约 0.67 轮时被掐断。
- 现状（快照 B）：改为 `if group.max_rounds > 0 and int(group.round_no or 0) >= group.max_rounds`，语义正确。

#### P1-7（已修）pause/resume 无终态守卫

- 位置（快照 A）：`stop_group` 后 `pause_group → resume_group` 可把群组改回 `active/auto_relay=True`。
- 现状（快照 B）：两个入口都加了 `if group.status in ("ended","stopped","archived"): raise ValueError(...)`。

#### P1-5（已修，缺测试）恢复从首棒重跑、无持久化标记

- 位置（快照 A）：`_next_speaker(group.id, None)` 恒为首棒；recover 投递 `source_turn_id=None`，不进唯一键。
- 现状（快照 B）：改用 `_last_completed_speaker` 定位「最后一棒的下一棒」，并用 `_delivery_exists(collab, causation)` 做持久化幂等。
- **缺口**：没有任何单测覆盖「崩溃点在 A→B 之间」这一场景（§4-用例 7/8）。

### 3.2 交付时仍开放

#### R1（阻塞发布）新增用例 `test_interjection_mention_target_gets_a_turn` 持续红灯

- 现象：连续 3 轮全量运行均 `1 failed, 33 passed`；单独运行也失败（8.03s），**不是偶发**。
- 失败原文：

  ```
  causes = [(d.recipient_session_id, d.causation_id) for d in _deliveries(repo, group)]
  >   assert any(recipient == "s_a" and (cause or "").startswith("mention:") for ...)
  E   AssertionError: [('s_b', 't_gij_a')]
  ```

- 解读：群成员为 `s_user / s_a / s_b`，A 完成后自然下一棒就是 B；插话又 @ 了 `s_b`。实现产出的是「一条给 s_b 的普通接力投递」，用例却断言「要有一条给 s_a 且带 `mention:` 前缀的投递」。
- 两种可能，必须由实现方定夺：
  1. **用例写错了**：@ 的目标本就等于下一棒，正确行为应是「不额外投递」或「合并进下一棒正文」，断言应改成 `len(_deliveries) == 1` 且正文含插话；
  2. **实现错了**：想把「@ 某人」表达成「补一棒给他、再回到原位」，那就应该产出 `causation_id=mention:<gid>:<resume>` 的投递，而当前 `_interjection_mentions` 只是把 mention 当普通目标再投一次。
- 无论哪种，**当前分支 CI 是红的**，而这条用例守的正是宣称 4。不能凭「代码已改」放行。

#### P1-2（阻塞发布）前端不响应 `group.task_completed` / `group.round_completed`

- 位置：`frontend/lib/core/app_store.dart:939` `if (kind == 'group')`；全仓 grep `task_completed` / `round_completed` / `interjection_queued` **零命中**。
- 后端确实在发（`events/catalog.py:146-148` 已登记这两个事件，`group_ops.py` 在 `_finish_accepted` 与回绕处 emit）。
- 后果：验收通过后不触发 `refreshGroups / loadGroupMessages`，徽标停在「待验收」、轮次停在旧值。**demo 截图看不出来，因为那是合成库**；只有真实跑一轮才会暴露。

#### P2-1 重试那一跳仍不拼插话

- 现状：`_drain_interjections` 只在正常接力路径调用；`on_group_turn_failed` 的重试 body 仍是固定模板。排队中的补充要求要再等一整轮才生效。

#### P2-2 退避空窗仍可另起一条链（仅 `interrupt` 被兜住）

- 快照 A 之后新增了 `mid_hop` 判定（无在跑 turn 且有 pending 投递时按 safe 处理），但条件写的是 `mode == "interrupt"`；**safe 模式 + 无在跑 turn + 无 pending 投递**（退避 sleep 期间正是）仍会走 `enqueue_user` + 投递首棒，与稍后醒来的 retry 投递并行。

#### P2-3 重试任务不可取消

- `session_worker._schedule_group_failure` 用 `loop.create_task` 挂后台任务，`_group_retry_tasks` 只做 GC；stop/pause 只 `stop_current()`，不 cancel 该任务。停止后最多空睡 30s（靠醒后复查退出）。

#### P2-4 群组消息列表无排序、无按 id 去重

- `app_store.loadGroupMessages` 整表替换；`message_timeline` 无 itemKey。双路径（REST 全量 + WS 触发再全量）并发时后到响应可能覆盖先到；后端若 backfill 出重复行，前端无防线。

#### P2-5 用户消息与插话无幂等键

- 前端 `api_client` 发群消息未传 `client_message_id`（后端 schema 已支持）；`group_interjections` 表也无消息唯一约束。网络重试会出现两条插话。

#### P2-6 `groups.update` 整行覆写，无版本号/CAS

- `repositories.py` 的 `AgentGroupRepository.update` 是 `UPDATE ... SET <全部列>`。当前所有调用都在单事件循环的同步段内、读改写之间无 `await`，**实测不易交错**；一旦把仓储挪到执行器线程或引入第二写入方，`round_no/retry_count/verdict` 会丢更新。

#### P2-7 `report_verdict` 对非末位成员也注册

- `tools/registry.py` 只按「是不是群组」放行，不按「是不是末位」；靠运行时 denied 拦截。模型容易误调，日志噪音大。

#### P2-8 Migration 15 的 DDL 与版本记录非原子

- `executescript` 隐式提交；升级中途崩溃后重跑可能撞 duplicate column。

#### P2-9 验收分隔条语气靠中文前缀猜

- `groups_page.dart:812` `startsWith('验收通过')`；后端已有结构化 `verdict` 字段。

### 3.3 明确驳回的误判

1. **「重试第 2 次起会被投递唯一键吞掉」——不成立。** 每次重试由**新投递**触发**新 turn**（`turn_lifecycle.create_turn` 里 `new_id("turn")`），去重键中的 `source_turn_id` 因此是新 turn id。相反，「同一 turn 的失败钩子重复触发」会被这个键兜住，是良性副作用。
2. **「`_has_pending_group_delivery` 会跨群串扰」——不成立。** 它虽调用全库 `list_pending()`，但循环内按 `item.collaboration_id == group.collaboration_id` 过滤。

---

## 4. 建议补的测试用例（不必实现）

| # | 用例名 | 场景 | 断言 |
|---|---|---|---|
| 1 | `user_message_does_not_double_dispatch` | 用户发群消息并驱动 `trigger=user` turn 完成 | 该群 delivery 仍为 1；时间线无 `sender=s_user` 的 agent 消息 |
| 2 | `accepted_closes_collaboration_and_task` | 末位 accepted 并完成 | `collab=ended`、`task=cancelled`、无 queued 投递（当前实现已满足，补回归） |
| 3 | `accepted_then_empty_output` / `accepted_then_failed_turn` | accepted 后空输出 / 该 turn 失败 | 仍收尾 `ended/accepted`，不产生重试投递 |
| 4 | `interjection_mention_target_gets_a_turn`（修好版） | 运行中 safe @ 一个**非下一棒**的成员 | 该成员收到 `mention:` 投递，链路随后回到原位置；同时保留「@ 的正好是下一棒」时**不额外投递**的负例 |
| 5 | `interjection_survives_enqueue_failure` | mock `bus.enqueue` 返回 `None` | 插话仍为 pending，未被 mark handled |
| 6 | `retry_backoff_cancelled_on_stop` | 退避 sleep 中 `stop_group` | 无 `retry:` 投递落库；任务被 cancel |
| 7 | `recover_targets_next_speaker_after_crash` | A 完成、B 的投递 claimed 未执行 | recover 派给 B，而非 A |
| 8 | `recover_twice_no_duplicate` | 连续两次 `recover_active_groups` | 只产生一条 recover 投递 |
| 9 | `turn_boundary_concurrency` | 人工消息与自动接力投递同一 tick 到达 | 目标会话队列只有 1 条 |
| 10 | `pause_on_terminal_denied` | stopped/ended 调 pause/resume | 抛错 / 返回 denied，状态不变（当前已实现，补回归） |
| 11 | `group_task_completed_refreshes_badge`（前端 widget） | 注入 `kind='group.task_completed'` 帧 | 触发 `/groups/{id}/progress` 补拉，徽标变「已通过」 |

---

## 5. 证据等级（区分「单测覆盖」与「没有证据」）

| 等级 | 内容 | 能证明什么 | 不能证明什么 |
|---|---|---|---|
| L1 单测 | 快照 B：33 passed / 1 failed（`test_group_relay.py` + `test_group_r3a.py`），tmp SQLite、无网络、手工插 turn | 控制器语义、仓储约束、状态落库、同进程幂等 | 真实适配器、流式、进程边界、真实并发 |
| L2 假模型 + 真后端 | `group_relay.json`（fake OpenAI，25/25） | REST/WS 链路、5 轮接力、优雅停服续跑 | 真实模型；accepted（早于该特性） |
| L3 真实模型 | `ui-e2e-20261201/real-e2e.json`（17/17） | 两真实 Agent 接力、插话、@、pause/resume/stop | **12-01 采集，早于验收特性**；无 accepted；插话是旧 `queued` 直发语义 |
| R 渲染 | `ui-detail-*`、`ui-group-detail-*`、`ui-group-page-*` 的 PNG | 页面画得出来 | **任何功能**。图来自 `seed_group_demo.py` 直接 `INSERT` 的合成库（round/verdict/retry 文案硬编码） |
| 无效 | `verdict-e2e-20261202-042836/`：只有 `backend.json` + **0 字节** `backend.log`，无 narrative/progress/db-state | 什么都没证明 | — |

**完全没有证据（不得写成「已验证」）**：真实模型下的 accepted 终止；`kill -9` 恢复；退避窗口内 pause/stop；`mode=interrupt` 打断（后端无行为用例）；turn 边界真实并发；真实三 Agent 跑满两轮；前端与真实 API 的状态联动。

---

## 6. 实际执行过的命令与结果原文摘要

环境：Windows / PowerShell 7.6.4；后端 `.venv\Scripts\python.exe`；Flutter `.tools\flutter\bin\flutter.bat`。所有 pytest 均使用独立 `AGENT_WORKBENCH_DATA_DIR`（`%TEMP%\aw-*`），从未指向默认库。

1. 仓库定位

   ```
   git rev-parse --abbrev-ref HEAD  → main
   git rev-parse --short HEAD       → 4158eca
   git status --porcelain           → 36 行（22 M + 14 ??），全部未提交
   ```

2. 群组测试（快照 A，`%TEMP%\aw-review-t`）

   ```
   ..........................  [100%]
   26 passed in 49.63s
   ```

3. 同一组测试复用残留数据目录再跑 → `26 passed in 49.67s`（单测层可重复）

4. 相关面回归（协作/群组/预算）

   ```
   pytest -q tests\ -k "group or collab or relay or budget" --maxfail=20
   61 passed, 414 deselected in 90.28s
   ```

5. 快照 A 上的探针（脚本置于 `%TEMP%\aw-probe\`，不在仓库内）

   ```
   [1] 建群后投递数: 0 []
   [2] 镜像 user turn 完成后投递数: 1
       recipient=s_a sender=s_user source_turn=turn_user_msg causation=turn_user_msg
   [5] 群组时间线: [('agent', 's_user', '这是用户会话自己的回复文本')]

   [A1] group.status=ended ended_reason=accepted auto_relay=False
   [A1] collab.status=running task.status=running          ← 当时的问题
   [B1(空输出)] group.status=ended ended_reason=accepted
   [C1] s_a 提交: {'status': 'denied', 'error': '只有发言顺序最后一位成员可以提交最终验收',
                   'expected_session_id': 's_b'}
   ```

6. 快照 B 上复跑同一探针

   ```
   [A1] collab.status=ended task.status=cancelled          ← 已修复
   [B1(空输出)] collab.status=ended task.status=cancelled
   ```

7. 快照 B 上连跑三轮全量用例（`aw-flaky-1/2`、`aw-final-6`）

   ```
   1 failed, 33 passed in 99.59s
   1 failed, 33 passed in 107.49s
   1 failed, 33 passed in 105.07s
   FAILED tests/test_group_relay.py::test_interjection_mention_target_gets_a_turn
   ```

8. 该用例单跑（排除偶发）

   ```
   1 failed in 8.03s
   E   AssertionError: [('s_b', 't_gij_a')]
   E   assert False
   ```

9. 前端（前端文件在审查期间未变动，`groups_page.dart` 04:20:58）

   ```
   flutter analyze --no-fatal-infos     → 退出码 0，No issues found! (ran in 2.7s)
   flutter test test\group_chat_test.dart → 退出码 0，00:03 +10: All tests passed!
   ```

10. 事件定义与前端消费对照

    ```
    events/catalog.py:146-148  _spec("group.round_completed" / "group.task_completed", ...)
    frontend/lib  grep 'task_completed|round_completed|interjection_queued' → 0 命中
    app_store.dart:939  if (kind == 'group') { ... }
    ```

**未执行**（按复审约束）：`scripts/acceptance_group_verdict_e2e.py`（真实模型计费）、启动桌面端、任何 git 写操作。

---

## 7. 放行条件

1. 把 `test_interjection_mention_target_gets_a_turn` 修绿——**先定语义再用例**：@ 的目标恰是下一棒时，应「不额外投递」还是「投给被 @ 者再回原位」，二者只能选一个，并在实现与断言里一致；
2. 前端补 `group.task_completed` / `group.round_completed` / `interjection_queued` 三个分支（P1-2）；
3. 补 §4 的用例 1、4、6、7、8（双派发、@ 语义、退避取消、恢复目标、二次重启）；
4. 跑一轮**真实模型** E2E：accepted 终止 + `kill -9` 后恢复 + 运行中插话。没有这一轮，`artifacts/acceptance/groups/` 里任何截图都不能作为验收证据。

> §7 是**第一轮**的放行条件，其中 1–3 条已在第二轮被实现方关闭（复核见 §8）。当前放行条件以 **§8.5** 为准。

---

## 8. 实现方修复复核（第二轮，快照 C）

复核时间：2026-12-02 05:19–05:26。快照 C：`group_ops.py` SHA256 `3C0F6CC2…`（05:12:51，此后未再变）、`app_store.dart` 05:16:32、`tests/test_group_relay.py` 05:14:53。

复核手段：静态读码 + 实跑用例 + **独立探针**（脚本置于 `%TEMP%\aw-probe\`，不在仓库内，未修改任何源码）。所有 pytest 使用独立 `AGENT_WORKBENCH_DATA_DIR`。

### 8.1 八项修复逐条复验

| 你声明的修复 | 我的复验方法 | 结论 |
|---|---|---|
| **P0-1** `_advance_group_relay` 早退 `trigger=='user'` / `role=='user'`；`send_group_message` 对 role=user 不再 `enqueue_user` | 探针 A：直接驱动一个 `trigger=user` 的完成 turn 进入 `on_turn_completed` | **通过**。投递数 0、时间线为空（修复前是 1 条投递 + 1 条 agent 气泡） |
| **P1-1** `_finish_accepted` 调 `stop_collaboration` | 探针 B：末位 accepted → 完成 | **通过**。`collab.status=ended`、`task.status=cancelled`、`deliveries=0`（修复前 collab/task 均为 running） |
| **P1-2** 前端 `kind=='group' \|\| startsWith('group.')` | 读码 `app_store.dart:939` + `flutter test` | **通过**。代码确为 `if (kind == 'group' \|\| kind.startsWith('group.'))`；`11 passed` |
| **P1-3** `_drain_interjections` 返回 (文本, items)、`_interjection_mentions`、补 `mention:` 投递 | 探针 D：3 人组 + 运行中插话 @s_c | **部分通过**：补投递确实产生，但**与正常接力叠加造成重复派发**（R2-1） |
| **P1-4** 投递成功后才 mark handled | 读码顺序：`:815` enqueue → `:828` 判空 → `:835` mark | **通过**。失败即 return，插话留在队列 |
| **P1-5** 恢复：有 pending 只 wake；否则按 `_last_completed_speaker`；`_delivery_exists` 幂等 | 探针 C1（定位）/ C2（幂等） | **部分通过**：幂等通过（二次 recover 返回 `[]`、投递数不变）；**定位错位**（R2-2） |
| **P1-6** `max_rounds` 比 `round_no` | 读码 + 全量用例 | **通过**。判定已改为 `int(group.round_no or 0) >= group.max_rounds` |
| **P1-7** pause/resume 对终态抛 ValueError | 读码 `pause_group` / `resume_group` | **通过**。两处都有 `ended/stopped/archived → ValueError` |

用例与前端：`pytest tests/test_group_relay.py tests/test_group_r3a.py` → **34 passed in 95.18s**；`flutter analyze` → **No issues found!**；`flutter test test\group_chat_test.dart` → **11 passed**。三项数字与你给的一致。

### 8.2 新发现：R2-1（阻塞）插话 @ 与正常接力重复派发

- 位置：`_advance_group_relay` **先**把正常下一棒投出去（`enqueue` 在 `:815-827`），**再**为被 @ 者补投（`:837-858`，`causation_id=f"mention:{group.id}:{target}"`）；被 @ 者跑完后 `_mention_resume_target` 又把它送回 `target` —— 而 `target` 已经在 `:815` 收到过一次。
- 实测（3 人组 `s_user/s_a/s_b/s_c`，A 完成 + 插话「@s_c 补充一次」）：

  ```
  [1] A 完成后投递: [('s_c','mention:grp_39725ff…:s_b'), ('s_b','ta')]
  [3] B 完成后投递: [('s_c','tb'), ('s_c','mention:grp_39725ff…:s_b'), ('s_b','ta')]
      → 发给 s_c 的投递数: 2
  [4] C 补完投递: [('s_b','tc'), ('s_c','tb'), ('s_c','mention:…'), ('s_b','ta')]
  [5] 各接收者累计投递数: {'s_b': 2, 's_c': 2}
  ```

- 后果：被 @ 的 `s_c` 会跑两次（点名一次、正常接力一次），返回位 `s_b` 也会拿到第二条（`tc`）。真实模型下是**多两次模型调用、时间线出现两段相同发言、轮次被推两次**。
- 根因：把「直接 @」的语义（消息只发给被 @ 者，结束后回到原位）和「插话 @」的语义（正常接力**已经**派出去了）塞进同一个 `_mention_resume_target` 分支。
- 两种修法，二选一：
  1. 有 mention 时**先不投**正常下一棒，等被 @ 者跑完，由 resume 投给 `target`（真正串行）；
  2. 插话路径不写 `mention:` causation（只补一棒、不"回到原位"），因为原位已经派过了。
- 现有用例为什么没抓住：`test_interjection_mention_target_gets_a_turn` 只断言「被 @ 者收到一条 mention 投递」，**没有断言总量**，也没有断言「下一棒不被派两次」。

### 8.3 新发现：R2-2（阻塞）恢复定位用会话内 `seq` 跨会话排序

- 位置：`_last_completed_speaker` 的 `SELECT session_id FROM turns WHERE collaboration_id=? AND status='completed' ORDER BY seq DESC LIMIT 1`；而 `turns.seq` 是**会话内**序号（建表 `UNIQUE(session_id, seq)`，生成式 `SELECT COALESCE(MAX(seq),0)+1 ... WHERE session_id=?`），跨会话不可比。
- 实测（按真实时序造 A1→B1→A2→B2，最后一棒是 `s_b`，下一棒应为 `s_a`）：

  ```
  turns(按 seq 降序): [('s_a',2), ('s_b',2), ('s_a',1), ('s_b',1)]
  _last_completed_speaker → s_a   （真实最后一棒应为 s_b）
  _next_speaker(该值)     → s_b   （应为 s_a）
  recover 投递: [('s_b','recover:grp_4b14f4cf…:0:s_b')]
  ```

- 后果：两人组交替发言时 `seq` 天然并列，`ORDER BY seq DESC` 实际退化成「按 rowid 取先插入的那个」，于是恢复**几乎总是重跑先插入的成员、跳过应发言的成员**。更糟的是幂等键 `recover:<gid>:<round>:<target>` 钉在**错的 target** 上：若这一棒再崩，`_delivery_exists` 命中就直接跳过 → 该群组永久停摆。
- 修法：按 `COALESCE(finished_at, created_at) DESC` 取最后一棒（turns 表两列都有）；不要用 `seq`。
- 现有用例为什么没抓住：`test_recover_resumes_after_last_speaker_and_is_idempotent` 只造了 `s_a` 一棒（各会话 `seq=1`，无并列），此时无论怎么排序都返回 `s_a`，用例必然绿。

### 8.4 新发现：R2-3（P2，你选择保留）退避空窗仍双派发

- 实测：

  ```
  退避期间发消息 → queued targets=['s_a'] delivered=1
  退避结束后重试结果: retried
  最终投递: [('s_a','system','retry:f_a:1'), ('s_a','s_user',None)]
  → 同一接收者是否出现两条: True
  ```

- 后果：同一成员在同一失败点同时收到「重试」与「用户插话」两条投递，两个完成事件各自推进接力 → **轮次前进两次**。
- 你明确说要保留用户优先语义，那至少建议：这一跳不要把两条并行投出去，而是把插话并进 retry body（与 P2-1 一起解决），用户消息仍然优先，但只有一条执行链。

### 8.5 P2 现状（快照 C）

| 项 | 状态 | 依据 |
|---|---|---|
| P2-1 重试 body 不拼插话 | **仍在** | `_drain_interjections` 仅在正常接力路径调用 |
| P2-2 safe 空窗另起链 | **仍在** | 实测见 R2-3 |
| P2-3 退避任务不可 cancel | **仍在** | 全仓无针对 retry 任务的 `.cancel()`；`_group_retry_tasks` 只做 GC |
| P2-4 群组消息无排序/去重 | **仍在** | `app_store.dart` 无 `sort(`／按 id 去重 |
| P2-5 无 `client_message_id` | **仍在** | `api_client.dart` 无该字段 |
| P2-7 verdict 工具仍对非末位注册 | **仍在** | `registry.py` 仅按 `requires_group` 放行 |
| P2-8 Migration DDL 非原子 | 未见改动 | `migrations.py` 未在本轮修改 |
| P2-9 分隔条语气靠中文前缀猜 | 未见改动 | `groups_page.dart` 未在本轮修改 |

### 8.6 放行条件（当前）

必须（阻塞）：

1. **R2-1**：插话 @ 改成串行（先不投下一棒），或去掉插话路径的 `mention:` 回位语义；补断言「总量」的用例。 → **快照 D 已通过，见 §9.1**
2. **R2-2**：`_last_completed_speaker` 改按 `finished_at/created_at` 取最后一棒；补「A1→B1→A2→B2 且 seq 并列」的用例。 → **快照 D 已通过，见 §9.2**

建议（不阻塞但会影响成本/体验）：

3. **R2-3**：退避窗口把插话并入 retry body，避免同一成员两跳。
4. P2-3：stop/pause 时 cancel 重试任务，别空睡 30s。
5. P2-4/P2-5：前端排序去重 + `client_message_id`。

证据层面（决定能否说「已验证」）：

6. **真实模型 E2E 仍未跑**：accepted 终止、`kill -9` 恢复、运行中插话。`artifacts/acceptance/groups/ui-group-detail-20261202-051833/page5.png` 是新截的，但仍是 `seed_group_demo.py` 合成库，**只能证明渲染**，不能作为功能验收证据。

**关于「34 passed」**：它可以证明已覆盖的语义没退化，但**不能作为放行依据**——R2-1 与 R2-2 都是「用例没想到的断言」而不是「用例失败」。这也是本轮复审的主要结论：绿灯的数量不等于覆盖面。

> 备注：你提到的后端全量任务 `38da6d60-…` 我没有等它，也未把它的结果写入本报告；本报告的后端结论只基于 `test_group_relay.py` + `test_group_r3a.py`（34 passed）与上述探针。

---

## 9. 实现方修复复核（第三轮，快照 D）

### 9.0 快照与复跑

第三轮复核窗口：2026-12-02 05:39（文件落盘）– 05:56（本机时间）。下表是我自己算的指纹，用于把本节的每条结论钉在具体字节上。

| 文件 | SHA256（前 16） | 大小 | mtime |
|---|---|---|---|
| `src/agent_workbench/runtime/group_ops.py` | `19EA8D4B745D4AD8` | 66,793 B | 05:39:56 |
| `src/agent_workbench/storage/repositories.py` | `E5DA923295FA7CE3` | 117,360 B | 05:39:47 |
| `tests/test_group_relay.py` | `93B133C3D6DFF813` | 39,962 B | 05:44:57 |
| `tests/test_group_r3a.py` | `E9C03F64BD259E3D` | 7,805 B | 03:03:58（未变） |
| `frontend/lib/core/app_store.dart` | — | — | 05:16:32（未变） |

用例计数我按 `^\s*(async )?def test_` 数过：`test_group_relay.py` = **31**，`test_group_r3a.py` = **4**，合 35，与你声称的「30 → 31、两文件 35」一致。

后端复跑（我自己的数据目录，不是你的任务）：

```
cd G:\AgentWorkbench
$env:AGENT_WORKBENCH_DATA_DIR="$env:TEMP\aw-d1"
.\.venv\Scripts\python.exe -m pytest -q tests\test_group_relay.py tests\test_group_r3a.py
...................................                                      [100%]
35 passed in 78.18s (0:01:18)
```

前端复跑（`flutter.bat` 依赖 git，本机 PATH 里没有 git，我先把 `C:\Program Files\Git\cmd` 补进 PATH 才跑起来 —— 这不是代码问题，但你 or CI 上会撞到同一个坑）：

```
Analyzing frontend...
No issues found! (ran in 11.6s)
=== flutter test ===
00:02 +11: All tests passed!
```

### 9.1 R2-1 复验：旁支不再派活（你点名的第 1 问）

**① `turns.source_delivery_id` 真的被写入、且在完成事件里拿得到 —— 链路闭合。** 三段拼起来：

- `runtime/session_worker.py:187-191`：worker 消费投递时构造 `TurnRequest(..., delivery_id=delivery.id)`（另两条 `TurnRequest`（`:130` user、`:136` 唤醒）不带 delivery_id，符合预期）；
- `runtime/turn_lifecycle.py:135`：`create_turn` 把它落到 `source_delivery_id=request.delivery_id`，`:666` 写库时也在列；
- `on_turn_completed` 收到的是 `create_turn` 返回的那个内存对象，字段不经过二次映射，所以 `_turn_causation` 读得到。

**② 投递行不会在完成后被清掉，所以 `causation_id` 事后仍可读。** 全仓只有一处 `DELETE FROM deliveries`（`storage/repositories.py:2545`），条件是 `sender_session_id=? OR recipient_session_id=?`，即"删会话时清理"，**没有按 status 的过期清**。

**③ 行为实测**（一次性探针 `%TEMP%\aw-probe\probe_round3.py`，4 人组 + 运行中 `@s_c`）：

```
[S1] A 完成后投递: [('s_c', 'mention-extra:grp_247a…:s_b'), ('s_b', 'ta')]
[S2] 旁支 turn.source_delivery_id = dlv_10c36fe053f4039a | 命中旁支 = True
[S3] 旁支完成后：投递数 2 → 2，round_no=0，status=active
[S4] 群组时间线: [('s_a', 'A 的输出'), ('s_c', 'C 的补充')]
[S5] 无 source_delivery_id 时投递数: 3
```

`[S3]` 就是你这条修复要的效果：旁支那一棒跑完**不新增投递、不推进轮次**，同时 `[S4]` 它的输出确实进了时间线（没有被静默丢掉）。`[S5]` 是我故意做的反例：把 `source_delivery_id` 抹掉，同一个旁支立刻退化成一棒正常接力（投递 3 条）。**这条反例同时说明修复是真的生效，也说明判定是单点依赖**（见 §9.5 的 O-1 与 §9.4 的 R3-1）。

判定：**通过**。

### 9.2 R2-2 复验：恢复定位（你点名的第 2 问：同秒并列）

```
[R1] 新实现 last_completed_speaker → s_b （真实最后一棒 s_b）
[R2] 旧实现(ORDER BY seq DESC) → s_a （上一版的 bug）
[R3] recover: ['grp_a08c…'] 目标: [('s_a', 'recover:grp_a08c…:0:s_a')]
[R4] finished_at 全空时 → s_b
```

四棒按 `A1→B1→A2→B2` 建，`seq` 名次并列；**然后我把四棒的 `finished_at` 全部 UPDATE 成同一个毫秒值** `2026-12-02T05:00:00.000+00:00`，专门打你说的"同秒"窗口。

- 你问的稳定性：**成立**。四棒 `finished_at` 完全并列时，`rowid DESC` 取到最后插入的 `b2` → `s_b` → `_next_speaker` 给 `s_a`，与正解一致。
- `[R2]` 是独立验证你那句"这条用例在旧实现下会失败"：同一份数据换回 `ORDER BY seq DESC` 就返回 `s_a`（错）。所以新用例不是空转。
- `[R4]` 覆盖遗留行：`finished_at` 全为 NULL 时 `COALESCE` 退化到 `created_at`，仍取 `s_b`。

两个前提我核过，你后面别踩：

1. **时间戳同源可比**：`domain/entities.py` 的 `utc_now()` = `datetime.now(timezone.utc).isoformat(timespec="milliseconds")`，`created_at` 与 `finished_at` 都出自它，字符串排序等价于时间排序，不存在"有的带 Z 有的带 +00:00"。
2. **`rowid DESC` 等价于"最后完成"的前提是"插入顺序 = 完成顺序"**。串行接力成立；**并行旁支不成立** —— 这正是下面 R3-1 的来源。

### 9.3 回归：7 条 P0/P1 在快照 D 是否仍然关闭

| 项 | 快照 D 的代码锚点 | 状态 |
|---|---|---|
| P0-1 用户镜像轮重复派发 | `group_ops.py:720-725`（`member_role == "user"` 早退）+ `send_group_message` 不再给 user 入队 | 仍关闭 |
| P1-1 accepted 后收尾 | `:729-731` → `_finish_accepted` → `stop_collaboration` | 仍关闭 |
| P1-2 前端认 `group.*` 事件 | `app_store.dart:939` `kind == 'group' \|\| kind.startsWith('group.')` | 仍关闭 |
| P1-3 运行中 @ 有点名效果 | `:843-869` 补投递 + `mention-extra` | 仍关闭（本轮改为旁支语义） |
| P1-4 投递成功才 mark handled | `:840-841` 在 `enqueue` 成功之后 | 仍关闭 |
| P1-5 恢复不重跑首棒 | `recover_active_groups`：有 pending 只 `wake_delivery()`，否则按 `_last_completed_speaker` | 仍关闭 |
| P1-6 `max_rounds` 按轮比 | `:775-779` 比 `round_no` | 仍关闭 |
| P1-7 终态不可复活 | `:1273` / `:1317-1319` 的 status 守卫 | 仍关闭 |

35 passed 覆盖了上表全部回归用例（我自跑，见 §9.0）。**唯一的保留**：这些是"语义没退化"，不等于"你宣称的业务闭环成立"——真实模型 E2E 仍然是零。

### 9.4 新发现 R3-1（P2，不阻塞）：恢复锚点会落在旁支发言者身上

这是我专门按你"恢复改造有没有引入新的抢跑"去构造的边界，探针 `%TEMP%\aw-probe\probe_sidecar_recover.py`（5 人组，`@s_d`，主链 A→B→C）：

```
[1] A 之后: [('s_d', 'mention-extra:…:s_b'), ('s_b', 'ta')]
[2] B 之后: [('s_c', 'tb'), ('s_d', 'mention-extra:…:s_b'), ('s_b', 'ta')]
[3] D 旁支之后投递数: 3 | round_no= 0
[4] last_completed_speaker = s_d （它是旁支发言者，不是主链最后一棒 s_b）
[5] 主链正确下一棒应为: s_c | 恢复实际会接给: s_a
[6] recover: ['grp_a66f…'] 实际投递: [('s_a', 'recover:grp_a66f…:0:s_a')]
```

**性质说清楚**：`[3]` 说明旁支本身没派活（R2-1 的修复没问题）；`[6]` 只有 **1 条**投递，**不是重复派发、不会自激**。问题是**接错人**：主链下一棒应是 `s_c`，恢复却接给了 `s_a`，于是 `s_a` 多跑一次、`s_c` 被跳过一轮。

**触发窗口（三个条件同时成立）**：`group.status == active` 且协作 `running`；主链下一棒的投递已经终结（`completed`/`failed`，不再计入 `pending_count`），所以走不到 P1-5 的 `wake_delivery()` 分支；旁支那一棒比主链最后一棒**完成得更晚**（`finished_at` 更大）。这就是 §9.2 前提 2 说的"并行旁支打破插入序=完成序"。

**为什么判 P2 而不是阻塞**：需要崩溃/失败恰好落在上述窗口，后果是单次错位一棒（多花 1–2 次模型调用、本轮少一个人说话），不产生重复投递、不破坏协作状态机、下一次接力自动回到正轨。与已被接受的 R2-3 同级或更轻。

**建议修法（一行级）**：给 `last_completed_speaker` 加过滤，把旁支 turn 排除在锚点候选之外，例如

```sql
AND id NOT IN (SELECT t2.id FROM turns t2 JOIN deliveries d ON d.id = t2.source_delivery_id
               WHERE d.causation_id LIKE 'mention-extra:%')
```

或更省事：旁支 turn 完成时在 `metadata` 里打标记，恢复时按标记跳过。

### 9.5 观察 O-1（不是缺陷，但会误导审计）：`mention-extra` 的第三段不是被 @ 的人

两条实测：`('s_d', 'mention-extra:grp_…:s_b')` —— 接收者是 `s_d`，causation 里写的却是 `s_b`（回位目标）；一次 `@s_c @s_d` 时两条投递的 causation **完全相同**：

```
[1] 投递: [('s_d', 'mention-extra:…:s_b'), ('s_c', 'mention-extra:…:s_b'), ('s_b', 'ta')]
[3] 两条旁支跑完后投递数: 3 | round_no= 0
```

功能上没影响（`_is_sidecar_mention` 只看前缀；投递唯一键含接收者，两条都建出来了、都各自只写时间线）。但：任何按 `causation_id` 做幂等、对账或排障的人都会得出错误结论——它既不能定位"谁被点名"，也不能区分多条点名。建议改成 `mention-extra:<gid>:<mentioned>:<resume>`。

### 9.6 你点名要我判的几件事

| 项 | 我的判定 | 依据 |
|---|---|---|
| **P2-2** safe 空窗另起链（你保留用户优先语义） | **接受为已知行为，不算缺陷** | 语义上是"用户说话优先"的直接后果。但要求补一条用例把契约钉住（空窗期插话 → 立即执行、代价是同一成员可能连续两次），并在发布说明写明；否则下一个人会把它当 bug 改回去，又把 R2-3 的取舍推倒重来。 |
| **P2-3** 退避任务不可 cancel | **下调严重度，可接受** | 我原以为暂停后会冒出一轮，核了代码不是：`group_ops.py:703` 与 `:1084` 都有 `group.status != "active"` 守卫，睡醒的重试只会空转、不会真派活。剩下的是睡眠任务泄漏（每群最多 1 个，30s 生命周期），影响可忽略。 |
| **R2-3** 退避空窗双派发 | **维持 P2（你已选择保留）** | 后果已量化：同一成员 2 条投递。并入 retry body 是正解，留作下轮。 |
| P2-4 / P2-5 / P2-7 / P2-8 / P2-9 | 未见改动，维持 P2 | 同 §8.5 |
| **R3-1** 恢复锚点落在旁支 | **新增，P2** | §9.4 |

### 9.7 放行条件（快照 D）

**结论：可发布。** 阻塞清单已清空：

1. ~~R2-1~~ → §9.1 通过（含反例对照）；
2. ~~R2-2~~ → §9.2 通过（含旧实现对照、同秒并列、NULL 兜底）。

**发布说明里必须写进去的三条（不是代码阻塞，但别省）**：

1. **真实模型端到端零证据**：accepted 终止、`kill -9` 恢复、运行中插话这三条业务闭环，至今只有单测与探针，没有一次真实模型跑通。`artifacts/acceptance/groups/ui-group-detail-20261202-051833/page5.png` 仍是 `seed_group_demo.py` 的合成库，**只能证明渲染**。对外只能说"已修复并单测覆盖"，不能说"已验证可用"。
2. **R3-1**：崩溃恢复在窄窗口下可能接错一棒，已记录，建议下个迭代按 §9.4 的一行过滤修掉。
3. **P2 清单**（R2-3 / P2-2 / P2-3 / P2-4 / P2-5 / P2-7 / P2-8 / P2-9）随版本带出，别让它们在下一次复审里重新变成"新发现"。

**本轮我做的事 / 没做的事（便于你核对口径）**：做了 —— 指纹与用例计数、`source_delivery_id` 全链路核对、投递行清理点核对、`35 passed` 自跑、`flutter analyze` + `11 passed` 自跑、3 个探针（旁支闭合、同秒并列恢复、旁支恢复错位、双点名）、以及反例对照。没做 —— 未跑真实模型脚本、未启动桌面端、未把合成库截图当证据、未审查 R2-3（你没改）、未复跑你那个全量 pytest 任务（`ae72e874-…`），本报告的后端结论只基于上述两个文件与我自己的探针。

> 最后一句留给方法论：三轮下来真正会烧钱的两个缺陷（R2-1 / R2-2）都是**在全绿的情况下**被探针抓出来的 —— 第一轮 29 passed、第二轮 34 passed 都没红。所以 §9.3 那张"仍关闭"的表，请当回归依据，不要当验收依据。
