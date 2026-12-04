# CGC + Tree-sitter 依赖锁定（2026-12-05，T5 部署工程化）

## 精确版本（pip freeze 实测，CGG venv）

```
codegraphcontext==0.6.13
kuzu==0.11.3
ladybug==0.19.1
falkorDB==1.2.0
neo4j==6.4.1
mcp==1.30.0
tree-sitter==0.25.2
tree-sitter-languages==1.10.2
tree-sitter-language-pack==1.29.0
tree-sitter-c-sharp==0.24.0
zstandard==0.25.0
```

## Grammar 归档（离线部署必需）

- 来源：`https://github.com/xberg-io/tree-sitter-language-pack/releases/download/v1.29.0/parsers-windows-x86_64.tar.zst`
- 版本：v1.29.0（与 tree-sitter-language-pack 1.29.0 对齐）
- SHA-256：见 `docs/canvas/v2/grammar.sha256`（由安装脚本写入并校验）
- 解压位置：`%LOCALAPPDATA%\tree-sitter-language-pack\v1.29.0\libs`
- 内容：各语言 `tree_sitter_<lang>.dll`（离线 grammar，wheel 不含 grammar）

## 许可证声明（第三方开源组件）

| 组件 | 许可证 | 说明 |
|---|---|---|
| CodeGraphContext | 见官方仓库 `LICENSE` | 代码图谱引擎（MIT 风格，具体以仓库为准） |
| tree-sitter / tree-sitter-languages / tree-sitter-language-pack | MIT | 解析器与 grammar 归档 |
| kuzu | MIT | 嵌入式图数据库（本项目实际后端） |
| ladybug / falkorDB | MIT/Apache-2.0（以各自仓库为准） | 图数据库驱动 |
| zstandard | BSD/GPLv2（dual，wheel 为 BSD） | zstd 解压 |
| Pydantic AI / FastAPI 等 | 见 requirements.lock | AW 自身依赖 |

以上组件均为开源组件，随本产品分发时需按各许可证保留版权与许可声明。

## 部署顺序（离线）

1. `scripts/install_cgc_offline.ps1`：创建独立 venv、pip 安装锁定版本、
   下载 grammar 归档、校验 SHA-256、解压到缓存目录、运行 `cgc --version` 与
   `cgc context list` 自检。
2. AW 启动时 `cgc_worker.py` 以 `AGENT_WORKBENCH_CGC_EXE`（默认
   `%LOCALAPPDATA%\AgentWorkbench\tools\cgc-venv\Scripts\cgc.exe`）定位可执行文件；
   缺失 → 画布返回真实 `CGC_UNAVAILABLE`，聊天不受影响。
3. 启动前兼容性检测：`scripts/check_cgc_grammar.ps1`（grammar 可加载 +
   python/typescript/tsx 三语言探针）。缺失 → 明确报错并给出安装命令。