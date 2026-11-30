"""记忆中心 M1 UI 测试：真实 AppService（tmp_path + AGENT_WORKBENCH_DATA_DIR）
+ 真实 Qt 控件；Mock 仅限对话框边界（本套件不弹模态框，直接走面板的服务调用方法）。
"""

from __future__ import annotations

import pathlib

import pytest
from PySide6.QtWidgets import QApplication

from agent_workbench.application.service import AppService
from agent_workbench.domain.entities import ModelConfig
from agent_workbench.ui.memory_center import MemoryCenterPage, MemorySettingsSection
from agent_workbench.utils.ids import new_id


def _api_model(service: AppService) -> ModelConfig:
    return service.save_model(
        ModelConfig("", "Test", "custom", "http://127.0.0.1:0/v1", "local"),
        api_key="local-test",
    )


def _seed_entry(service: AppService, space_id: str, title: str, content: str, *, contributed: str | None = None, kind: str = "note") -> dict:
    return service.repo.memory.entries.create({
        "id": new_id("ment"),
        "space_id": space_id,
        "kind": kind,
        "title": title,
        "content": content,
        "source": "user",
        "contributed_session_id": contributed,
        "content_hash": None,
        "lineage_id": None,
    })


def _list_texts(widget) -> list[str]:
    return [widget.item(i).text() for i in range(widget.count())]


@pytest.fixture
async def env(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("AGENT_WORKBENCH_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    QApplication.instance() or QApplication([])
    service = AppService.create()
    try:
        yield service
    finally:
        await service.shutdown()


async def _seed_demo(service: AppService) -> dict:
    model = _api_model(service)
    s1 = service.create_session(name="Alpha", model_config_id=model.id)
    s2 = service.create_session(name="Bravo", model_config_id=model.id)

    project = service.ensure_memory_space("project")
    p_entry = _seed_entry(service, project["id"], "项目条目", "项目共享内容", contributed=s1.id)

    s1_space = service.ensure_memory_space("session", owner_id=s1.id)
    s_entry = _seed_entry(service, s1_space["id"], "会话条目", "会话专属内容", contributed=s1.id)

    wg = service.ensure_memory_space("workgroup", owner_id="wg-demo")
    service.add_workgroup_member(wg["id"], s1.id)
    w_entry = _seed_entry(service, wg["id"], "工作组条目", "工作组共享内容", contributed=s1.id)
    service.grant_memory_access(s1.id, wg["id"], "read", "persistent")

    return {"s1": s1, "s2": s2, "project": project, "s1_space": s1_space, "wg": wg,
            "p_entry": p_entry, "s_entry": s_entry, "w_entry": w_entry}


# 1. 六区均可切换且有真实数据源 -------------------------------------------------
async def test_six_tabs_have_real_data(env: AppService):
    demo = await _seed_demo(env)
    page = MemoryCenterPage(env)
    assert page.tabs.count() == 6
    page.refresh()

    # 会话记忆
    page.tabs.setCurrentIndex(0)
    assert any("会话条目" in t for t in _list_texts(page.session_panel.entries))

    # 项目记忆
    page.tabs.setCurrentIndex(1)
    assert any("项目条目" in t for t in _list_texts(page.project_panel.entries))

    # 工作组记忆：条目 + 成员贡献
    page.tabs.setCurrentIndex(2)
    assert any("工作组条目" in t for t in _list_texts(page.workgroup_panel.entries))
    assert any("Alpha" in t for t in _list_texts(page.workgroup_panel.members))

    # 授权管理
    page.tabs.setCurrentIndex(4)
    page.grants_panel.refresh()
    assert any("read" in t for t in _list_texts(page.grants_panel.list))

    # 审计：先制造一次未授权访问
    await env.memory_context(session_id=demo["s2"].id)
    page.tabs.setCurrentIndex(5)
    page.audit_panel.refresh()
    logs = env.list_memory_access_log(session_id=demo["s2"].id)
    assert any(log["action"] == "denied" for log in logs)
    assert any("denied" in t for t in _list_texts(page.audit_panel.list))


# 2. 条目编辑保存后 DB 与列表一致 ---------------------------------------------
async def test_edit_entry_persists(env: AppService):
    demo = await _seed_demo(env)
    entry = demo["s_entry"]
    page = MemoryCenterPage(env)
    panel = page.session_panel
    page.refresh()

    await panel._upsert(
        demo["s1_space"]["id"], entry["id"],
        {"title": "新标题XYZ", "content": "新内容ABC", "kind": "note"},
        demo["s1"].id,
    )
    saved = env.repo.memory.entries.get(entry["id"])
    assert saved["title"] == "新标题XYZ"
    assert saved["content"] == "新内容ABC"

    panel._reload_entries()
    assert any("新标题XYZ" in t for t in _list_texts(panel.entries))


# 3. 软删除后从默认列表消失、归档区可见并可恢复 --------------------------------
async def test_soft_delete_then_archive_restore(env: AppService):
    demo = await _seed_demo(env)
    entry = demo["s_entry"]
    page = MemoryCenterPage(env)
    page.refresh()

    await page.session_panel._delete(entry["id"], hard=False)
    active = env.list_memory_entries(demo["s1_space"]["id"])
    assert all(e["id"] != entry["id"] for e in active)

    page.archive_panel.refresh()
    assert any("会话条目" in t for t in _list_texts(page.archive_panel.entries))

    await page.archive_panel._restore_async(entry["id"])
    active = env.list_memory_entries(demo["s1_space"]["id"])
    assert any(e["id"] == entry["id"] for e in active)


# 4. 新建限时授权后列表与 list_memory_grants 一致 ------------------------------
async def test_new_timed_grant_listed(env: AppService):
    demo = await _seed_demo(env)
    grant = env.grant_memory_access(
        demo["s1"].id, demo["project"]["id"], "read", "timed",
        ttl_seconds=3600, reason="测试限时",
    )
    page = MemoryCenterPage(env)
    page.grants_panel.refresh()

    grants = [g for g in env.list_memory_grants(session_id=demo["s1"].id) if g["id"] == grant["id"]]
    assert len(grants) == 1
    assert grants[0]["mode"] == "timed"
    assert grants[0]["expires_at"] is not None

    texts = _list_texts(page.grants_panel.list)
    assert any("read" in t and "timed" in t for t in texts)


# 5. 撤销后列表状态变更为已撤销 -------------------------------------------------
async def test_revoke_changes_status(env: AppService):
    demo = await _seed_demo(env)
    grant = env.grant_memory_access(demo["s1"].id, demo["project"]["id"], "write", "persistent")
    page = MemoryCenterPage(env)
    page.grants_panel.refresh()

    env.revoke_memory_access(grant_id=grant["id"])
    page.grants_panel.include_revoked.setChecked(True)
    page.grants_panel.refresh()

    revoked = [g for g in env.list_memory_grants(session_id=demo["s1"].id, include_revoked=True) if g["id"] == grant["id"]]
    assert revoked and revoked[0]["revoked_at"] is not None
    assert any("已撤销" in t or "revoked" in t for t in _list_texts(page.grants_panel.list))


# 6. 审计页能看到 denied 记录 --------------------------------------------------
async def test_audit_shows_denied(env: AppService):
    demo = await _seed_demo(env)
    await env.memory_context(session_id=demo["s2"].id)

    page = MemoryCenterPage(env)
    page.audit_panel.refresh()

    logs = env.list_memory_access_log(session_id=demo["s2"].id)
    denied = [log for log in logs if log["action"] == "denied"]
    assert denied, "未授权访问必须留下 denied 审计记录"
    assert any(denied[0]["reason"] and "denied" in t for t in _list_texts(page.audit_panel.list))


# 7. 搜索过滤命中 / 不命中 ------------------------------------------------------
async def test_search_filter_hit_and_miss(env: AppService):
    demo = await _seed_demo(env)
    _seed_entry(env, demo["project"]["id"], "蓝莓笔记", "蓝莓专属关键词qblue", contributed=demo["s1"].id)
    page = MemoryCenterPage(env)
    panel = page.project_panel
    page.refresh()

    panel.search.setText("蓝莓专属关键词qblue")
    panel._reload_entries()
    assert any("蓝莓笔记" in t for t in _list_texts(panel.entries))

    panel.search.setText("不存在的关键词qvz")
    panel._reload_entries()
    assert not any("蓝莓笔记" in t for t in _list_texts(panel.entries))

    # kind 筛选：把类型切到 fact，note 条目不应出现
    panel.search.setText("")
    panel.kind_filter.setCurrentIndex(panel.kind_filter.findData("fact"))
    panel._reload_entries()
    assert not any("项目条目" in t for t in _list_texts(panel.entries))


# 8. 设置页自动记录开关落库 -----------------------------------------------------
async def test_settings_auto_record_persists(env: AppService):
    section = MemorySettingsSection(env)
    assert env.memory_settings().get("auto_record", True) is True

    section.auto_record.switch.setChecked(False)
    assert env.memory_settings()["auto_record"] is False

    section.auto_record.setChecked(True)
    assert env.memory_settings()["auto_record"] is True


# 9. 云端 / 混合存储控件禁用且带「未实现」标注 -----------------------------------
async def test_cloud_hybrid_storage_disabled(env: AppService):
    section = MemorySettingsSection(env)
    assert section.storage_local.isEnabled()
    assert not section.storage_cloud.isEnabled()
    assert not section.storage_hybrid.isEnabled()
    assert "未实现" in section.storage_cloud.text() or "not implemented" in section.storage_cloud.text().lower()
    assert "未实现" in section.storage_hybrid.text() or "not implemented" in section.storage_hybrid.text().lower()
