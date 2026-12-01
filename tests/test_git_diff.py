from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys

import pytest


def _git() -> str:
    found = shutil.which("git")
    if found:
        return found
    for candidate in (r"C:\Program Files\Git\cmd\git.exe", "/usr/bin/git"):
        if os.path.exists(candidate):
            return candidate
    pytest.skip("git not available")


def _run(repo, *args):
    git = _git()
    env = dict(os.environ)
    env["PATH"] = os.path.dirname(git) + os.pathsep + env.get("PATH", "")
    completed = subprocess.run(
        [git, *args], cwd=repo, capture_output=True, text=True, env=env, timeout=30,
    )
    assert completed.returncode == 0, completed.stderr
    return completed.stdout


def _repo(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _run(repo, "init", "-q")
    (repo / "a.txt").write_text("one\n", encoding="utf-8")
    (repo / "b.txt").write_text("b\n", encoding="utf-8")
    _run(repo, "add", ".")
    _run(repo, "-c", "user.email=t@example.com", "-c", "user.name=t", "commit", "-qm", "init")
    return repo


def _call_git_diff(repo, monkeypatch, **tool_args):
    from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart
    from pydantic_ai.models.function import AgentInfo, FunctionModel
    from pydantic_ai.usage import UsageLimits

    import agent_workbench.runtime.agent_builder as builder
    from agent_workbench.domain.entities import ModelConfig, Session
    from agent_workbench.tools.context import SessionDeps

    git = _git()
    monkeypatch.setenv("PATH", os.path.dirname(git) + os.pathsep + os.environ.get("PATH", ""))
    rounds = {"n": 0}

    def model_fn(messages, info: AgentInfo):
        rounds["n"] += 1
        if rounds["n"] == 1:
            return ModelResponse(parts=[ToolCallPart("git_diff", tool_args, tool_call_id="d1")])
        return ModelResponse(parts=[TextPart("done")])

    monkeypatch.setattr(builder, "build_model", lambda *a, **k: FunctionModel(model_fn))
    session = Session(
        id="s1", name="t", model_config_id="m", model_snapshot={},
        workspace_path=str(repo), permissions={"read": True},
    )
    model_config = ModelConfig(
        id="m", display_name="t", provider="openai", base_url="", model_id="x", context_limit=8000,
    )
    deps = SessionDeps(
        session_id="s1", session_name="t", workspace_root=repo,
        permissions={"read": True}, attachments_dir=repo,
    )
    agent = builder.build_agent(session, model_config, "k", deps)
    result = asyncio.run(agent.run("diff", deps=deps, usage_limits=UsageLimits(request_limit=4)))
    payloads = [
        part for message in result.all_messages() for part in message.parts
        if type(part).__name__ == "ToolReturnPart"
    ]
    assert payloads, "git_diff was not executed"
    return json.loads(payloads[0].content)


@pytest.mark.skipif(sys.platform != "win32", reason="WindowsWorkspace capability is Windows-only")
def test_git_diff_reports_working_tree_change(tmp_path, monkeypatch):
    repo = _repo(tmp_path)
    (repo / "a.txt").write_text("one\ntwo\n", encoding="utf-8")

    payload = _call_git_diff(repo, monkeypatch)
    assert payload["status"] == "success" and payload["exit_code"] == 0
    assert payload["empty"] is False
    assert "+two" in payload["diff"]
    assert payload["attachment_path"]


@pytest.mark.skipif(sys.platform != "win32", reason="WindowsWorkspace capability is Windows-only")
def test_git_diff_path_filter_and_stat(tmp_path, monkeypatch):
    repo = _repo(tmp_path)
    (repo / "a.txt").write_text("one\ntwo\n", encoding="utf-8")
    (repo / "b.txt").write_text("b2\n", encoding="utf-8")

    filtered = _call_git_diff(repo, monkeypatch, path="b.txt")
    assert "b.txt" in filtered["diff"] and "a.txt" not in filtered["diff"]

    stat = _call_git_diff(repo, monkeypatch, stat_only=True)
    assert "a.txt" in stat["diff"] and "@@" not in stat["diff"]


@pytest.mark.skipif(sys.platform != "win32", reason="WindowsWorkspace capability is Windows-only")
def test_git_diff_rejects_option_shaped_and_escaping_paths(tmp_path, monkeypatch):
    repo = _repo(tmp_path)

    bad_ref = _call_git_diff(repo, monkeypatch, ref="--output=evil")
    assert bad_ref["status"] == "error"
    assert "ref 不合法" in bad_ref["error"]

    escape = _call_git_diff(repo, monkeypatch, path="../../etc/passwd")
    assert escape["status"] == "denied"


@pytest.mark.skipif(sys.platform != "win32", reason="WindowsWorkspace capability is Windows-only")
def test_git_diff_clean_tree_is_empty(tmp_path, monkeypatch):
    repo = _repo(tmp_path)
    payload = _call_git_diff(repo, monkeypatch)
    assert payload["status"] == "success"
    assert payload["empty"] is True and payload["diff"] == ""
    assert payload["attachment_path"] is None
