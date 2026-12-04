# V2 根因报告（B1–B4）· 2026-12-05

- 实验根：`%TEMP%\aw-codegraph-lab\r5-20261205-000029`（新建，含 fixtures/stores/logs/codegraph）。
- 分支：`fix/codegraph-provider-integration`（基线 `fb8fdcf`）。

## B1：gateway 后台索引不推进 → 已按 V2 决策默认停用 gateway

- 事实：`POST /api/v1/index` 返回 job_id；轮询 60s 始终 `pending`、processed_files=0。
- 根因（源码定位）：`tools/handlers/indexing_handlers.py:89` 用
  `asyncio.run_coroutine_threadsafe(coro, loop)` 调度索引协程；gateway 进程里该 loop
  没有驱动，协程永不执行。
- 处置：V2 §2 冻结决策——默认停用 gateway 索引；AW Worker Provider 用 CLI 子进程
  （`cgc index <path> --context <ctx>`，CLI 进程内事件循环可跑完）。

## B2：索引成功但无代码事实 → 根因已定位并修复

### 根因（逐段取证）

| 阶段 | 取证 | 结论 |
|---|---|---|
| 0 配置 | context/backend/DB 实际路径 | 显式 `--db-path` 生效（B3 修复前提） |
| 1 discover | `--summarize` 输出 | Total scanned files=2，发现正常 |
| 2 parse | `TreeSitterParser('python')` 直接调用 | **grammar 加载失败** |
| 3-6 | 索引统计 | Function/Class/CALLS 全 0 |

`codegraphcontext/utils/tree_sitter_manager.py:58` 优先用
`tree_sitter_language_pack.get_language('python')`——该包在**运行时联网下载**
grammar（`parsers-windows-x86_64.tar.zst`，本机 connect timeout）；回退
`tree_sitter_languages` 未安装 → `ImportError` → 解析器产出 0 节点。

### 修复（经验证的兼容依赖组合）

```
tree-sitter==0.21.3
tree-sitter-languages==1.10.2   # wheel 自带 grammar，离线可用
```

验证（实验根内真实索引 + 查询）：

```
ctxA（py fixture）：File=2、Function=5、Class=1、Module=1、Parameter=2
  CALLS 边：run→handler_a、handler_a→helper_b（方向正确）
  IMPORTS 边：app.py→helpers
ctxC（ts fixture）：File=4、Directory=1、CONTAINS 边 5
```

注：`tree-sitter-languages` 与 `tree-sitter-language-pack` 在 tree-sitter
0.25.x 上 ABI 不兼容（`Language(ptr,name)` 构造签名变化），0.21.3 下
`Language(path,name)` 旧签名可用（FutureWarning 仅为弃用提示）。

### 语言覆盖缺口（已修复，如实记录过程）

初测时 CGC 的 TS/TSX grammar 只产 File/Directory 节点（`TreeSitterParser('typescript')`
返回 error: Invalid node type function_expression）——原因是回退包
tree-sitter-languages 的 TS grammar 与 language-pack ABI 不兼容。

修复：用 PowerShell 系统网络通道下载官方
`parsers-windows-x86_64.tar.zst`（v1.29.0，23MB），解压到 language-pack 缓存
（`%LOCALAPPDATA%\tree-sitter-language-pack\v1.29.0\libs`），恢复 tree-sitter 0.25.2。
离线验证：TS `functions=3`（entryPoint/routeTo/constructor）、`classes=1`（Gateway）；
TSX grammar 可加载。A02 现为真实 File/Function/Class 事实。

## B3：全局 Kuzu DB → 已用显式 context + --db-path 修复

- 事实：默认数据库实际打开 `%USERPROFILE%\.codegraphcontext\global\db\kuzudb`。
- 修复：`cgc context create <name> --database kuzudb --db-path <AW 数据根内文件>`
  实测生效（`cgc context list` 显示独立路径；查询日志 `source: context (ctx)`）。
- 隔离三层（`isolation.py`）：配置路径隔离 + 物理 DB 隔离（canonical path +
  文件身份）+ 查询/业务授权。失败 fail-closed（PROVIDER_ISOLATION_VIOLATION）。
- 负向验证：DB 落全局目录 / 越出允许根 / context 名不合规 → 全部拒绝。

## B4：GBK 崩溃 / stdio

- `cgc doctor`、`cgc stats` 在 GBK 控制台崩溃（rich console 编码）；
  全部子进程以 `PYTHONUTF8=1`、`PYTHONIOENCODING=utf-8` 启动（已验证）。
- stdio MCP E2E 未完成（harness 管道限制）；V2 不强制 stdio，CLI 子进程路线
  已完整验证。

## 真实集成验收

`scripts/acceptance_canvas_v2.py`（真实 cgc.exe 子进程 + 实验根）：
A01 Python 事实 4 项全过；A02 TS File/Function/Class 事实 3 项全过（grammar 离线就位）；
A03 隔离 2 项全过 → **8/8**。