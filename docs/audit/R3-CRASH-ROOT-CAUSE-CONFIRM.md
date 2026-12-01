# R3 崩溃根因：B 侧独立复核（accessibility_bridge 空父指针）

- 日期：2026-12-01
- 复核人：B 线
- 上游材料：A 线 `docs/audit/R3-CRASH-INVESTIGATION.md` 与本机转储符号化结论
- 结论：**根因成立，属 Flutter Windows 引擎缺陷，不是本工程 Dart/业务代码的 bug**；churn 抑制只能降低触发概率，不能称为"已修复"

## 一、代码级确认（本机 SDK 源码逐行核对）

`G:\AgentWorkbench\.tools\flutter\engine\src\flutter\shell\platform\common\accessibility_bridge.cc`

```cpp
// 225 行
// Flutter's root node should never be reparented.
assert(child->parent());                       // 226：Debug 才有

// Skip nodes whose parents are unchanged.
if (child->parent()->id() == node_update.second.id) {   // 229：Release 直接解引用
```

- 226 行的 `assert` 只在 Debug 生效；Release（NDEBUG）把它编译掉，229 行就成了**无保护的 `nullptr->id()`**，`id()` 读 `this + 0x48` 附近——与转储记录的"读地址 0x48"完全吻合。
- `child` 来自 `tree_->GetFromId(child_id)` 且判过非空，所以崩溃只可能是"节点存在但没有父节点"，即**当前 AXTree 的 root 出现在某个 pending update 的 children 列表里**。这违反了引擎"root 永不被 reparent"的假设。

## 二、系统证据（本机，非推测）

| 时间（本地） | 事件 | 模块 / 偏移 |
|---|---|---|
| 14:36:51 | dump `7316` | — |
| 22:37:03 | Application Error | `flutter_windows.dll` / `0x3cf46` |
| 22:43:46 | Application Error | 同上 |
| 23:18:15 | Application Error | `0x3cf16`（另一构建批次） |
| 23:47:09 | Application Error | `0x3cf46` |

4 条事件日志同一模块、同一异常码 `0xC0000005`，偏移在 `0x3cf16` / `0x3cf46` 两个构建上稳定复现，指向同一函数同一指令。转储目录 5 份 `agent_workbench_ui.exe.*.dmp` 时间点与之一致。

## 三、B 侧实测：修复前后对照（这是本节唯一新增的事实）

| 版本 | 运行次数 | 结果 |
|---|---|---|
| `028e268`（A9 之前） | 3 次，`--page=5` Release | **3/3 退出码 `-1073741819`（0xC0000005）** |
| `711113c`（A9 之后） | 1 次，`--page=5` Release | 存活 149 秒，截图成功，**无新 dump、无新 Application Error** |

- 修复前的 3/3 崩溃是确定性事实。
- 修复后单次未崩，但样本只有 1 次、时长 149 秒，**不足以证明根因消除**：引擎里那行无保护解引用仍然存在，只要语义树再出现一次"root 进入 pending children"的组合就会崩。
- 因此正确表述是：**churn 抑制显著降低触发频率**，不是"崩溃已修复"。

## 四、触发条件（为什么建群/切页容易命中）

1. 语义树整体重建时，旧节点 id 被新树复用；
2. 某个 pending update 的 `children_in_traversal_order` 里保留了旧 parent 下的 child id；
3. 该 id 在新树里恰好是 root（parent 为 null）→ 命中 229 行。

建群流程会连续触发"列表刷新 → 选中 → 加载消息/进度 → 弹窗关闭 → IndexedStack 切页"，语义树在短时间内被重建多次，这是最容易凑齐上述三条的路径。

## 五、可选处理（按代价排序）

| 方案 | 做法 | 代价 / 风险 |
|---|---|---|
| A. 升级引擎 | 升 Flutter 到含上游修复的版本 | 根治；但 P0 锁 3.50.1，需用户拍板并重跑全部验收 |
| B. 引擎本地补丁 | 226 行改为 `if (!child->parent()) continue;` | 需自行重编 `flutter_windows.dll`，维护成本高；建议同时向上游报 issue |
| C. runner 层屏蔽无障碍桥 | 在 `windows/runner` 拦截 `WM_GETOBJECT`，不让 UIA 激活桥 | 实现简单、立刻生效；代价是**失去读屏支持**，属于产品取舍 |
| D. 继续降 churn | A9 已做：结构键隔离重建 | 只降概率，不消除 |

## 六、给冻结的门槛

- 不允许把本项写成"已修复"。冻结报告里必须写：**已知引擎缺陷（offset 0x3cf46），已做概率性规避，未根治**。
- 若选 C，要在冻结前明确记录"无障碍不可用"这条产品边界。
- 若选 A，重跑 P0–P9 全部真实运行验收后再解冻。
