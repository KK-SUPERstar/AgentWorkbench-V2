"""A02 / A07：重试与恢复共享的"持久化执行输入"构造器与失败策略。

背景（docs/audit/ARCHITECTURE-IMPROVEMENT-2026-12-03.md）：

- A02：重试正文只带群组目标、轮次和错误，没有失败轮次的原始输入；
  模型会话历史是唯一任务存储时，历史保存失败就会让重试"忘记任务"。
  这里把原始输入（消息 ID / 原文 / 任务修订 / 来源投递 / 失败 turn /
  最近有效交接 / 明确继续指令）显式持久化并复用。
- A07：模型请求尝试、工具错误重试、整棒恢复三套计数语义不同，
  统一由一个失败策略给出 retry / wait / manual-review / stop。

本模块不依赖 runtime 其它模块，只做纯数据构造，便于单测与复用。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

# 首次失败后允许的整棒重试次数（第六次失败结束）。
DEFAULT_BATON_RETRY_LIMIT = 5

# 连续工具错误超过该次数按"错误重试"处理（正常工具循环不计数）。
TOOL_ERROR_STREAK_LIMIT = 5


@dataclass(slots=True)
class RetryContext:
    """一次重试/恢复所需的持久化执行输入。"""

    group_id: str
    group_name: str
    objective: str
    round_no: int
    task_id: str | None
    task_revision: int
    original_message_id: str | None
    original_text: str
    source_delivery_id: str | None
    failed_turn_id: str | None
    last_handoff: str
    error_text: str
    attempt: int
    limit: int
    kind: str = "retry"  # retry | recover
    continue_instruction: str = ""
    extra_lines: list[str] = field(default_factory=list)

    def render(self) -> str:
        """渲染成投递正文；系统提示与用户原话各保留身份，不相互覆盖。"""
        header = "【群组接力·重试】" if self.kind == "retry" else "【群组恢复】"
        lines = [
            f"{header}群组：{self.group_name}",
            f"群组目标：{self.objective or '（无）'}",
            f"当前轮次：第 {self.round_no} 轮",
        ]
        if self.task_id:
            lines.append(f"任务：{self.task_id}（修订 {self.task_revision}）")
        if self.original_message_id:
            lines.append(f"原始消息：{self.original_message_id}")
        lines.append("")
        lines.append("【你这一棒要完成的任务（用户原话，不得改写或省略）】")
        lines.append(self.original_text or "（无原始输入，请向用户确认这一棒的具体目标）")
        if self.last_handoff.strip():
            lines.append("")
            lines.append("【上一棒的有效交接】")
            lines.append(self.last_handoff.strip())
        if self.source_delivery_id:
            lines.append("")
            lines.append(f"【来源投递】{self.source_delivery_id}（失败轮次 {self.failed_turn_id or '未知'}）")
        lines.append("")
        lines.append(f"【上一次执行失败】{self.error_text or '未知错误'}")
        lines.append(self.continue_instruction or "请重新完成你这一棒的任务；完成后照常交给你后面的成员。")
        if self.attempt:
            lines.append(f"（第 {self.attempt}/{self.limit} 次重试）")
        for extra in self.extra_lines:
            lines.append(extra)
        return "\n".join(lines)


class RetryContextBuilder:
    """从持久化状态构造 :class:`RetryContext`（重试与恢复共用）。"""

    def __init__(self, repo):
        self.repo = repo

    def _original_text(self, turn: Any) -> tuple[str | None, str]:
        """失败轮次的原始用户输入：优先取该 turn 的 user 消息。"""
        if turn is None:
            return None, ""
        for message in reversed(self.repo.messages.list(turn.session_id)):
            if message.turn_id == turn.id and message.role == "user":
                return message.id, message.content
        return None, ""

    def _last_handoff(self, group_id: str, *, exclude_turn_id: str | None) -> str:
        """最近一次有效交接（同群组会话里上一条 agent 输出）。"""
        conversation_id = f"group:{group_id}"
        try:
            rows = self.repo.conversations.latest(conversation_id, limit=50)
        except Exception:  # noqa: BLE001 - 会话存储不可用时不阻断重试
            return ""
        for row in reversed(rows):
            if row.sender_type != "agent":
                continue
            if exclude_turn_id and row.source_turn_id == exclude_turn_id:
                continue
            if str(row.content or "").strip():
                return str(row.content)
        return ""

    def build(
        self,
        group,
        turn: Any,
        exc: BaseException | None = None,
        *,
        kind: str = "retry",
        attempt: int | None = None,
    ) -> RetryContext:
        message_id, original_text = self._original_text(turn)
        error_text = ""
        if exc is not None:
            text = str(exc).strip()
            error_text = text.splitlines()[0][:300] if text else "未知错误"
        task = self.repo.tasks.get(group.task_id) if group.task_id else None
        revision = 0
        if task is not None:
            revision = int((task.progress or {}).get("revision", 0) or 0)
        limit = getattr(group, "retry_limit", None)
        limit = DEFAULT_BATON_RETRY_LIMIT if limit is None else max(0, int(limit or 0))
        return RetryContext(
            group_id=group.id,
            group_name=group.name,
            objective=group.objective or "",
            round_no=int(getattr(group, "round_no", 0) or 0),
            task_id=group.task_id,
            task_revision=revision,
            original_message_id=message_id,
            original_text=original_text,
            source_delivery_id=getattr(turn, "source_delivery_id", None),
            failed_turn_id=getattr(turn, "id", None),
            last_handoff=self._last_handoff(group.id, exclude_turn_id=getattr(turn, "id", None)),
            error_text=error_text,
            attempt=int(attempt if attempt is not None else (getattr(group, "retry_count", 0) or 0)),
            limit=limit,
            kind=kind,
        )


def baton_retry_decision(*, used: int, limit: int, cancelled: bool) -> str:
    """整棒重试的唯一决策（A07）。

    口径：首次失败后允许 ``limit`` 次重试，第 ``limit+1`` 次失败结束。
    用户取消不是失败，绝不重试。
    """
    if cancelled:
        return "stop:cancelled"
    if used >= max(0, int(limit)):
        return "stop:retry_exhausted"
    return "retry"


def tool_error_decision(*, streak: int) -> str:
    """工具错误重试与"正常工具循环"分开计数（A07）。"""
    if streak > TOOL_ERROR_STREAK_LIMIT:
        return "manual-review"
    return "retry"