"""记忆 M2 交互截图脚本：真实 AppService + 真实 Qt 控件。

在临时数据目录下构造会话 / 空间 / 条目 / 授权，实例化真实 ``MainWindowV2``、
``Composer`` 记忆芯片与 ``InheritDialog`` 逐场景截图。不接上游模型，不使用
Mock 数据；对话框边界仅用于非模态展示。

输出（``artifacts/acceptance/memory/screenshots/``）：
- 08-composer-memory-unauthorized.png  未授权态芯片 + 面板（深色）
- 09-composer-memory-authorized.png  已授权态（含有效期，浅色）
- 10-delete-session-choice.png        删除会话三选一对话框
- 11-inherit-preview.png              继承 / 合并预显影响
- 12-workgroup-memory-entry.png       拓扑详情页记忆入口

日志：``screenshot-log-m2.txt``

运行：
    .venv/Scripts/python.exe artifacts/acceptance/memory/screenshot_memory_interactions.py
"""

from __future__ import annotations

import asyncio
import os
import tempfile
import traceback
from pathlib import Path

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QApplication, QMessageBox, QWidget

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "screenshots"
LOG = ROOT / "screenshot-log-m2.txt"

LOG_LINES: list[str] = []


def log(message: str) -> None:
    print(message)
    LOG_LINES.append(message)


def _pick_session(window, sid: str) -> None:
    for i in range(window.session_list.count()):
        item = window.session_list.item(i)
        session = item.data(Qt.ItemDataRole.UserRole)
        if session and session.id == sid:
            window.session_list.setCurrentItem(item)
            return


def _grab_with_menu(window, composer, menu, name: str) -> None:
    """Composite the transient memory menu onto the window pixmap so the
    chip and its panel are both visible in one screenshot."""
    QApplication.processEvents()
    menu.adjustSize()
    base = window.grab()
    menu_pix = menu.grab()
    # Pop above the chip: the composer is anchored to the window bottom.
    origin = composer.memory_btn.mapTo(
        window, QPoint(0, -menu.size().height() - 6)
    )
    painter = QPainter(base)
    painter.drawPixmap(origin, menu_pix)
    painter.end()
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / name
    base.save(str(path))
    log(f"saved {path}")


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
        ModelConfig("", "M2 Shot model", "openai", "", "local"), api_key="local-test",
    )
    alpha = service.create_session(name="Alpha 会话", model_config_id=model.id)
    bravo = service.create_session(name="Bravo 会话", model_config_id=model.id)

    project = service.ensure_memory_space("project")
    service.grant_memory_access(alpha.id, project["id"], "write", "persistent")
    await service.upsert_memory_entry(
        project["id"], "项目：已有条目", "与项目已有条目相同",
        kind="note", source="user", contributed_session_id=alpha.id,
        actor_session_id=alpha.id,
    )
    await service.upsert_memory_entry(
        project["id"], "项目：发布流程", "1. 评审草稿  2. 冻结设计值  3. 真实验收",
        kind="note", source="user", contributed_session_id=alpha.id,
        actor_session_id=alpha.id,
    )

    alpha_space = service.ensure_memory_space("session", owner_id=alpha.id)
    await service.upsert_memory_entry(
        alpha_space["id"], "会话：偏好 A", "只读清单 A",
        kind="preference", source="user", contributed_session_id=alpha.id,
        actor_session_id=alpha.id,
    )
    await service.upsert_memory_entry(
        alpha_space["id"], "会话：偏好 B", "只读清单 B",
        kind="preference", source="user", contributed_session_id=alpha.id,
        actor_session_id=alpha.id,
    )
    await service.upsert_memory_entry(
        alpha_space["id"], "会话：重复条目", "与项目已有条目相同",
        kind="note", source="user", contributed_session_id=alpha.id,
        actor_session_id=alpha.id,
    )

    wg = service.ensure_memory_space("workgroup", owner_id="wg-design-m2", name="设计工作组")
    service.add_workgroup_member(wg["id"], alpha.id)
    service.grant_memory_access(alpha.id, wg["id"], "write", "persistent")
    await service.upsert_memory_entry(
        wg["id"], "工作组：协作约定", "评审前自检边界；禁止 Mock 充当验收。",
        kind="note", source="user", contributed_session_id=alpha.id,
        actor_session_id=alpha.id,
    )

    # Alpha 另持有限时项目读授权 → 已授权；Bravo 无任何读授权 → 未授权。
    service.grant_memory_access(alpha.id, project["id"], "read", "timed", ttl_seconds=3600)

    return {"alpha": alpha, "bravo": bravo, "project": project,
            "alpha_space": alpha_space, "wg": wg}


async def _capture() -> None:
    from agent_workbench.application.service import AppService
    from agent_workbench.ui.bridge import UiBridge
    from agent_workbench.ui.design import ThemeManager
    from agent_workbench.ui.main_window_v2 import MainWindowV2
    from agent_workbench.ui.memory_center import InheritDialog

    tmp = tempfile.mkdtemp(prefix="awb-m2-shot-")
    os.environ["AGENT_WORKBENCH_DATA_DIR"] = tmp
    os.environ["NO_PROXY"] = "127.0.0.1"
    log(f"data dir: {tmp}")

    service = AppService.create()
    try:
        demo = await _seed(service)
        alpha, bravo = demo["alpha"], demo["bravo"]

        # ---- 08 深色：未授权态芯片 + 面板 ---------------------------------
        ThemeManager.instance().set_mode("dark")
        window = MainWindowV2(service, UiBridge(service.event_bus))
        window.resize(1180, 740)
        window.show()
        QApplication.processEvents()

        _pick_session(window, bravo.id)
        QApplication.processEvents()
        composer = window.workbench.composer
        log(f"[08] bravo authorized={composer.memory_context()['authorized']} "
            f"entries={composer.memory_context()['entry_count']}")
        menu = composer.rebuild_memory_menu()
        menu.show()
        QApplication.processEvents()
        _grab_with_menu(window, composer, menu, "08-composer-memory-unauthorized.png")
        menu.close()

        # ---- 09 浅色：已授权态（限时有效期） ------------------------------
        window.close()
        ThemeManager.instance().set_mode("light")
        window = MainWindowV2(service, UiBridge(service.event_bus))
        window.resize(1180, 740)
        window.show()
        QApplication.processEvents()

        _pick_session(window, alpha.id)
        QApplication.processEvents()
        composer = window.workbench.composer
        ctx = composer.memory_context()
        log(f"[09] alpha authorized={ctx['authorized']} entries={ctx['entry_count']} "
            f"status={composer.memory_status_text()}")
        menu = composer.rebuild_memory_menu()
        menu.show()
        QApplication.processEvents()
        _grab_with_menu(window, composer, menu, "09-composer-memory-authorized.png")
        menu.close()

        # ---- 10 删除会话三选一对话框 --------------------------------------
        box = QMessageBox(window)
        box.setWindowTitle("删除会话")
        box.setText(f"确认删除「{alpha.name}」及其聊天记录？")
        box.setInformativeText(
            "当前轮次将停止，排队消息及关联投递将清除。双人协作将结束。请选择"
            "会话专属记忆的处理方式；项目 / 工作组共享记忆、外部平台历史及"
            "登录账号始终保留。"
        )
        keep = box.addButton(
            "删除并保留记忆", QMessageBox.ButtonRole.AcceptRole,
        )
        box.addButton(
            "只删除本会话专属记忆", QMessageBox.ButtonRole.DestructiveRole,
        )
        box.addButton(
            "删除本会话记忆并归档", QMessageBox.ButtonRole.DestructiveRole,
        )
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(box.buttons()[-1])
        box.show()
        QApplication.processEvents()
        _grab(box, "10-delete-session-choice.png")
        box.close()
        log("[10] 三选一对话框已截图")

        # ---- 12 拓扑详情页记忆入口（工作组 / 项目 / 会话） -----------------
        window.topology._render_memory_panel(alpha)
        window._select_page(1)
        QApplication.processEvents()
        rows = window.topology.memory_rows.count()
        log(f"[12] 拓扑记忆行数={rows}")
        _grab(window, "12-workgroup-memory-entry.png")

        # ---- 11 继承 / 合并预显影响（独立对话框） -------------------------
        src = demo["alpha_space"]
        entries = service.list_memory_entries(src["id"], include_deleted=False)
        ids = [e["id"] for e in entries]
        dialog = InheritDialog(service, src, ids, parent=window)
        merge_idx = dialog.mode.findData("merge")
        dialog.mode.setCurrentIndex(merge_idx)
        QApplication.processEvents()
        log(f"[11] 继承预显：{dialog.preview.text()}")
        _grab(dialog, "11-inherit-preview.png")
        dialog.close()

        window.close()
    finally:
        await service.shutdown()


def main() -> int:
    QApplication.instance() or QApplication([])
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
    raise SystemExit(main())
