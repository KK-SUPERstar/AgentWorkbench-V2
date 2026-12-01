"""群组验收工具（G2）。

只有群组会话会注入 `group_verdict` 回调；单聊与普通协作里该工具不会被注册，
所以模型无法在群组之外调用它。是否"末位成员"由运行时校验，模型的自我认知
不作为授权依据。
"""

from __future__ import annotations

import json
from typing import Any

from pydantic_ai import RunContext

from agent_workbench.tools.context import SessionDeps


def _json(data: dict[str, Any]) -> str:
    return json.dumps(data, ensure_ascii=False)


async def report_verdict(
    ctx: RunContext[SessionDeps], accepted: bool, reason: str = "",
) -> str:
    """提交本群组的最终验收结论。

    只有群组发言顺序的最后一位成员可以调用。accepted=true 会立即结束整个群组
    编排；accepted=false 会带着 reason 进入下一轮。

    Args:
        accepted: 任务是否通过最终验收。
        reason: 判定依据；驳回时写清需要修复什么，会原样进入下一轮接力头。
    """
    deps = ctx.deps
    if deps.group_verdict is None:
        return _json({"status": "denied", "error": "当前会话不在群组编排中"})
    if not deps.group_is_last_speaker:
        return _json({
            "status": "denied",
            "error": "只有发言顺序最后一位成员可以提交最终验收",
        })
    result = await deps.group_verdict(bool(accepted), reason or "")
    return _json(result)
