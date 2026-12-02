# V3 前端架构审计与改造方案（2026-12-02）

> 依据：AgentWorkbench V3 核心架构（员工/任务会话/群组/工作区严格解耦）
> 角色：Agent B（前端建设），基线 `feature/web-frontend`

## 一、当前前端架构现状

### 1. 侧栏（`Sidebar.tsx`）

| 现状 | V3 要求 | 差距 |
|---|---|---|
| Agent 卡片列表 + 最近会话折叠区 | Agent 资源 + 日常对话 + 任务会话 + 群组入口 | 缺独立员工管理页；日常对话未独立 |
| `selectedSessionId` 全局单例 | 按会话类型（direct/task/group）独立选中 | **G11 违规**：全局选中推断发送目标 |
| AgentCard 悬停 Popover 显示任务 | Agent 状态由运行实例聚合 | 部分满足（`agent-task-map.ts` 已聚合） |
| 无群组入口 | 群组作为一级业务入口 | **缺失** |

### 2. 会话创建（`NewSessionDialog.tsx`）

| 现状 | V3 要求 | 差距 |
|---|---|---|
| Agent 可选（`agentId`） | 创建任务会话必须选 Agent | 部分满足 |
| 工作区可选（`workspace` 空则 null） | 任务会话工作区**必填** | **G03 违规** |
| 无会话类型区分 | direct/task/group 三种类型 | **缺失** |
| 无日常对话入口 | 创建 Agent 自动分配默认工作区后可对话 | **缺失** |

### 3. 群组创建（`CreateGroupDialog.tsx`）

| 现状 | V3 要求 | 差距 |
|---|---|---|
| `member_session_ids`（选 Session） | `agent_id`（选 Agent 员工） | **G02 违规** |
| 无群组工作区 | 群组级工作区绑定 | **缺失** |
| 无 GroupSession | GroupSession 独立会话 | **缺失** |

### 4. 状态管理（`stores/app.ts`）

| 现状 | V3 要求 | 差距 |
|---|---|---|
| `selectedSessionId: string \| null` | 按 conversation_type 分桶 | **G11 违规** |
| `selectedGroupId: string \| null` | 与 selectedSessionId 合并 | 冗余 |
| `openTabs: string[]`（仅 Session） | 三类会话独立标签 | **缺失** |
| 无草稿/滚动/附件状态隔离 | 三类会话独立状态容器 | **缺失** |

### 5. 标签页（`TabBar.tsx`）

| 现状 | V3 要求 | 差距 |
|---|---|---|
| 仅 Session 标签 | direct/task/group 三类标签 | **缺失** |
| `openTabs` 仅 Session ID | 三类会话统一管理 | **缺失** |

### 6. 事件分发（`dispatcher.ts`）

| 现状 | V3 要求 | 差距 |
|---|---|---|
| `sessionId === selectedSessionId` 判断 | 按 conversation_id 过滤 | **G11 违规** |
| 无 conversation_type 概念 | 按类型路由失效 | **缺失** |

### 7. API 类型（`types.ts`）

| 现状 | V3 要求 | 差距 |
|---|---|---|
| `Session.agent_id` 可空 | 任务会话必须绑定 Agent | 部分满足 |
| `Session.workspace_path` 可空 | 任务会话必须绑定工作区 | **G03 违规** |
| `Group.members` 用 `session_id` | 应用 `agent_id` | **G02 违规** |
| 无 `DirectChat` 实体 | 日常对话实体 | **缺失** |
| 无 `GroupSession` 实体 | 群组会话实体 | **缺失** |
| 无 `conversation_type` 枚举 | direct/task/group | **缺失** |

## 二、V3 前端改造阶段

### V3.0-F（前端审计，本文档）

完成现状审计，输出差距清单。

### V3.1-F（员工资源独立管理）

- 新增 Agent 管理页（`/agents`）：创建/编辑 Agent（名称/模型/角色/技能/工作区自动分配）
- 侧栏 Agent 区改为入口卡片，点击进入 Agent 详情
- AgentCard 保留悬停 Popover

### V3.2-F（三种创建流程）

- 新建 Agent：名称/模型/角色/技能；**不显示工作区选择**（后端自动分配）
- 新建任务会话：Agent（必选）+ 工作区（必选）+ 任务目标
- 新建群组：选择 Agent 员工（非 Session）+ 群组工作区 + 协作方式

### V3.3-F（三类会话独立状态容器）

- Store 拆分：`selectedDirectChatId` / `selectedTaskSessionId` / `selectedGroupSessionId`
- TabBar 支持三类标签
- 草稿/滚动/附件状态按 conversation_id 分桶
- 发送操作显式传入 conversation_type + conversation_id

### V3.4-F（群组选择 Agent + 实时消息）

- CreateGroupDialog 改为选 Agent（非 Session）
- GroupDetail 显示 Agent 成员（非 Session 成员）
- 群组消息走独立 conversation_id

### V3.5-F（控制入口及状态展示）

- 执行控制面板按 conversation_type 路由
- 预算/权限/取消按会话隔离

### V3.6-F（前端回归 + 真实交互验收）

- 全量 Playwright 回归
- 三类会话隔离验收

## 三、可独立实施的前端改动（无需后端先动）

| 改动 | 文件 | 风险 |
|---|---|---|
| CreateGroupDialog 选 Agent 而非 Session | `CreateGroupDialog.tsx` | 需后端 `agent_id` 字段 |
| Store 增加 conversation_type 分桶 | `stores/app.ts` | 影响面大 |
| TabBar 三类标签 | `TabBar.tsx` | 中 |
| NewSessionDialog 工作区必选 | `NewSessionDialog.tsx` | 低（前端校验） |
| Agent 管理页 | 新文件 | 低 |

## 四、依赖后端的改动

| 改动 | 依赖 |
|---|---|
| GroupMember 用 agent_id | 后端 Migration 18+ |
| DirectChat 实体 | 后端 Migration 19+ |
| GroupSession 实体 | 后端 Migration 20+ |
| conversation_type 枚举 | 后端 API 契约 |
| 默认工作区自动分配 | 后端 Agent 创建逻辑 |

## 五、现有功能保留清单

- 工作台时间线（虚拟滚动/流式/Markdown/工具卡）
- 群组接力/插话/点名/暂停/恢复/打断
- 拓扑 React Flow 有向图
- 任务预算/恢复/核验
- 监督摘要/告警
- 记忆空间/条目/授权/审计/文件
- 设置模型 CRUD/探测/Agent/账号/运行时
- Execution Control Plane 契约接入
- 进程生命周期（后端独立服务）
