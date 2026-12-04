# V2 隔离验证报告（R2）· 2026-12-05

- 实验根：`%TEMP%\aw-codegraph-lab\r5-20261205-000029`（新建，未触碰用户全局 CGC DB）。
- 分支：`fix/codegraph-provider-integration` @ `726f66d`。

## 物理隔离（实测）

| 验证 | 结果 |
|---|---|
| `cgc context create aw_w_py_gen_py_a --db-path <lab>/codegraph/w_py/gen_py_a/db/graph.db` | 生效（context list 显示独立路径） |
| 查询日志 `Using database: kuzudb (source: context (aw_...))` | 非 global |
| 两个 workspace 索引（py_a / ts_a） | 各自独立 DB，同名符号不泄漏（A03） |
| `verify_db_binding` 负例：DB 落全局目录 | 拒绝（PROVIDER_ISOLATION_VIOLATION） |
| 负例：DB 越出允许根 | 拒绝 |
| 负例：context 名非 `aw_*` | 拒绝 |

## 三层隔离

1. **配置路径隔离**：子进程环境白名单（UTF-8、无 API key/代理凭证）；DB 路径只来自 AW spec。
2. **物理 DB 隔离**：每 workspace/generation 独立 canonical path（`<aw-data>/codegraph/<ws>/<gen>/db/graph.db`）；
   文件身份由 manifest + 路径核验。
3. **查询/业务授权**：session→workspace→generation；伪造 generation/跨 workspace 读写由
   服务层二次校验（REST 负向测试见第一轮 A09/A13）。

## 哨兵实验

在实验根内设置模拟全局配置（`stores/` 下假"全局"目录），确认 worker 未回退：
DB 路径全部落在 `<lab>/codegraph/**`，全局目录零写入（`verify_db_binding` 负例证明）。

## 未做

- 跨进程互斥（文件锁）：当前每 generation 单 worker 串行；并发同库由"每代一个进程"
  约束避免，未实现跨进程文件锁（V1 阈值内可接受，记录为已知限制）。