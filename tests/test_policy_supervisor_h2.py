"""H2：PolicyDecisionEngine 审批 + SupervisorIntegration 预算申请。

- 决策带原因/Task/Agent/账户/策略版本/证据。
- 硬上限不可绕：越界申请一律 deny。
- Supervisor 只申请不批；不可用 → 不默认批准（抛错）。
- Supervisor 自身成本计入监督账本。
"""
from __future__ import annotations

import pytest

from agent_workbench.runtime.budget_accounts import BudgetManager
from agent_workbench.runtime.policy_engine import PolicyDecisionEngine
from agent_workbench.runtime.progress import ProgressEvaluator
from agent_workbench.runtime.supervisor_integration import SupervisorIntegration, SupervisorUnavailableError
from agent_workbench.security.credentials import CredentialStore
from agent_workbench.storage.database import Database
from agent_workbench.storage.migrations import apply_migrations
from agent_workbench.storage.repositories import Repository


@pytest.fixture()
def repo(tmp_path):
    db = Database(tmp_path / "t.db")
    apply_migrations(db)
    return Repository(db)


def _bm(repo):
    return BudgetManager(repo)


def test_policy_approves_within_hard_cap(repo):
    engine = PolicyDecisionEngine()
    bm = _bm(repo)
    bm.ensure_account("task_p", {"tool_calls": 100})
    d = engine.decide(
        task_id="task_p", requested={"tool_calls": 50},
        account=bm.get_account("task_p"), evidence_refs=["tool_calls:41"],
    )
    assert d.decision == "approve"
    assert d.reason and d.task_id == "task_p" and d.policy_version == 1


def test_policy_denies_over_hard_cap(repo):
    engine = PolicyDecisionEngine()
    bm = _bm(repo)
    bm.ensure_account("task_p", {"tool_calls": 60})
    bm.reserve("task_p", "tool_calls", 20)  # 已用 20，剩 40
    d = engine.decide(
        task_id="task_p", requested={"tool_calls": 50},
        account=bm.get_account("task_p"), evidence_refs=["tool_calls:41"],
    )
    assert d.decision == "deny", "突破硬上限必须拒绝（不可被绕过）"
    assert "硬上限" in d.reason


def test_policy_denies_without_evidence(repo):
    engine = PolicyDecisionEngine()
    bm = _bm(repo)
    bm.ensure_account("task_p", {"tool_calls": 100})
    d = engine.decide(task_id="task_p", requested={"tool_calls": 10}, account=bm.get_account("task_p"))
    assert d.decision == "deny", "无证据引用必须拒绝"


def test_policy_partial_approve_caps_at_headroom(repo):
    engine = PolicyDecisionEngine()
    bm = _bm(repo)
    bm.ensure_account("task_p", {"tool_calls": 100})
    bm.reserve("task_p", "tool_calls", 80)
    d = engine.decide_partial(
        task_id="task_p", requested={"tool_calls": 50},
        account=bm.get_account("task_p"), evidence_refs=["tool_calls:41"],
    )
    assert d.decision == "partial_approve"
    assert d.to_dict()["reason"]


def _supervisor(repo, assessor=None):
    return SupervisorIntegration(
        repo, _bm(repo), ProgressEvaluator(repo), PolicyDecisionEngine(), assessor=assessor,
    )


def test_supervisor_offline_never_default_approves(repo):
    sv = _supervisor(repo, assessor=None)
    bm = _bm(repo)
    bm.ensure_account("task_s", {"tool_calls": 10})
    with pytest.raises(SupervisorUnavailableError):
        sv.assess("task_s")
    # 不可用时不得留下任何扩容痕迹。
    assert bm.snapshot("task_s")["dimensions"]["tool_calls"]["hard_cap"] == 10


def test_supervisor_request_carries_evidence_and_decision(repo):
    from agent_workbench.domain.entities import ModelConfig, Session, Turn

    def assessor(task_id, progress):
        return "继续修复测试失败"

    sv = _supervisor(repo, assessor=assessor)
    bm = _bm(repo)
    bm.ensure_account("task_s", {"tool_calls": 100})
    repo.models.create(ModelConfig(
        id="m", display_name="m", provider="openai",
        base_url="http://127.0.0.1:1/v1", model_id="local",
    ))
    repo.sessions.create(Session(
        id="s", name="n", model_config_id="m", workspace_path=None,
        system_prompt="", permissions={}, model_snapshot={},
    ))
    repo.turns.create(turn_id="t", session_id="s", trigger="user", task_id="task_s")
    repo.tool_calls.start(
        tool_call_id="tc1", session_id="s", turn_id="t", call_id="c1",
        tool_name="run_command", args={}, task_id="task_s",
    )
    repo.tool_calls.finish(
        session_id="s", call_id="c1", status="error", result_text="boom",
    )
    result = sv.request_budget("task_s", {"tool_calls": 20})
    assert result["decision"]["decision"] in ("approve", "partial_approve")
    assert any("tool_calls:" in r for r in result["decision"]["evidence_refs"])
    # Supervisor 自身成本计入账本（监督预留 +1）。
    assert bm.snapshot("task_s")["dimensions"]["tool_calls"]["reserved"] >= 1
