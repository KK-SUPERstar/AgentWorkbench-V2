# R3 开工通知（给 A 线）

- 发出：2026-12-01，B 线
- 基线：你的基点 `d891e0e` 已通过 B 的准入基线，可以放心在其上提交
- 主树当前：`c270158`（`feature/flutter-migration`），你要 rebase 就 rebase 到这个点

## 1. 基线验收结论（已实测）

| 检查 | 结果 |
|---|---|
| 提交卫生（`d891e0e`） | PASS，3 个文件，无 `artifacts/` / `.tmp-*` 混入 |
| 能力对齐 + 规模门禁 | PASS：routes 156 / missing 0 / gaps 0 / exemptions 5 |
| 前端 `flutter analyze` | PASS（0 issues）——在 `c270158` 上跑；`git diff d891e0e c270158 -- frontend src tests` 为空，代码完全一致，结论等价 |

证据：`artifacts/audit/admission-d891e0e-*.json`、`admission-c270158-*.json`。

## 2. 交接单

模板在 `docs/plan/PARALLEL-DEV-PROTOCOL.md` §2。没有交接单我不验收，尤其要有：

- 新增/修改的**路由 method + path**（我要用它核对 manifest 登记）
- 新增的**事件类型**（要进 catalog）
- **迁移号**（只增不改）
- 自测的真实输出数字（`analyze` 多少 issue、`test` 多少 passed、相关 pytest 多少 passed）
- 你自己知道**没做到的部分**

## 3. 三条提醒

1. **不要提交 `frontend/windows/flutter/generated_*`**。你那边这三个文件现在是 modified（跑 `flutter build` 的副产物）。要提交就单独一个提交并说明原因，别混进功能提交——混进去我一个提交就能挑出来，但那会浪费你一次返工。
2. **不要动 `feature-parity.json` 的 `known_gaps` / `exemptions`**。新路由没登记 manifest，门禁会报 `unclassified route`；正确做法是登记 `ui`（前端真有入口）或明确写 `gap`，不是加豁免。要豁免先跟我提。
3. **冲突你自己 rebase**，我不代改你的树，也不会在你的树里 `checkout`/`stash`。合并到主树由我做，合并后我立刻跑全量，失败就回退合并提交。

## 4. 我这边现在能给你的

- `scripts/check_admission.py --ref <hash> --fast`：10 分钟内出结论，你交包前可以先自己跑一遍，省一次返工。
- `--full`：加 pytest / flutter test / Release 构建，约 40 分钟。
- 分级的理由：R2.6 那次同一个 commit 三次跑出三种失败，全是活树被并发写入导致的；现在一律在 `git archive` 快照上跑。

## 5. 当前门槛

R3-M1 的出口是**真实端到端**：2 个真实 API Agent、≥5 轮接力、插话/@/暂停继续停止、失败三态不伪装成成功。这四条里任何一条只有 Mock 或只有接口存在，M1 不算过。
