# 前后端能力对齐门禁（Feature Parity Gate）

日期：2026-12-01 · 分支 `feature/flutter-migration`
脚本：`scripts/check_feature_parity.py` · 基线：`docs/audit/feature-parity.json`
接入点：`scripts/check_boundaries.py` 第 5 条规则 + `.github/workflows/ci.yml`

## 1. 这条门禁要挡什么

后端面向用户的能力，不允许存在「接口在、界面无」的状态。以前这类问题靠人工复核——
R1 到 R2.2 的复核报告里连登六条缺口（R2-G1…R2-G6），说明人工清单挡不住持续漂移。
门禁把规则写成可执行判定：

| # | 规则 | 失败条件 |
|---|---|---|
| 1 | 每条后端路由必须有分类 | 路由不在清单里 → `unclassified route` |
| 2 | `user_action` / `configuration` 必须有真实 Flutter 页面入口 | 无 `ui`、`ui` 不在 `frontend/lib/ui/`、文件不存在、文件里没有对应调用 |
| 3 | `status` 必须有真实消费方 | 无 `ui` 或消费方里没有该接口的调用 |
| 4 | WebSocket 关键事件必须有订阅与消费位置 | `critical_events` 缺消费方，或消费方文件里没有该 kind |
| 5 | 豁免只对 `internal` / `webhook` / `health` 开放 | 豁免缺 `reason`/`owner`，或把用户接口硬标成内部接口 |
| 6 | 已知缺口是**身份白名单**，不是数量上限 | 当前缺口指纹不在 `known_gaps` 里（新增）、白名单里有但已不存在（修好没清理）、白名单被删导致回归隐形 |
| 7 | 前端调用必须能落到后端路由 | 动态路径未登记、或调用了不存在的接口 |

## 2. 当前基线（2026-12-01 实测）

```
routes: 139  flutter calls: 154
user_action 37  configuration 26  status 71  internal 4  health 1
known gaps: 0 detected / 0 registered   exemptions: 5   violations: 0   RESULT: PASS
```

139 = 138 个 router 装饰器 + `app.py` 的根路由。154 个调用点分布在 `ui/`（页面/对话框直连）
与 `core/api_client.dart`（封装方法）两层。

**缺口已清零**：R2-G1…R2-G11 全部闭环，139 条路由每条都有真实前端入口或被显式豁免。
白名单按**身份指纹**（`METHOD` + 归一化路径）冻结：**不能新增、不能等量替换、修好后不清理也算失败**。
数量只是结果，不是判据；`max_known_gaps` 这类数量上限已删除，因为它允许「删一条加一条」。
清零不等于关掉检查：白名单为空时，把任一条已接入路由改写为 `gap` 登记仍会 FAIL，
`tests/test_feature_parity_gate.py::test_empty_whitelist_still_rejects_new_gap` 锁住这条。

## 3. 分类口径

| 分类 | 含义 | 证据要求 |
|---|---|---|
| `user_action` | 用户主动触发的动作（发消息、停止、重试、恢复裁决） | 必须绑定 `frontend/lib/ui/` 下的页面或对话框 |
| `configuration` | 配置类写操作（模型、Agent、账号、订阅、Guard 设置） | 同上 |
| `status` | 只读状态/列表，供展示 | 绑定页面或状态消费方（store/socket 也算） |
| `internal` | 只给后端/内部编排用 | 路径必须落在 `/system/`、`/internal/`、`/events`，否则要 `forced_kind_reason` |
| `webhook` | 外部回调 | 路径必须含 `/webhook` |
| `health` | 健康检查 | 路径必须是 `/health` 或 `*/health` |

`internal` / `health` 的路径守卫是防绕过的关键：把 `/recovery/{id}/effects` 改成 `internal`
会被判 `kind does not fit path`，测试 `test_user_route_cannot_be_reclassified_as_internal` 锁住了这条。

## 4. 路径参数归一化与动态路径

- FastAPI `{delivery_id}`、Dart `$id`、Dart `${id}` 统一折成 `{}`。
- 模板匹配：段数相同，每段相等或任一侧是 `{}`。
- 精确命中优先：`GET /models/api` 同时像 `/models/{id}`，但完全相等的路由唯一确定，不要求登记。
- Dart 的 `?` 不是 query：`/agents/${a ? 'x' : 'y'}` 不会被截断（这是真实踩过的 bug，
  `normalize` 只在 `?` 后含 `=` 时才当 query）。
- 静态解析不出唯一路径的调用必须写进 `dynamic_calls`，例如：
  `POST /tasks/{}/{}` → `cancel/pause/resume`，`POST /agents/{}/{}` → `archive/unarchive`。

## 5. 入口证据链（三级，越往后越严）

1. **路径字面量**：UI 文件里直接写 `'/tasks/$id/budget'`；
2. **封装方法**：UI 调用 `api.taskBudget(...)`，且该方法在 `api_client.dart` 里映射到该路由；
3. **store 桥接**：UI 调 `store.retryTurn(...)`，`via: "retryTurn"`，门禁会回到
   `core/app_store.dart` 确认该方法体内确实打了 `/sessions/$id/retry`。

第三级是为了防止「页面里随便写个方法名」把缺口洗成已接入——`via` 声明必须能被方法体证伪。

## 6. 怎么加接口 / 加豁免

加一个后端路由后，门禁立刻失败（`unclassified route`）。处理方式只有三种：

1. 同步做 Flutter 入口，然后在 `feature-parity.json` 写 `kind` + `ui`（+ 需要时 `via`）；
2. 确属内部接口：写 `kind: internal` + `owner` + `reason`，路径要落在内部前缀内；
3. 确实做不完：写 `gap` + `stage` + `gap_reason`，**并且**把同一个 `METHOD /path` 指纹
   加进 `known_gaps` 白名单——这一步在评审里必须解释。

### 6.1 缺口身份白名单（2026-12-01 升级）

早期版本用 `max_known_gaps` 数量上限，它有三个漏洞：删一条旧缺口再加一条新缺口（等量替换）、
修好后不清理基线、以及修好的缺口回归时与「一直是缺口」无法区分。现在改成指纹集合对账：

```
detected   = 当前扫描出的缺口 { "GET /recovery/{}/effects", ... }
registered = known_gaps 白名单        { ... }
detected - registered  -> new capability gap          失败
registered - detected  -> baseline gap no longer detected  失败（提示清理）
```

结论是三条硬规则：

- **禁止新增缺口**：新指纹必须带着评审理由进白名单；
- **禁止等量替换**：删一条加一条时，两边都变成「新缺口」，数量不变也会失败；
- **禁止已修复缺口回归**：修好必须从白名单删除；将来再出现就是「新缺口」，无法伪装成历史遗留。

对应的负例测试：`test_new_gap_fails`、`test_equal_size_replacement_fails`、
`test_fixed_gap_reappearing_fails`、`test_stale_whitelist_entry_fails`；
独立复核脚本里也各有一条（`scripts/verify_parity_gate_negatives.py`，12 例）。

## 7. 首个强制映射用例（已闭环）

`GET /recovery/{id}/effects`（R2-G1，P0）：uncertain 裁决时用户看不到已执行的外部操作，
点了「重试/放弃」也不知道前面发生过什么。

2026-12-01 已接入：`tasks_page.dart` 在选中的投递下展示「外部副作用（N）」，逐条列出
`tool_name · status · policy [· error]`，并在重投前把未完成/未知的副作用写进确认框。
清单条目改为 `kind: status` + `ui: frontend/lib/ui/pages/tasks_page.dart`，同时从
`known_gaps` 删除，门禁回到 `32 detected / 32 registered`。

测试同步反向固定这一状态：`test_recovery_effects_stops_being_a_gap_once_bound` 断言它
**不再出现在缺失清单、且必须绑定页面**——旧断言（它必须是第一条缺口）已删除，因为留着
等于允许它退回缺口状态。

## 8. 已知限制（不掩盖）

- 只覆盖 `frontend/lib` 下的 Dart 源码，不解析生成的代码与 Rust/C++ 侧调用。
- `via` 桥接只做一级方法体匹配，若 store 方法内部又调了另一层封装，需要把 `ui` 直接指向页面并
  在页面里出现路径或封装方法，否则会判失败（保守方向，不会漏报）。
- `.github/workflows/ci.yml` 已就位，但**尚未在 GitHub Actions 上真实跑过**（仓库未推送）；
  本地验证以 `pytest` + 两个门禁脚本 + `flutter analyze/test` 为准。
