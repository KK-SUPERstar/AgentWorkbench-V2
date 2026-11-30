# 08 · 回滚记录

## 1. 回滚点

| 回滚点 | 类型 | 内容 | 恢复方式 |
|---|---|---|---|
| `backup/pre-flutter-migration` | git 轻量标签 | 迁移前 main@0a2d644 完整提交 | `git checkout backup/pre-flutter-migration` |
| `.snapshots/pre-flutter-migration.bundle` | git bundle | 全部历史与分支 | `git clone <bundle> <dir>` 或 `git fetch <bundle>` |
| `feature/flutter-migration` 各阶段提交 | 分支历史 | 每阶段可单独 revert | `git revert <sha>` |
| `feature/flutter-migration@b2c6075` | 分支 HEAD（S7 暂缓点） | S7b/S7b2 后的最新状态：功能补齐、Markdown 渲染、清单 67/70、ISSUE-019/020 记录 | `git checkout b2c6075` |

## 2. 回滚场景

### 2.1 迁移整体失败 → 回到迁移前

```bash
cd G:/AgentWorkbench
git checkout main
git reset --hard backup/pre-flutter-migration   # 丢弃迁移分支工作
git branch -D feature/flutter-migration          # 如需彻底移除
```

或从 bundle 恢复（仓库损坏时）：

```bash
git clone .snapshots/pre-flutter-migration.bundle G:/AgentWorkbench_restore
```

### 2.2 单阶段回退（保留后续阶段需评估）

```bash
git log --oneline feature/flutter-migration     # 找到阶段提交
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
- [ ] `python -m agent_workbench` 能启动旧 GUI
- [ ] 数据库可打开（`schema_migrations` 版本符合预期）

## 4. 记录

| 日期 | 操作 | 执行人 | 结果 |
|---|---|---|---|
| 2026-12-01 | 建立分支与备份（未执行回滚） | 主 Agent | 备份校验通过 |
| 2026-12-01 | 登记 S7c/S7d 回滚点：托盘与独立窗口代码可用 `git revert` 单独撤销；独立窗口默认关闭（`AW_SESSION_WINDOWS` 未设），撤销不影响主窗口 | 主 Agent | 新增回滚点，无回滚执行 |