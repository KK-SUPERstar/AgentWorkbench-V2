# 画布运维：安装、诊断、重建、关闭与回滚（2026-12-04）

## 安装 CGC（G0 验证版本）

```powershell
# 独立 venv（不改 AW 主环境、不改系统 Python）
$venv = "$env:LOCALAPPDATA\AgentWorkbench\tools\cgc-venv"
& 'G:\AgentWorkbench\.venv\Scripts\python.exe' -m venv $venv
& "$venv\Scripts\python.exe" -m pip install "codegraphcontext==0.6.13"
```

锁定版本见 `docs/canvas/cgc-lock.txt`（codegraphcontext 0.6.13、kuzu 0.11.3、
ladybug 0.19.1、falkorDB 1.2.0 等）。

## 诊断

- `& "$venv\Scripts\cgc.exe" --version` → `CodeGraphContext 0.6.13`
- `& "$venv\Scripts\cgc.exe" doctor`（注意：GBK 控制台会崩 rich 输出；设 `PYTHONUTF8=1`）
- gateway 健康：`GET http://127.0.0.1:<port>/health` → `{"status":"ok"}`
- AW 侧：`GET /sessions/{id}/canvas/index` 返回 provider_ready 与 generation 状态

## 索引与重建

- 索引由 AI 工具 `codegraph_index`（read，不允许隐式 force）或 UI"重建索引"触发；
  受理返回 job_id（202 语义），不阻塞 turn。
- **G0 阻塞提醒**：CGC 0.6.13 gateway 后台索引不推进（B1）、索引无代码事实（B2），
  期间画布最多 Repository 级事实；不得宣称全项目图谱。
- 工作区变更后画布标记 stale；重新索引用新代数据库，验证成功后单事务切换 active_generation。

## 关闭与回滚

- 功能开关：未配置 provider 时画布显示"CGC 未安装或不可用"，聊天不受影响。
- 回滚：`git revert <canvas commits>`（G1–G4 提交独立可逆）；Migration 27 表保留
  不破坏旧数据；禁止启动时破坏性降级 migration。
- 磁盘清理：`<aw-data>/codegraph/<workspace_id>/` 下按代保留；无引用老代保留最近两代。
- 进程清理：gateway 由 AW ProcessManager 管理（loopback + 端口分配）；不得按进程名杀系统进程。

## 已知限制

- CGC 0.6.13 在本环境的三个阻塞（B1/B2/B3）见 cgc-compatibility.md。
- V1 不承诺实时文件监控；跨代同名符号消歧不充分时标记 orphan。
- loopback 不是同机恶意进程的安全边界；CGC 是本地受信依赖。