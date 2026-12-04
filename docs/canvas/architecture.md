# 画布架构与实施差异（2026-12-04）

## 实际实施 vs 规格

| 规格条目 | 实际实施 | 差异与依据 |
|---|---|---|
| §5.1 CGC 真实接入 | 独立 venv 安装 CGC 0.6.13；gateway 可启动；契约冻结（tools/call、query、index、OpenAPI） | G0 发现 B1/B2/B3 阻塞（cgc-compatibility.md），真实图谱验收阻塞；AW 侧按 provider Protocol 建设 |
| §5.3 Provider 接口 | `codegraph/contracts.py`：CodeGraphProvider Protocol + IndexGenerationSpec/GraphSnapshot 等 | 与规格一致；project() 目前只返回上游真实事实（Repository 级） |
| §5.2 快照 | `codegraph/snapshot.py`：扩展名过滤、排除规则、manifest（sha256）、拒绝 symlink | 与规格一致；TOCTOU 以"扫描时哈希 + stale 标记"实现 |
| §7 SQLite | Migration 27：workspaces/generations/jobs/documents/views/operations/revisions | 与规格 DDL 一致；FK + CAS 唯一索引；无硬编码旧版本号 |
| §8 REST | `api/routers/canvas.py`：index/jobs/documents/source/view/delete | 受鉴权（与其它 router 同一 guard）；expand/search 复用 documents 路径语义 |
| §9 工具 | 9 个 ToolSpec 注册（RunContext[SessionDeps]） | canvas_patch 需 canvas_edit（独立开关）；未注册删除工具（规格 §9 明确 V1 不暴露） |
| §10 事件 | catalog 登记 7 个事件；dispatcher 处理 canvas.* / codegraph.index.* | 复用现有 envelope；open_intent=true 且当前会话才切页签 |
| §11 前端 | RightDock 共用容器（检查器/画布页签）、CodeGraphView/MindMapView（React Flow）、SourcePreview（禁 dangerouslySetInnerHTML） | 旧 inspectorVisible 保留为默认页签；画布宽度独立偏好 |
| §12 双向引用 | MessagePayload.canvas_refs；validate_canvas_refs 服务端核验；metadata 持久化 | 最多 10 个引用；过期/跨会话/未知节点 → 409 |
| §2.2 布局 | 右侧容器 280–520px；窄屏占满一行 | 画布默认 480px（360–960 由 store 约束） |

## 依赖方向

API/Tool → Application Service（CanvasService）→ Repository/Provider。
`codegraph/` 不 import 前端/API router/RuntimeManager；前端不认识 CGC 原始结果。
入口文件（app.py / WorkbenchPage.tsx）只做装配与路由。

## 事实层与业务语义层

- CGC 事实（G0 B2：当前仅 Repository 级）origin=cgc_static；空结果不证明"无依赖"。
- 业务节点 origin=user/agent_proposed；business_child 必须单根树（服务端校验非空子树需 cascade）。
- 事实投影可展开/折叠/高亮；禁止 add/rename/delete 事实关系（nodesConnectable=false）。