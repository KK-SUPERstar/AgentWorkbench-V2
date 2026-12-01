# R3 群组会话：前端侧复核与修复记录

- 日期：2026-12-01
- 分支：`feature/flutter-migration`
- 前置提交：`8a7bda0`（群组功能）、`f3622ee`（文档）
- 本记录提交：`4e0ea0b`（前端缺陷修复）、`9db8517`（widget 测试）

## 1. 为什么要复核

`8a7bda0` 的交付说明里写「本机未安装 Flutter SDK，`flutter analyze`、widget 测试与 Release 构建未能在本环境执行」。

这台机器上有 Flutter（`G:\AgentWorkbench\.tools\flutter`，3.50.1 / Dart 3.14.0），所以这句话不成立 —— 前端根本没被验证过。实际跑一遍的结果是：**`flutter analyze` 报 37 个问题，其中 20 个是 error，整个 Flutter 客户端编译不过**。换句话说，那次交付只交付了后端。

## 2. 复核与修复结果

| 项 | 修复前 | 修复后 |
|---|---|---|
| `flutter analyze` | 37 issues（20 error） | **0 issues** |
| `flutter test` | 无法编译（`group_chat_test.dart` 自身报错） | **84 passed**（含群组 4 例） |
| `flutter build windows --release` | 未执行 | **成功** |
| 真实运行 | 未执行 | 群组页在 Release 里真实渲染（见 §4） |
| 后端 `pytest -q` | 443 passed / 1 skipped（对方报告） | **443 passed / 1 skipped**（本人复跑，258.49s） |
| `check_boundaries.py --strict-size` | PASS（156 路由） | **PASS** |

## 3. 修掉的 9 个真实缺陷

1. **导入路径错**：页面在 `lib/ui/pages/`，`../core/app_store.dart` 指向不存在的 `lib/ui/core/`，一个路径错连带 12 个 `undefined_class`。改 `../../core/*`、`../workbench/markdown_text.dart`。
2. **废弃入口**：`package:flutter/material.dart` 与 `material_ui` 混用，改为项目统一的 `package:material_ui/material_ui.dart`。
3. **未定义控制器**：`dispose()` 里调 `_nameController.dispose()`，字段实际叫 `_createController`；`_workspaceController` 从未释放。
4. **`const` 用运行时颜色**：`const Icon(..., color: colors.danger)` 两处 `invalid_constant`。
5. **`MarkdownText` 调用签名错**：真实签名是位置参数 `MarkdownText(this.text, {fontSize})`，原写法 `text:` 命名参数编译失败。
6. **打开新建群组对话框必崩**：把 `Flexible` 直接放进 `ListView`（父级不是 Flex），一开对话框就抛 `ParentDataWidget` 断言。改 `ConstrainedBox(maxHeight: 240)`。
7. **群组列表不刷新**：`refreshGroups()` 只做 `notifyListeners()`，`GroupsPage.build` 没监听 store，进群组页永远是空列表。包 `ListenableBuilder`。
8. **详情页进度恒为空**：读 `group.progress`（来自列表 JSON，后端列表不带 progress），改为 `store.groupProgressOf(id) ?? group.progress`，并同样包 `ListenableBuilder`，否则消息与轮次停在首帧。
9. **杂项 lint**：未使用的 `roleOf`、`prefer_is_empty`、多余插值、dialog 内误用 `State.mounted`（应 `context.mounted`）、`app_store` 的 `if (x != null)` 改 `?x`。

第 6、7、8 条不是 lint，是用户真会踩到的崩溃与空界面。

## 4. 可执行证据

- `frontend/test/group_chat_test.dart` 4 例（传输层 `MockClient`，断言真实请求）：
  1. 列表/消息/进度三个 GET 真的发出并渲染；
  2. 点成员 chip + 提交 → `POST /groups/{id}/messages`，body 含 text、`sender_session_id`、mention；
  3. 开始 / 暂停分别命中 `/start`、`/pause`；
  4. 新建群组 → `POST /groups`，body 含名称与 `user`/`speaker` 角色。
- `artifacts/harness/groups/page5.png`：Release 真实窗口，导航第 6 项「群组」高亮、标题「群组 0」、右上「+ 新建群组」、空态文案，左侧 21 个真实会话、顶部「WS 已连接」。
- `artifacts/harness/groups/page5.json`：`{"page":5,"bytes":90500,"width":1424,"height":861,"sessions":21}`。

## 5. 边界（不夸大）

1. 真实库里目前没有群组数据，所以截图是**空态**。群组的多轮接力、@、暂停/停止是在后端 25 项真实验收（`scripts/acceptance_group_relay.py`，对方执行）里覆盖的，**我没有在 UI 上跑一遍完整接力**，因为那需要消耗真实模型调用。UI 侧只能说"入口、读取、发送、控制、创建都确实打到真实 API"。
2. `acceptance_group_relay.py` 的 25/25 我未复跑，其结论仍归对方；本记录只对前端与回归负责。
3. `--page=5` 是群组页、`--page=6` 是设置页（页序在加入群组后变了），旧的 `--page=5` 探针截图含义随之改变，已在验收文档中标注。
4. 页序变化会让 `r2-freeze` 之前的截图脚本语义错位，但冻结标签指向的提交内容不受影响。

## 6. 并发与遗留清理

R2.6 验收时主工作树被并发写入（详见 `R2.6-ACCEPTANCE.md` §0）。该批 WIP 已被 `8a7bda0` 正式提交覆盖，因此：

- 两条排查用 `stash` 已核对：其多出的 `get_group` / `group_progress` 是早期接口，最终实现用 `group_detail` 统一，无独有功能；已 `drop`。
- `.tmp-r3-wip-backup/` 保留原样，作为当时的文件级快照，不参与构建。
