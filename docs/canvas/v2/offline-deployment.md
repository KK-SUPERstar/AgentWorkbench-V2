# 离线部署说明（T5）

## 依赖锁定

- 精确版本与 SHA-256：`docs/canvas/v2/dependency-lock.md`、`docs/canvas/v2/grammar.sha256`
- CGC venv：`%LOCALAPPDATA%\AgentWorkbench\tools\cgc-venv`
- **禁止**依赖当前用户目录已有缓存作为正式部署前提——grammar 归档由安装脚本
  下载并校验后解压到 `%LOCALAPPDATA%\tree-sitter-language-pack\v1.29.0\libs`。

## 安装（Windows，离线网络可用）

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install_cgc_offline.ps1
# 自定义位置：
powershell -ExecutionPolicy Bypass -File scripts\install_cgc_offline.ps1 `
  -VenvDir C:\tools\cgc-venv -PythonExe G:\AgentWorkbench\.venv\Scripts\python.exe
```

脚本步骤：创建独立 venv → pip 安装锁定版本 → 下载 grammar 归档
（v1.29.0）→ SHA-256 校验（写入 `docs/canvas/v2/grammar.sha256`）→ 解压到
language-pack 缓存 → `cgc --version` + `cgc context list` 自检。

## 启动前检测

```powershell
powershell -ExecutionPolicy Bypass -File scripts\check_cgc_grammar.ps1
```

- cgc.exe 存在、`cgc --version` 通过、python/typescript/tsx 三 grammar 可加载、
  归档 SHA-256 与锁定值一致 → 退出码 0。
- 缺失或不兼容 → 退出码 2，输出安装指引；AW 画布此时返回真实
  `CGC_UNAVAILABLE`，聊天不受影响（fail-closed，不伪造图谱）。

## 空白环境重部署验证（T5 证据）

在 `%TEMP%\aw-blank-cgc-venv`（全新目录）执行安装脚本：
- venv 创建、依赖安装、grammar 下载解压、SHA-256 校验、`cgc --version`、
  `cgc context list` 全部通过 → 证明部署不依赖既有环境状态。
- 详见 `artifacts/acceptance/canvas-v2/t5/blank-env-report.json`。

## 许可证

第三方开源组件（CodeGraphContext、tree-sitter 系列、kuzu、ladybug、
falkorDB、zstandard 等）许可证见 `docs/canvas/v2/dependency-lock.md`；
分发时按各许可证保留版权与许可声明。