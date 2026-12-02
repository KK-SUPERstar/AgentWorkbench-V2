"""ProgressEvaluator：证据化进展评估（H1.2）。

证据来源（DB 聚合 + 调用方提供的 git 证据）：
- 工具调用数量与成功率（tool_calls 表）
- 工作区版本变化（调用方传入 workspace_version_before/after）
- 测试结果（工具结果含测试失败模式）
评估状态：advancing / stalled / blocked / regressing / unknown。
文件修改数与工具调用次数不直接等同于有效进展。
"""
from __future__ import annotations

from typing import Any

from agent_workbench.storage.repositories import Repository

_TEST_FAIL_MARKERS = ("测试失败", "tests failed", "test failure", "FAILED TEST")
_TEST_PASS_MARKERS = ("全部通过", "all passed", "tests passed", "passed")


class ProgressEvaluator:
    def __init__(self, repo: Repository):
        self.repo = repo

    def assess(
        self,
        task_id: str,
        *,
        workspace_before: str | None = None,
        workspace_after: str | None = None,
        evidence: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        rows = self.repo.tool_calls.list_by_task(task_id, limit=200)
        total = len(rows)
        success = sum(1 for r in rows if str(r.status) == "success")
        failures = sum(
            1 for r in rows
            if any(m in str(r.result_text or "") for m in _TEST_FAIL_MARKERS)
        )
        passes = sum(
            1 for r in rows
            if any(m in str(r.result_text or "") for m in _TEST_PASS_MARKERS)
        )

        git_changed = bool(
            (workspace_before and workspace_after and workspace_before != workspace_after)
            or (evidence or {}).get("git_changed")
        )
        status, reason = _decide(
            total=total, success=success, failures=failures, passes=passes,
            git_changed=git_changed,
        )
        return {
            "task_id": task_id,
            "status": status,
            "reason": reason,
            "evidence": {
                "tool_calls": total,
                "tool_success": success,
                "test_failures": failures,
                "test_passes": passes,
                "workspace_changed": git_changed,
            },
        }


def _decide(*, total: int, success: int, failures: int, passes: int, git_changed: bool) -> tuple[str, str]:
    if git_changed:
        return "advancing", "工作区版本发生变化"
    if total == 0:
        return "unknown", "尚无工具执行证据"
    if failures > passes and failures >= 2:
        return "regressing", f"测试失败 {failures} 次高于通过 {passes} 次，疑似回归"
    if (success / total) >= 0.5:
        return "advancing", f"工具成功率 {success}/{total}"
    if success == 0:
        return "blocked", "全部工具调用失败"
    return "stalled", f"工具调用 {total} 次但无工作区变化"
