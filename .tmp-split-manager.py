"""一次性拆分脚本：把 RuntimeManager 的协作编排与任务预算/恢复方法移到 mixin。

只做机械搬移，不改任何逻辑表达式。
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(r"G:\AgentWorkbench")
MANAGER = ROOT / "src/agent_workbench/runtime/manager.py"

lines = MANAGER.read_text(encoding="utf-8").splitlines()

# 1-based -> 0-based。协作块 420..639，640 起是 shutdown；_collab_dict 683..698。
collab_block = lines[419:639]     # 420..639
dict_block = lines[682:698]       # 683..698

header = '''from __future__ import annotations

from typing import Any

from agent_workbench.domain.entities import Collaboration, Task
from agent_workbench.domain.enums import (
    CollaborationDirection,
    CollaborationMode,
    CollaborationStatus,
)
from agent_workbench.utils.ids import new_id


class CollaborationOpsMixin:
    """协作编排：启动、暂停、恢复、结束、成员消息与视角查询。

    拆出来是为了让 `RuntimeManager` 只保留会话调度主干；
    这些方法只依赖 manager 已备好的 `repo` / `bus` / `signals` /
    `event_bus` / `workers` / `deleting_sessions`，不持有额外状态。
    """

'''

body = "\n".join(collab_block).rstrip()
dict_part = "\n\n" + "\n".join(dict_block).rstrip() + "\n"
(ROOT / "src/agent_workbench/runtime/collaboration_ops.py").write_text(
    header + body + dict_part, encoding="utf-8"
)

# 从 manager 删除协作块（420..639）与 _collab_dict（682..698），保留 419 空行 + 640 起的 shutdown。
keep = lines[:419] + lines[639:681]
MANAGER.write_text("\n".join(keep).rstrip() + "\n", encoding="utf-8")

print("collab_ops lines:", len((header + body + dict_part).splitlines()))
print("manager lines:", len(MANAGER.read_text(encoding='utf-8').splitlines()))
