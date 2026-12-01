"""GET /sessions/{id}/metrics：真实运行指标装配（轮次/步数/Token/缓存）。

不可用字段（tok/s、上下文占用率）必须返回 null，UI 显示 —。
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from agent_workbench.api.routers.sessions import session_metrics
from agent_workbench.domain.entities import ModelConfig, Session
from agent_workbench.storage.database import Database
from agent_workbench.storage.migrations import apply_migrations
from agent_workbench.storage.repositories import Repository
from agent_workbench.runtime.budget import UsageAggregationService


def _repo(tmp_path) -> Repository:
    db = Database(tmp_path / "metrics.db")
    apply_migrations(db)
    return Repository(db)


def _service_with_session(repo: Repository, session_id: str = "s1"):
    model = repo.models.create(ModelConfig(
        id="m1", display_name="T", provider="openai",
        base_url="https://x/v1", model_id="test-model",
    ))
    repo.sessions.create(Session(
        id=session_id, name="S", model_config_id=model.id, model_snapshot=model.snapshot(),
    ))
    return SimpleNamespace(get_session=lambda sid: repo.sessions.get(sid), repo=repo)


@pytest.mark.asyncio
async def test_metrics_assembles_real_counts_and_nulls_unavailable(tmp_path):
    repo = _repo(tmp_path)
    service = _service_with_session(repo)
    # 两个 completed 轮次，各带 usage（模型请求 + 工具调用）
    repo.turns.create(turn_id="t1", session_id="s1", trigger="user")
    repo.turns.finish("t1", "completed", usage={
        "requests": 2, "tool_calls": 1, "input_tokens": 100,
        "output_tokens": 50, "cache_read_tokens": 900,
        "cache_write_tokens": 100,
    })
    repo.turns.create(turn_id="t2", session_id="s1", trigger="delivery")
    repo.turns.finish("t2", "completed", usage={
        "requests": 1, "tool_calls": 3, "input_tokens": 30,
        "output_tokens": 20, "cache_read_tokens": 100,
        "cache_write_tokens": 0,
    })
    # usage_summary 走真实聚合器（provider/model 明细行）
    UsageAggregationService(repo).record_usage(
        scope_kind="session", scope_id="s1", session_id="s1",
        provider="openai", model="test-model",
        usage={"input_tokens": 130, "output_tokens": 70,
               "cache_read_tokens": 1000, "cache_write_tokens": 100,
               "requests": 3, "cost": None},
    )

    result = await session_metrics("s1", service=service)

    assert result["session_id"] == "s1"
    assert result["turn_count"] == 2
    assert result["step_count"] == 2 + 1 + 1 + 3  # requests + tool_calls
    usage = result["usage"]
    assert usage["input_tokens"] == 130
    assert usage["output_tokens"] == 70
    # 缓存命中率可计算：1000 / (1000 + 100)
    assert usage["cache_read_tokens"] == 1000
    assert usage["cache_write_tokens"] == 100
    # 不可用字段必须 null（UI 显示 —，禁止伪造）
    assert result["tok_per_second"] is None
    assert result["context_usage"] is None


@pytest.mark.asyncio
async def test_metrics_session_not_found(tmp_path):
    repo = _repo(tmp_path)
    service = _service_with_session(repo)
    with pytest.raises(KeyError):
        await session_metrics("missing", service=service)
