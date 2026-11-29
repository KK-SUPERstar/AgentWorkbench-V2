# P3 / P4 真实验收报告

日期：2026-11-29（America/Phoenix）  
项目：`G:\AgentWorkbench`  
模型：DeepSeek `deepseek-v4-pro`，`https://api.deepseek.com`  
原则：以下结果全部来自真实模型端到端运行；单元测试只作为回归补充，不作为验收依据。

## 一、结论

P3 与 P4 的目标项均通过真实验收。共发现并修复 2 个真实缺陷：

1. 显式通信图中，无出边的会话被旧兼容逻辑回投给发起者，导致顺序拓扑多出投递。
2. 执行事件采集把最终模型输出记为 `assistant_done`，未统一为监督侧可消费的 `model_output`；同时每 token 增量被写入审计表造成噪声。

验收脚本与证据均已落盘，运行数据保留在 `.acceptance/`（已 gitignore）。

## 二、P3 结果

| 项目 | 结果 | 关键证据 |
| --- | --- | --- |
| 20 次连续 relay | 通过 | 20 条 delivery 全部 completed；21 个 turn 全部 completed；20 个唯一投递键；275.61 秒；121 次模型请求；无人工唤醒 |
| active 模式工具调用 | 通过 | 真实模型调用 `send_message`，工具结果 `queued`，投递最终 completed；双方 turn completed |
| 顺序拓扑 A→B→C | 通过 | 2 条投递，3 个 turn，C 无出边后终止，无回投 |
| 循环拓扑 A→B→C→A | 通过 | 3 条投递，4 个 turn，达到预算后结束 |
| 广播拓扑 A→B、A→C | 通过 | 2 条投递，3 个 turn，两个目标均完成 |

证据文件：

- `artifacts/acceptance/p3_relay20.json`
- `artifacts/acceptance/p3_active.json`
- `artifacts/acceptance/p3_topology.json`

P3 20 次 relay 的 usage 汇总：input 86,140；output 7,055；requests 121；tool_calls 0。

## 三、P4 结果

| 项目 | 结果 | 关键证据 |
| --- | --- | --- |
| 断网恢复 | 通过 | 首次连接 `127.0.0.1:9` 失败：`ModelConnectionError: Connection error.`；同会话切回真实 DeepSeek 后返回 `NET-BACK-OK`，无需重启会话 |
| 程序重启恢复 | 通过 | 第一阶段进程退出前 delivery 为 `queued`、turns=0；新进程启动后 delivery completed、1 个 turn completed、输出 `RESTART-OK`，恢复耗时 13.45 秒 |
| 3 分钟空闲自动唤醒 | 通过 | 无任何唤醒信号入队；180 秒 watchdog 扫描后真实模型执行，191.11 秒完成，输出 `IDLE-WAKE-OK` |
| 重复投递防护 | 通过 | 真实模型同一 turn 调用 `send_message` 两次；第一次 queued，第二次返回“重复投递已忽略”；最终只有 1 条投递 |
| 长时间工具执行与取消 | 通过 | 真实模型启动 90 秒 PowerShell 循环；取消后 turn/tool 均 cancelled，取消延迟 4.19 秒；心跳文件 4 秒内无增长 |
| 执行事件采集 | 通过 | 真实模型写入文件并执行 pytest；事件包含 `tool_call`、`tool_result`、`command`、`file_change`、`test_result`、`model_output`、`turn_finished`；含 usage |

证据文件：

- `artifacts/acceptance/p4_network.json`
- `artifacts/acceptance/p4_restart.json`
- `artifacts/acceptance/p4_idle.json`
- `artifacts/acceptance/p4_duplicate.json`
- `artifacts/acceptance/p4_cancel.json`
- `artifacts/acceptance/p4_execution_events.json`

执行事件验收中的真实结果：`event_probe.txt` 内容为 `EVENT-OK`；pytest 退出码 0；usage 为 input 5,627 / output 327 / requests 3 / tool_calls 2。

## 四、代码改动

- `runtime/manager.py`：显式图不再走旧回投 fallback；新增 180 秒 idle watchdog 与 `scan_pending()`。
- `runtime/execution_recorder.py`：新增执行事件采集；统一 `model_output`；记录 command/file_change/test_result 与 usage；跳过逐 token 增量。
- `storage/migrations.py`：迁移 3，新增 `execution_events` 及索引。
- `domain/entities.py`、`storage/repositories.py`：`ExecutionEvent` 实体与仓储。
- `application/service.py`：默认启用执行事件采集，新增查询入口。
- `config.py`：`DEFAULT_IDLE_SCAN_INTERVAL`（可由 `AGENT_WORKBENCH_IDLE_SCAN_SECONDS` 覆盖）。
- `tests/test_execution_events.py`：采集器回归测试。
- `scripts/acceptance_p3*.py`、`scripts/acceptance_p4*.py`：本轮真实验收脚本。

## 五、剩余问题

1. 断网注入使用关闭的本地端口，产生真实连接错误，但不等于运营商级断网；未测试 DNS 污染、TLS 中断、长连接半开。
2. 重启验收是“进程正常退出后重启”，未做运行中强杀；强杀后的 `uncertain` 不重放路径仍只有代码与单元测试覆盖。
3. 3 分钟空闲唤醒是固定 180 秒轮询；没有 UI 指示、没有指数退避、没有按会话优先级。
4. 长命令取消延迟 4.19 秒；未单独验证“模型网络请求进行中取消”和“工具已产生外部副作用后取消”的边界。
5. `task_id` 目前取 turn_id 或 collaboration_id，没有独立 Task 实体；跨轮任务聚合需要后续任务模型。
6. 执行事件没有保留每个 token 的流式增量（有意跳过）；如果监督需要逐字回放，需要另设原始流日志。
7. 记忆与上下文审计见 `docs/MEMORY-AUDIT.md`；项目记忆、共享记忆、跨模型迁移、记忆管理 UI 均未实现。
8. Supervisor Agent 仅完成设计，未实现；本轮未接真实 Web Agent、未拆独立后台进程、未增加外部通信协议、未创建子 Agent。

## 六、回归

- `python -m pytest -q`：26 passed（执行事件新增 1 项测试）。
- 所有验收均使用真实 `deepseek-v4-pro`；脚本不含 mock/fixture 替代模型执行。

## 七、Git 记录

验收代码、脚本与证据提交：

- `0a07d41` `feat: real P3/P4 acceptance, execution audit, supervisor design`

前置架构提交：

- `bc5a500` `feat: editable directed collaboration edges in UI`
- `4ca3b2a` `feat: real Playwright web adapter contract behind adapter boundary`
- `2ca76b3` `feat: event-driven multi-agent runtime with unified adapters`

本报告随后可能单独提交文档修正，不改变上述验收代码与证据的归属。
