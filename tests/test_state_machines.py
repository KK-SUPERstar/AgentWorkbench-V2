from __future__ import annotations

import pytest

from agent_workbench.domain.state_machines import (
    ENTITIES,
    TRANSITIONS,
    check_transition,
    warn_transition,
)


def test_entities_cover_the_four_states_plus_delivery():
    assert ENTITIES == {"session", "turn", "task", "delivery", "collaboration"}


@pytest.mark.parametrize(
    "entity,before,after",
    [
        ("session", "idle", "running"),
        ("session", "running", "tool"),
        ("session", "paused", "running"),
        ("turn", "queued", "running"),
        ("turn", "running", "completed"),
        ("turn", "running", "interrupted"),
        ("turn", "interrupted", "cancelled"),
        ("task", "draft", "running"),
        ("task", "running", "paused"),
        ("task", "paused", "running"),
        ("delivery", "queued", "claimed"),
        ("delivery", "claimed", "running"),
        ("delivery", "running", "uncertain"),
        ("collaboration", "running", "paused"),
        ("collaboration", "paused", "ended"),
    ],
)
def test_legal_transitions(entity: str, before: str, after: str):
    assert check_transition(entity, before, after) is None


@pytest.mark.parametrize(
    "entity,before,after",
    [
        ("turn", "completed", "running"),
        ("turn", "cancelled", "completed"),
        ("delivery", "completed", "running"),
        ("collaboration", "ended", "running"),
        ("session", "unknown_state", "idle"),
    ],
)
def test_illegal_transitions_are_reported_not_raised(entity: str, before: str, after: str):
    message = check_transition(entity, before, after)
    assert message and "非法" in message or "未知" in message


def test_creation_and_idempotent_rewrites_are_legal():
    assert check_transition("turn", None, "queued") is None
    assert check_transition("session", "running", "running") is None


def test_unknown_entity_is_reported():
    assert "未登记" in (check_transition("workflow", "a", "b") or "")


def test_warn_transition_never_raises_and_can_swallow_logger_errors():
    collected: list[str] = []
    text = warn_transition(
        "turn", "completed", "running", logger=collected.append, context="unit-test"
    )
    assert text and "unit-test" in text
    assert collected and "非法迁移" in collected[0]

    def boom(_: str) -> None:
        raise RuntimeError("logger down")

    # 告警器自身故障不得影响调用方
    assert warn_transition("turn", "completed", "running", logger=boom)


def test_warn_transition_silent_on_legal_move():
    assert warn_transition("turn", "running", "completed", logger=lambda _: 1 / 0) is None


def test_transition_table_shapes_are_normalised():
    for entity, table in TRANSITIONS.items():
        assert table, f"{entity} 迁移表不能为空"
        for before, targets in table.items():
            assert isinstance(before, str)
            assert isinstance(targets, frozenset), f"{entity}.{before} 必须是 frozenset"
