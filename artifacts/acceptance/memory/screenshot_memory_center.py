"""记忆中心 M1 截图脚本：真实 AppService + 真实 Qt 控件。

在临时数据目录下构造空间 / 条目 / 授权 / 审计记录，再实例化真实
``MemoryCenterPage`` 与 ``MemorySettingsSection`` 逐区截图。不接上游模型，
不使用 Mock 数据。

输出：
- screenshots/01-session.png … 06-audit.png（深色主题）
- screenshots/07-settings-memory.png（浅色主题）
- screenshot-log.txt（原始运行日志）

运行：
    .venv/Scripts/python.exe artifacts/acceptance/memory/screenshot_memory_center.py
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import traceback
from pathlib import Path

from PySide6.QtWidgets import QApplication, QLabel, QMessageBox, QVBoxLayout, QWidget

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "screenshots"
LOG = ROOT / "screenshot-log.txt"

LOG_LINES: list[str] = []


def log(message: str) -> None:
    print(message)
    LOG_LINES.append(message)


def _grab(widget: QWidget, name: str) -> None:
    widget.show()
    QApplication.processEvents()
    widget.repaint()
    QApplication.processEvents()
    pix = widget.grab()
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / name
    pix.save(str(path))
    log(f"saved {path}")


async def _seed(service) -> dict:
    from agent_workbench.domain.entities import ModelConfig

    model = service.save_model(
        ModelConfig("", "Shot model", "openai", "", "local"), api_key="local-test",
    )
    alpha = service.create_session(name="Alpha 会话", model_config_id=model.id)
    beta = service.create_session(name="Beta 会话", model_config_id=model.id)
    gamma = service.create_session(name="Gamma 会话", model_config_id=model.id)

    project = service.ensure_memory_space("project")
    service.grant_memory_access(alpha.id, project["id"], "write", "persistent")
    await service.upsert_memory_entry(
        project["id"], "项目：发布流程", "1. 评审草稿\n2. 冻结设计值\n3. 真实验收",
        kind="note", source="user", contributed_session_id=alpha.id,
        actor_session_id=alpha.id,
    )
    await service.upsert_memory_entry(
        project["id"], "项目：技术基线", "Python 3.12 · PySide6 6.12 · aiosqlite",
        kind="fact", source="user", contributed_session_id=alpha.id,
        actor_session_id=alpha.id,
    )

    alpha_space = service.ensure_memory_space("session", owner_id=alpha.id)
    await service.upsert_memory_entry(
        alpha_space["id"], "会话：用户偏好", "偏好步骤化、可执行的答复；讨厌空泛套话。",
        kind="preference", source="user", contributed_session_id=alpha.id,
        actor_session_id=alpha.id,
    )

    wg = service.ensure_memory_space("workgroup", owner_id="wg-design", name="设计工作组")
    service.add_workgroup_member(wg["id"], alpha.id)
    service.add_workgroup_member(wg["id"], gamma.id)
    service.grant_memory_access(alpha.id, wg["id"], "write", "persistent")
    service.grant_memory_access(gamma.id, wg["id"], "read", "timed", ttl_seconds=7200)
    await service.upsert_memory_entry(
        wg["id"], "工作组：协作约定", "评审前自检边界；禁止 Mock 充当验收。",
        kind="note", source="user", contributed_session_id=alpha.id,
        actor_session_id=alpha.id,
    )

    # 归档示例：旧版项目空间，条目先软删再归档空间，供归档区截图展示。
    legacy = service.ensure_memory_space("project", owner_id="legacy-demo", name="旧版方案归档")
    service.grant_memory_access(alpha.id, legacy["id"], "write", "persistent")
    legacy_entry = await service.upsert_memory_entry(
        legacy["id"], "归档条目：旧版方案", "该方案已被新项目取代，保留在归档区供回溯。",
        kind="note", source="user", contributed_session_id=alpha.id,
        actor_session_id=alpha.id,
    )

    # Beta 持有一条限时项目读授权；其自身空间无授权访问 → 产生 denied 审计。
    service.grant_memory_access(beta.id, project["id"], "read", "timed", ttl_seconds=3600)
    await service.memory_context(session_id=beta.id)
    await service.memory_context(session_id=gamma.id)

    return {"alpha": alpha, "beta": beta, "gamma": gamma, "project": project,
            "alpha_space": alpha_space, "wg": wg, "legacy": legacy,
            "legacy_entry": legacy_entry}


async def _capture() -> None:
    from agent_workbench.application.service import AppService
    from agent_workbench.ui.design import ThemeManager
    from agent_workbench.ui.memory_center import MemoryCenterPage, MemorySettingsSection

    tmp = tempfile.mkdtemp(prefix="awb-memory-shot-")
    os.environ["AGENT_WORKBENCH_DATA_DIR"] = tmp
    os.environ["NO_PROXY"] = "127.0.0.1"
    log(f"data dir: {tmp}")

    service = AppService.create()
    try:
        demo = await _seed(service)
        ThemeManager.instance().set_mode("dark")

        page = MemoryCenterPage(service)
        page.resize(1320, 820)
        page.show()
        QApplication.processEvents()

        tab_files = [
            (0, "01-session.png", "会话记忆"),
            (1, "02-project.png", "项目记忆"),
            (2, "03-workgroup.png", "工作组记忆"),
        ]
        for index, fname, label in tab_files:
            page.tabs.setCurrentIndex(index)
            page.refresh()
            QApplication.processEvents()
            log(f"[{label}] 已加载")
            _grab(page, fname)

        # 归档：软删示例条目、归档示例空间，并另软删一条会话条目。
        await service.delete_memory_entry(demo["legacy_entry"]["id"], hard=False)
        service.archive_memory_space(demo["legacy"]["id"])
        entries = service.list_memory_entries(demo["alpha_space"]["id"])
        if entries:
            await service.delete_memory_entry(entries[0]["id"], hard=False)
        page.tabs.setCurrentIndex(3)
        page.archive_panel.refresh()
        QApplication.processEvents()
        _grab(page, "04-archive.png")

        # 04b：永久删除的二次确认框。
        confirm = QMessageBox(page)
        confirm.setIcon(QMessageBox.Icon.Warning)
        confirm.setWindowTitle("永久删除")
        confirm.setText("永久删除后不可恢复。确认继续？")
        confirm.setInformativeText("再次确认：该条目将从数据库中永久删除。")
        confirm.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel)
        confirm.button(QMessageBox.StandardButton.Yes).setText("永久删除")
        confirm.button(QMessageBox.StandardButton.Cancel).setText("取消")
        _grab(confirm, "04b-archive-confirm.png")
        confirm.close()

        page.tabs.setCurrentIndex(4)
        page.grants_panel.refresh()
        QApplication.processEvents()
        grants = service.list_memory_grants(include_revoked=True)
        log(f"[授权管理] 授权 {len(grants)} 条")
        _grab(page, "05-grants.png")

        page.tabs.setCurrentIndex(5)
        page.audit_panel.refresh()
        QApplication.processEvents()
        logs = service.list_memory_access_log(limit=200)
        log(f"[访问审计] 记录 {len(logs)} 条")
        _grab(page, "06-audit.png")
        page.close()

        # 07：浅色主题下的设置页「记忆与权限」分区。
        ThemeManager.instance().set_mode("light")
        container = QWidget()
        container.setObjectName("AppRoot")
        container.resize(760, 620)
        layout = QVBoxLayout(container)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(10)
        heading = QLabel("设置 · 记忆与权限")
        heading.setStyleSheet("font-size:18px;font-weight:700;")
        layout.addWidget(heading)
        section = MemorySettingsSection(service, container)
        layout.addWidget(section)
        _grab(container, "07-settings-memory.png")
        container.close()
    finally:
        await service.shutdown()


def main() -> int:
    app = QApplication.instance() or QApplication([])
    OUT.mkdir(parents=True, exist_ok=True)
    try:
        asyncio.run(_capture())
    except Exception:  # noqa: BLE001
        log(traceback.format_exc())
        raise
    finally:
        LOG.write_text("\n".join(LOG_LINES), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
