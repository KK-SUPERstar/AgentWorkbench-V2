# 06 · 问题修复记录

> 编号 `ISSUE-xxx`；每条记录现象、根因、修复、验证、关联提交。未解决项标注 `OPEN`。

## ISSUE-001 Flutter SDK 首次运行 `git fetch --tags` 失败（已规避）

- 现象：`flutter --version` 报 `Command exited with code 128: fetch --tags`，`Connection was reset`（访问 github.com）。
- 根因：Flutter 工具启动时校验版本会尝试拉取 tags，本机到 GitHub 连接被重置。
- 影响：仅提示，版本号/引擎/Dart 正常；不影响 `flutter doctor`、`flutter pub get`（pub.dev 可达）与 Windows 桌面构建。
- 处理：使用官方 stable zip（3.50.1）本地安装，不依赖 flutter 的 git 远程；构建时不再检查远端。
- 验证：`flutter --version` 输出 Framework/Engine/Tools 完整；`flutter doctor` 五项通过。
- 提交：S0。

## ISSUE-002 git-bash `/tmp` 与 Windows Python 路径不一致

- 现象：curl 写入 `/tmp/x.json`，Windows Python `open('/tmp/x.json')` FileNotFoundError。
- 根因：MSYS `/tmp` 映射到 MSYS 根，Windows 原生 Python 不识别。
- 处理：统一使用 `C:/Users/admin/AppData/Local/Temp` 作为临时目录。
- 提交：S0。

## ISSUE-003 系统 Python 为 3.13，项目要求 3.12

- 现象：直接 `python` 可能使用 3.13，与 `pyproject` 约束不符且缺依赖。
- 处理：所有后端命令显式使用 `.venv/Scripts/python.exe`；新增脚本内固定该解释器。
- 提交：S0。

## 待观察（OPEN）

- Flutter Windows 首版构建需下载 `download.flutter.io` 引擎产物，若网络受限需配置镜像（`FLUTTER_STORAGE_BASE_URL`）。S2 验证。