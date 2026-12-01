# 08 · 回滚记录

## 1. 回滚点

| 回滚点 | 类型 | 内容 | 恢复方式 |
|---|---|---|---|
| `backup/pre-flutter-migration` | git 轻量标签 | 迁移前 main@0a2d644 完整提交 | `git checkout backup/pre-flutter-migration` |
| `.snapshots/pre-flutter-migration.bundle` | git bundle | 全部历史与分支 | `git clone <bundle> <dir>` 或 `git fetch <bundle>` |
| `main` 上的各阶段提交 | 提交历史 | 每阶段可单独 revert（分支 `feature/flutter-migration` 已于 2026-12-02 合并后删除） | `git revert <sha>` |
| `b2c6075`（S7 暂缓点） | `main` 历史 | S7b/S7b2 后的状态：功能补齐、Markdown 渲染、清单 67/70、ISSUE-019/020 记录 | `git checkout b2c6075` |
| `58ab457`（当前 HEAD） | `main` HEAD | 合并 Windows 崩溃对照实验并清理误入 scratch | `git checkout 58ab457` |
| `backup/pre-gui-removal` | git 轻量标签 | **移除旧 GUI 前**的完整状态 `ad6c274`（含 S7e 文档修正、r11 修订、托盘与门控窗口实现、旧 `ui/` 仍在） | `git checkout backup/pre-gui-removal` |
| `.snapshots/pre-gui-removal.bundle` | git bundle（`--all`） | 19,510,936 B，`git bundle verify` 报告记录完整历史；**按设计只到移除前 `ad6c274`**（不含 `bc14190` 之后的移除提交），用于回滚旧 GUI 移除本身 | `git clone .snapshots/pre-gui-removal.bundle <dir>` |
| `.snapshots/s7e-complete.bundle` | git bundle（`--all`） | 约 19.8 MB（以 `git bundle list-heads` 为准），`refs/heads/feature/flutter-migration` 等于生成时的 HEAD；含移除后全部提交（`bc14190` 起），用于整仓离线恢复 | `git clone .snapshots/s7e-complete.bundle <dir>` |

## 2. 回滚场景

### 2.1 迁移整体失败 → 回到迁移前

```bash
cd G:/AgentWorkbench
git checkout main
git reset --hard backup/pre-flutter-migration   # 丢弃迁移分支工作
git branch -D <branch>                           # 如需彻底移除其他分支
```

或从 bundle 恢复（仓库损坏时）：

```bash
git clone .snapshots/pre-flutter-migration.bundle G:/AgentWorkbench_restore
```

### 2.2 单阶段回退（保留后续阶段需评估）

```bash
git log --oneline main                          # 找到阶段提交
git revert <阶段提交sha>                          # 生成反向提交，保留历史可追溯
```

### 2.3 仅停用新版 GUI（保留代码）

- 不删除 `frontend/`，继续用旧 GUI：`.venv\Scripts\python.exe -m agent_workbench`（S1–S6 期间始终可用）。
- S7 移除旧 GUI 后如需恢复：`git revert <S7提交>`，并重新安装 `PySide6/qasync`（在回滚提交中已恢复依赖声明）。

### 2.4 运行数据回滚

- 迁移不改 schema，数据库文件可直接沿用；如需回到迁移前数据，使用迁移前备份库（若存在）替换 `%LOCALAPPDATA%\AgentWorkbench\*.db`，并删除 `-wal/-shm`。
- 日志目录 `logs/` 可整体删除，不影响业务数据。

## 3. 回滚验证清单

- [ ] `git status` clean，HEAD 指向目标提交
- [ ] `.venv` 依赖与 `pyproject` 一致（`pip install -e .` 后 `pytest` 全绿）
- [ ] `python -m agent_workbench` 能启动 FastAPI 后端（`--help` 输出 `agent-workbench-server` 参数）；桌面端用 Flutter Release（`start-gui.cmd`）
- [ ] 数据库可打开（`schema_migrations` 版本符合预期）

## 4. 记录

| 日期 | 操作 | 执行人 | 结果 |
|---|---|---|---|
| 2026-12-01 | 建立分支与备份（未执行回滚） | 主 Agent | 备份校验通过 |
| 2026-12-01 | 登记 S7c/S7d 回滚点：托盘与独立窗口代码可用 `git revert` 单独撤销；独立窗口默认关闭（`AW_SESSION_WINDOWS` 未设），撤销不影响主窗口 | 主 Agent | 新增回滚点，无回滚执行 |
| 2026-12-01 | 建立 `backup/pre-gui-removal` 标签与 `.snapshots/pre-gui-removal.bundle`（移除旧 GUI 前，`ad6c274`） | 主 Agent | `bundle verify` 通过；远端推送待网络恢复 |
| 2026-12-01 | 移除旧 PySide6 GUI 与专属依赖；`.venv` 卸载 PySide6/shiboken6/qasync | 主 Agent | 未执行回滚；移除后 pytest 246 passed、S1/S3 与 Flutter 桌面复验通过 |

## 5. 待办

- `.snapshots/pre-gui-removal.bundle` 有意停在 `ad6c274`（移除前），**不要**把它当作最新状态的备份；最新状态看 `.snapshots/s7e-complete.bundle`（每次新增提交后需重新生成）。
- `feature/flutter-migration` 仍未推送到 `origin`：本机访问 `github.com:443` 走代理 `127.0.0.1` 不通（`Failed to connect`）。网络恢复后执行 `git push -u origin feature/flutter-migration --tags`，使远端同时具备分支与两个备份标签。当前离线冗余：`.snapshots/s7e-complete.bundle`（最新全量，含移除后提交）与 `.snapshots/pre-gui-removal.bundle`（回滚移除本身，停在 `ad6c274`）。
