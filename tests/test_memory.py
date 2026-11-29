from __future__ import annotations

import pytest

from agent_workbench.runtime.memory import MemoryService


@pytest.mark.asyncio
async def test_project_and_task_memory_context(tmp_path):
    memory = MemoryService(tmp_path / "memory.db", project_id="demo")
    project = await memory.write(memory.project_scope, "项目约定：所有模块使用 Python 3.12。")
    assert project.scope == "project-demo"
    assert (await memory.read(memory.project_scope)).content.startswith("项目约定")

    await memory.append_task_handoff(
        "task1", turn_id="turn1", session_id="s1", output="库存模块已完成 schema 设计。",
    )
    await memory.append_task_handoff(
        "task1", turn_id="turn2", session_id="s2", output="审查发现需要补充索引。",
    )
    context = await memory.context(session_id="s2", task_id="task1")
    assert "Python 3.12" in context
    assert "schema 设计" in context
    assert "补充索引" in context

    records = await memory.list_records()
    assert {r.scope for r in records} == {"project-demo", "task-task1"}
    assert await memory.delete(memory.project_scope) is True
    assert await memory.read(memory.project_scope) is None
