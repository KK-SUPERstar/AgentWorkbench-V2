# R3 群组产品线验收（进行中）

- 日期：2026-12-01
- 合并提交：`e1f27fe`（merge A 线至 `028e268`），主树 `feature/flutter-migration`
- 合并后准入：`artifacts/audit/admission-e1f27fe-1796139981.json`，checks=5 failed=0

## 一、M1 判定：通过（核心项）

| 验收项 | 证据 | 结果 |
|---|---|---|
| 状态机四态落库 | `_finish_group` 统一写 status，三条路径各断言 DB 终值 | PASS |
| D1 列表轮次真实 | Release 截图 10/∞，DB `deliveries=10`，`real-e2e.json` `delivery_count=10` | PASS |
| D2 三态渲染 | stop 后徽标「已结束」、副标题「手动接力」，不再出现「已暂停接力」 | PASS |
| 工程五项 | pytest 451 / 1 skip、analyze 0、test 96、gate 157（gaps 0）、hygiene 0 文件 | PASS |
| 真实 e2e | A 侧 17/17（五轮接力 count=10、插话、@定向、暂停/继续/停止、uncertain=0） | PASS |

Release 真实运行由 B 独立复跑：`028e268` 快照构建 93.4s，e2e 数据副本（42.8 MB，不写坏 A 的证据），`AW_BASE_DIR` / `AW_PYTHON` / `PYTHONPATH` 三处显式指定并自检。截图 `artifacts/harness/r3-a7b/page5.png`，95,196 B / 1424×861 / 24 会话。

## 二、未完成项（M2 前置，不阻塞 M1）

1. **WB-A9 实测证据缺失**：滚动语义（200 条长会话不塌陷、回到最新真到底）与失败三态（杀后端显示加载失败 + 重试恢复）目前只有 widget 测试背书，无真实运行截图。
2. **A10 文档与遗留**：`ARCHITECTURE-V2.md` §5.2.1 终态描述待与四态实现同步；`sessionWindowsSupported` 死代码待处理；工具卡无时间戳。
3. **两项 A7 遗留**：
   - `ended_reason` 机器码外露（`groups_page.dart:505/:519` 直接拼 `user_stop` / `single_speaker`）
   - `_finish_group` 无终态幂等，重复 stop 会 emit 两次

## 三、已知边界（不能写成就绪）

- **CI 未真跑**：见 `docs/audit/R3-B5-CI-EQUIVALENT.md`。本地按 `ci.yml` 顺序复跑通过，但远端 Actions 从未触发；全新 `pip install`、Flutter stable 浮动版本、干净机三项未证明。
- **CI 不含 `--strict-size`**：CI 绿的规模门禁意义弱于本地准入，口径待 B6 定。
- **群组页只验证了列表卡片**：详情页、@ 选择器、插话标记的 Release 目视未做，现有 96 个 widget 测试覆盖行为但非像素。
- **e2e 只有 doubao + xing 两个供应商**：多供应商兼容性未覆盖。

## 四、下一步

| 包 | 内容 | 归属 |
|---|---|---|
| WB-A9 + A10 | 滚动/失败态实测截图、文档同步、两项遗留修复 | A |
| R3-B9 | 复核 A9/A10，补齐群组详情页目视 | B |
| R3-B6 | `R3-ACCEPTANCE.md` 定稿、`r3-freeze` 标签、CI 口径决策 | B |

`r3-freeze` 现在**不打**。M1 过只说明产品主链成立，冻结要求 A9/A10 收口，否则冻结标签会覆盖一堆已知未验项。
