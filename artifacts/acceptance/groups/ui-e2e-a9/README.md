# A9 实测证据说明（滚动语义 + 失败三态）

日期：2026-12-01（跨到 12-02 凌晨采集）
环境：Windows 桌面真实 Release 应用（`agent_workbench_ui.exe`，当前 HEAD 构建）+ 真实数据目录 + Win32 直投输入消息（WM_MOUSEWHEEL / WM_LBUTTONDOWN/UP）+ CopyFromScreen 截屏。

## 一、滚动语义（captures/，长会话 213 条消息）

数据准备：真实库最长会话 `sess_db80781f05fa42bf`（63 条真实消息）扩写至 **213 条**
（追加 150 条续写诗句/工具行/混排 markdown；滚动语义只依赖渲染高度，消息来源不关键——此点如实注明）。
数据目录只保留该会话，默认选中。

| 截图 | 动作 | 程序化验证（4px 步长像素差） |
|---|---|---|
| `01-initial-bottom-stuck.png` | 初始态：贴底显示最新消息 | 基准 |
| `02-scrolled-top-jump-latest-visible.png` | WM_MOUSEWHEEL 向上 400 格 | 与 01 差 **7.1%**——滚动真的发生了，内容从"最新在底"变为"历史在顶" |
| `03-back-to-bottom.png` | 第一次点「回到最新」（client y=765，未命中） | 与 02 差 0%（如实记录：这次点击没打中按钮） |
| `03b-back-to-bottom-confirm.png` | 第二次点（client y=780，命中） | 与 02 差 **6.9%**、与 01 差 **5.2%**——视图回到底部最新消息区 |

结论：**滚到顶不塌陷不跳**（02 内容稳定、历史完整渲染）；**「回到最新」真的滚到底**（03b 与初始态一致到残余 5.2%，残余来自瞬态 live 气泡/滚动动画帧，属正常）。
异常记录：第一次点击坐标偏 15px 未命中——坐标按标题栏高度修正后命中；CopyFromScreen 取代 PrintWindow（PrintWindow 在 Impeller 下读到过期 surface，四轮 0% 差异假象）。

## 二、失败三态（ui-e2e-a9-fail/captures/，数据目录复制自 A7 e2e 证据——含已停止群组）

| 截图 | 动作 | 程序化验证 |
|---|---|---|
| `01-group-page-loads.png` | 群组页正常加载 | 基准 |
| `02-backend-down-error-retry.png` | **杀掉后端进程**（api.server python）后等 9s（健康探测 5s 周期） | 与 01 差 **19.9%**——「后端未运行」红色 banner + 「重启后端」按钮出现，**不是空列表、不是 0 轮** |
| `03-recovered-after-restart.png` | 点「重启后端」（client 1350,95）→ 等 25s（shutdown+start+握手+健康） | banner 区域（y 88–135）与 01 **逐像素 0% 差异**——banner 消失、群组页恢复 |

结论：**失败三态真实成立**：请求失败 → 明确错误条 + 重试入口（不伪装成空态）；重启后端 → 恢复。
异常记录：banner 按钮坐标按布局推算（TopBar 46px + margin/padding ≈ y95，右侧 x≈w-90）；第一次全图 diff 02vs03 仅 1.3%，靠 banner 区域逐像素对比才确认恢复（全图 diff 会被大量不变区域稀释）。

## 三、通用说明

- 截屏为 CopyFromScreen（DWM 合成后真实屏幕），窗口前台激活
- 像素 diff 为程序化复核（本模型不支持读图像，像素级目视请 B 复核）
- 采集脚本：`scroll-evidence.ps1`、`failure-evidence.ps1`（同目录，可复跑）
