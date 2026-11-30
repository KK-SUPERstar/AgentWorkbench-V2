# 02 · 开发进度

> 每次阶段结束更新本文件并单独提交。状态：`未开始 / 进行中 / 完成`。

## 总览

| 阶段 | 状态 | 完成时间 | 提交 | 证据 |
|---|---|---|---|---|
| S0 基线与安全 | 完成 | 2026-12-01 | 见 `git log` | 分支、tag、bundle、docs、flutter doctor |
| S1 FastAPI 层 | 未开始 | — | — | — |
| S2 Flutter 外壳 | 未开始 | — | — | — |
| S3 工作台 | 未开始 | — | — | — |
| S4 五大页面 | 未开始 | — | — | — |
| S5 对话框全集 | 未开始 | — | — | — |
| S6 七类日志 | 未开始 | — | — | — |
| S7 验收与移除旧 GUI | 未开始 | — | — | — |

## S0 基线与安全（完成）

已完成：

1. 迁移分支 `feature/flutter-migration`（基于 main@0a2d644）。
2. 完整备份：
   - 轻量标签 `backup/pre-flutter-migration`（指向 0a2d644）
   - 全历史 bundle `.snapshots/pre-flutter-migration.bundle`（16MB，`git bundle verify` 通过）
   - 恢复方式见 `08-ROLLBACK.md`
3. `.gitignore` 新增 `.tools/`（Flutter SDK 不入库）。
4. Flutter SDK 3.50.1 / Dart 3.14.0 安装于 `G:\AgentWorkbench\.tools\flutter`；`flutter doctor`：Flutter ✓、Windows ✓、Visual Studio ✓（Community 2026 18.12 + C++）、Chrome ✓、Android ✓；仅 maven.google.com 网络告警（不影响 Windows 桌面构建）。
5. 后端依赖 `fastapi 0.165.0 / uvicorn 0.55.0 / websockets 17.4` 装入 `.venv`。
6. `docs/migration/` 九件套建立，功能清单 22 后端项 + 68 前端项 + 8 日志项。

验证命令与结果：

- `git branch --show-current` → `feature/flutter-migration`
- `git bundle verify .snapshots/pre-flutter-migration.bundle` → 通过
- `.tools/flutter/bin/flutter --version` → 3.50.1 / Dart 3.14.0
- `.venv/Scripts/python.exe -c "import fastapi,uvicorn,websockets"` → OK

遗留/注意：

- Flutter SDK 首次运行会尝试 `git fetch --tags`（GitHub 被重置连接），不影响本地版本与构建；后续离线运行即可。
- `maven.google.com` 超时只影响 Android 构建，Windows 桌面用 `download.flutter.io`。

## 阶段记录模版

- 阶段：Sx
- 变更文件：
- 新增接口：
- 已核对功能项（ID）：
- 真实测试与证据：
- 已知问题：