"""PolicyDecisionEngine：统一审批与执行决策（H2）。

决策：allow / warn / review / approve / partial_approve / reject /
checkpoint_pause / deny。每条决策带：原因、Task、Agent、预算账户、
策略版本、决策时间、证据引用。

硬限制不可被模型或 Supervisor 绕过：任何会突破 hard_cap 的申请一律
deny / checkpoint_pause。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from agent_workbench.domain.entities import utc_now
from agent_workbench.utils.ids import new_id


@dataclass(slots=True)
class PolicyDecision:
    decision: str
    reason: str
    task_id: str
    agent_id: str | None
    account_id: str | None
    policy_version: int
    evidence_refs: list[str]
    decided_at: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "decision": self.decision,
            "reason": self.reason,
            "task_id": self.task_id,
            "agent_id": self.agent_id,
            "account_id": self.account_id,
            "policy_version": self.policy_version,
            "evidence_refs": list(self.evidence_refs),
            "decided_at": self.decided_at,
        }


class PolicyDecisionEngine:
    HARD_DIMENSIONS = {"tool_calls", "input_tokens", "output_tokens"}

    def __init__(self, policy_version: int = 1):
        self.policy_version = policy_version

    def decide(
        self,
        *,
        task_id: str,
        requested: dict[str, float],
        account: dict[str, Any] | None,
        evidence_refs: list[str] | None = None,
        agent_id: str | None = None,
    ) -> PolicyDecision:
        """审批预算扩展申请。硬上限内 → approve/partial_approve；越界 → deny。"""
        refs = list(evidence_refs or [])
        if not refs:
            return PolicyDecision(
                "deny", "预算申请必须附带证据引用", task_id, agent_id,
                account.get("id") if account else None,
                self.policy_version, refs, utc_now(),
            )
        if account is None:
            return PolicyDecision(
                "review", "账户不存在，先开立账户再审批", task_id, agent_id,
                None, self.policy_version, refs, utc_now(),
            )
        hard_cap = account.get("hard_cap") or {}
        consumed = account.get("consumed") or {}
        reserved = account.get("reserved") or {}
        for dim, amount in requested.items():
            cap = float(hard_cap.get(dim, 0))
            if cap <= 0:
                continue  # 该维无上限约束
            used = float(consumed.get(dim, 0)) + float(reserved.get(dim, 0))
            if used + float(amount) > cap:
                return PolicyDecision(
                    "deny", f"维度 {dim} 突破硬上限（{used}+{amount} > {cap}）",
                    task_id, agent_id, account.get("id"),
                    self.policy_version, refs, utc_now(),
                )
        return PolicyDecision(
            "approve", "申请在硬上限内且证据充分", task_id, agent_id,
            account.get("id"), self.policy_version, refs, utc_now(),
        )

    def decide_partial(
        self,
        *,
        task_id: str,
        requested: dict[str, float],
        account: dict[str, Any],
        evidence_refs: list[str],
        agent_id: str | None = None,
    ) -> PolicyDecision:
        """部分批准：按比例缩减到硬上限内（partial_approve）。"""
        hard_cap = account.get("hard_cap") or {}
        consumed = account.get("consumed") or {}
        reserved = account.get("reserved") or {}
        approved: dict[str, float] = {}
        for dim, amount in requested.items():
            cap = float(hard_cap.get(dim, 0))
            used = float(consumed.get(dim, 0)) + float(reserved.get(dim, 0))
            headroom = max(cap - used, 0.0)
            approved[dim] = min(float(amount), headroom)
        return PolicyDecision(
            "partial_approve", "按硬上限头寸部分批准", task_id, agent_id,
            account.get("id"), self.policy_version, list(evidence_refs), utc_now(),
        )
