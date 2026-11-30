from __future__ import annotations

import asyncio
import html

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
    QVBoxLayout,
)

from agent_workbench.application.service import AppService


class BudgetRecoveryDialog(QDialog):
    """Three explicit user choices when a Task reaches its budget caps."""

    def __init__(self, reason: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("任务预算已超限")
        self.setMinimumWidth(460)
        layout = QVBoxLayout(self)
        text = QLabel(reason or "该任务已达到预算上限。")
        text.setWordWrap(True)
        layout.addWidget(text)

        row = QHBoxLayout()
        row.addWidget(QLabel("处理方式"))
        self.action = QComboBox()
        self.action.addItem("追加预算（提高已超限的上限）", "extend")
        self.action.addItem("解除该任务的预算限制", "remove")
        self.action.addItem("结束该任务", "cancel")
        self.action.currentIndexChanged.connect(self._sync_percent)
        row.addWidget(self.action, 1)
        layout.addLayout(row)

        percent_row = QHBoxLayout()
        percent_row.addWidget(QLabel("追加比例"))
        self.percent = QDoubleSpinBox()
        self.percent.setRange(5, 500)
        self.percent.setSingleStep(10)
        self.percent.setValue(50)
        self.percent.setSuffix("%")
        percent_row.addWidget(self.percent)
        percent_row.addStretch(1)
        layout.addLayout(percent_row)

        note = QLabel("追加只影响本任务，并记录在预算事件中；解除限制会移除本任务全部预算上限。")
        note.setWordWrap(True)
        note.setObjectName("subtle")
        layout.addWidget(note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._sync_percent()

    def _sync_percent(self) -> None:
        self.percent.setEnabled(self.action.currentData() == "extend")

    def choice(self) -> tuple[str, int]:
        return str(self.action.currentData()), int(self.percent.value())


class TaskManagerDialog(QDialog):
    """Minimal task lifecycle console: list, pause, resume, cancel."""

    def __init__(self, service: AppService, parent=None):
        super().__init__(parent)
        self.service = service
        self.setWindowTitle("任务管理")
        self.resize(980, 520)

        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels([
            "标题", "状态", "Agent", "Turn", "Delivery", "预算用量", "恢复", "更新时间",
        ])
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.itemSelectionChanged.connect(self._show_detail)

        self.detail = QTextBrowser()
        self.detail.setMaximumHeight(120)

        pause = QPushButton("暂停")
        pause.clicked.connect(self._pause)
        resume = QPushButton("恢复")
        resume.clicked.connect(self._resume)
        cancel = QPushButton("取消")
        cancel.clicked.connect(self._cancel)
        refresh = QPushButton("刷新")
        refresh.clicked.connect(self.refresh)
        buttons = QHBoxLayout()
        for button in (pause, resume, cancel, refresh):
            buttons.addWidget(button)
        buttons.addStretch(1)

        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        box.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Task 是完整工作；Turn 和 Delivery 只记录其中的一次推理或一次投递。"))
        layout.addWidget(self.table, 1)
        layout.addWidget(QLabel("任务详情"))
        layout.addWidget(self.detail)
        layout.addLayout(buttons)
        layout.addWidget(box)
        self.refresh()

    def _selected_task_id(self) -> str | None:
        row = self.table.currentRow()
        if row < 0:
            return None
        item = self.table.item(row, 0)
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def refresh(self) -> None:
        tasks = self.service.list_tasks()
        keep_id = self._selected_task_id()
        self.table.setRowCount(len(tasks))
        for row, task in enumerate(tasks):
            sessions = self.service.task_sessions(task.id)
            turns = self.service.task_turns(task.id)
            deliveries = self.service.task_deliveries(task.id)
            report = self.service.task_budget(task.id)
            usage = report.usage if report else self.service.task_usage(task.id)
            limits = report.limits if report else {}
            budget = self._budget_text(usage, limits)
            values = [
                task.title,
                task.status,
                str(len(sessions)),
                str(len(turns)),
                str(len(deliveries)),
                budget,
                "需恢复" if task.progress.get("recovery_required") else "-",
                task.updated_at,
            ]
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                if col == 0:
                    item.setData(Qt.ItemDataRole.UserRole, task.id)
                self.table.setItem(row, col, item)
        if tasks:
            target = 0
            if keep_id:
                for row, task in enumerate(tasks):
                    if task.id == keep_id:
                        target = row
                        break
            self.table.selectRow(target)
            # 选中行可能没变，selectionChanged 不会触发，这里强制重画详情，
            # 避免列表已是新状态、详情还停在旧的“paused / 需恢复”。
            self._show_detail()
        else:
            self.detail.clear()

    @staticmethod
    def _budget_text(usage: dict, limits: dict) -> str:
        if not limits:
            return (
                f"tokens {usage.get('total_tokens', 0)} / "
                f"calls {usage.get('model_calls', 0)} / "
                f"tools {usage.get('tool_calls', 0)}"
            )
        parts = []
        labels = {
            "max_tokens": ("tokens", "total_tokens"),
            "max_model_calls": ("calls", "model_calls"),
            "max_tool_calls": ("tools", "tool_calls"),
            "max_wall_seconds": ("sec", "wall_seconds"),
        }
        for key, (label, usage_key) in labels.items():
            if key in limits:
                parts.append(f"{label} {usage.get(usage_key, 0)}/{limits[key]:g}")
        return " ".join(parts)

    def _show_detail(self) -> None:
        task_id = self._selected_task_id()
        if not task_id:
            self.detail.clear()
            return
        task = self.service.get_task(task_id)
        if task is None:
            self.detail.clear()
            return
        session_rows = []
        for session_id in self.service.task_sessions(task_id):
            session = self.service.get_session(session_id)
            session_rows.append(
                f"{html.escape(session.name if session else session_id)} "
                f"({html.escape(session_id)})"
            )
        turns = self.service.task_turns(task_id)
        deliveries = self.service.task_deliveries(task_id)
        report = self.service.task_budget(task_id)
        turn_text = "<br>".join(
            f"{html.escape(t.id)} · {html.escape(t.status)} · "
            f"{html.escape(t.started_at or '')}"
            for t in turns[:20]
        ) or "（无）"
        delivery_text = "<br>".join(
            f"{html.escape(d.id)} · {html.escape(d.status)} · "
            f"{html.escape(d.recipient_session_id)}"
            for d in deliveries[:20]
        ) or "（无）"
        budget_text = html.escape(str(report.to_dict() if report else {}))
        recovery = html.escape(str(task.progress.get("recovery_reason") or "-"))
        block_reason = html.escape(str(task.progress.get("budget_block_reason") or "-"))
        self.detail.setHtml(
            f"<b>{html.escape(task.title)}</b><br>"
            f"ID: {html.escape(task.id)}<br>"
            f"目标: {html.escape(task.goal or '（未填写）')}<br>"
            f"状态: {html.escape(task.status)} · 恢复原因: {recovery}<br>"
            f"预算: {budget_text}<br>"
            f"预算阻断: {block_reason}<br>"
            f"Agent:<br><pre>{'<br>'.join(session_rows) or '（无）'}</pre>"
            f"Turn:<br><pre>{turn_text}</pre>"
            f"Delivery:<br><pre>{delivery_text}</pre>"
        )

    def _pause(self) -> None:
        task_id = self._selected_task_id()
        if not task_id:
            return
        try:
            self.service.pause_task(task_id)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "暂停失败", str(exc))
        self.refresh()

    def _resume(self) -> None:
        task_id = self._selected_task_id()
        if not task_id:
            return
        task = self.service.get_task(task_id)
        budget_action = None
        budget_percent = 50
        if task is not None and task.progress.get("budget_blocked"):
            reason = str(task.progress.get("budget_block_reason") or "该任务已达到预算上限。")
            dialog = BudgetRecoveryDialog(reason, self)
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            budget_action, budget_percent = dialog.choice()
        asyncio.ensure_future(self._resume_async(task_id, budget_action, budget_percent))

    async def _resume_async(
        self, task_id: str, budget_action: str | None, budget_percent: int,
    ) -> None:
        try:
            await self.service.resume_task(
                task_id, budget_action=budget_action, budget_percent=budget_percent,
            )
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "恢复失败", str(exc))
        self.refresh()

    def _cancel(self) -> None:
        task_id = self._selected_task_id()
        if not task_id:
            return
        if QMessageBox.question(self, "取消任务", "取消后该任务关联的协作会停止，确定继续？") != QMessageBox.StandardButton.Yes:
            return
        try:
            self.service.cancel_task(task_id)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "取消失败", str(exc))
        self.refresh()


class RecoveryDialog(QDialog):
    """Human review for `uncertain` deliveries; never auto-replays."""

    def __init__(self, service: AppService, parent=None):
        super().__init__(parent)
        self.service = service
        self.setWindowTitle("恢复与人工核验")
        self.resize(1060, 620)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["投递", "协作", "接收会话", "外部副作用", "错误"])
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.itemSelectionChanged.connect(self._show_actions)

        self.force = QCheckBox("已人工核验外部副作用，允许强制重新投递")
        self.turns = QTableWidget(0, 4)
        self.turns.setHorizontalHeaderLabels(["Turn", "会话", "原因", "发现时间"])
        self.turns.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.turns.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.turns.horizontalHeader().setStretchLastSection(True)
        self.turns.setMaximumHeight(160)
        self.actions = QTextBrowser()
        self.actions.setMaximumHeight(150)

        requeue = QPushButton("重新排队")
        requeue.clicked.connect(lambda: self._resolve("requeue"))
        accept = QPushButton("确认已完成")
        accept.clicked.connect(lambda: self._resolve("accept"))
        discard = QPushButton("放弃恢复")
        discard.clicked.connect(lambda: self._resolve("discard"))
        refresh = QPushButton("刷新")
        refresh.clicked.connect(self.refresh)
        row = QHBoxLayout()
        for button in (requeue, accept, discard, refresh):
            row.addWidget(button)
        row.addWidget(self.force)
        row.addStretch(1)

        self.turn_done = QPushButton("Turn 确认已完成")
        self.turn_done.clicked.connect(lambda: self._resolve_turn("confirmed_done"))
        self.turn_not_done = QPushButton("Turn 确认未执行")
        self.turn_not_done.clicked.connect(lambda: self._resolve_turn("confirmed_not_done"))
        self.turn_abandon = QPushButton("Turn 终止链")
        self.turn_abandon.clicked.connect(lambda: self._resolve_turn("abandoned"))
        turn_row = QHBoxLayout()
        for button in (self.turn_done, self.turn_not_done, self.turn_abandon):
            turn_row.addWidget(button)
        turn_row.addStretch(1)

        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        box.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("进程中断后的 uncertain 投递不会自动重放。请先核对外部副作用，再选择动作。"))
        layout.addWidget(self.table, 1)
        layout.addWidget(QLabel("中断 Turn 的人工核验（pending 不自动重放）"))
        layout.addWidget(self.turns)
        layout.addLayout(turn_row)
        layout.addWidget(QLabel("审批记录"))
        layout.addWidget(self.actions)
        layout.addLayout(row)
        layout.addWidget(box)
        self.refresh()

    def _selected(self):
        row = self.table.currentRow()
        if row < 0:
            return None
        item = self.table.item(row, 0)
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def refresh(self) -> None:
        deliveries = self.service.uncertain_deliveries()
        self.table.setRowCount(len(deliveries))
        for row, delivery in enumerate(deliveries):
            effects = self.service.external_effects(delivery.id)
            values = [
                delivery.id, delivery.collaboration_id, delivery.recipient_session_id,
                str(len(effects)), delivery.error or "",
            ]
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                if col == 0:
                    item.setData(Qt.ItemDataRole.UserRole, delivery.id)
                self.table.setItem(row, col, item)
        if deliveries:
            self.table.selectRow(0)
        else:
            self.actions.setHtml("<i>当前没有 uncertain 投递。</i>")
        pending_turns = self.service.pending_turn_verifications()
        self.turns.setRowCount(len(pending_turns))
        for row, item in enumerate(pending_turns):
            for col, value in enumerate((
                item["turn_id"], item["session_id"], item["reason"], item["created_at"],
            )):
                cell = QTableWidgetItem(str(value))
                if col == 0:
                    cell.setData(Qt.ItemDataRole.UserRole, item["turn_id"])
                self.turns.setItem(row, col, cell)
        if pending_turns:
            self.turns.selectRow(0)

    def _resolve_turn(self, status: str) -> None:
        row = self.turns.currentRow()
        if row < 0:
            return
        cell = self.turns.item(row, 0)
        if cell is None:
            return
        turn_id = cell.data(Qt.ItemDataRole.UserRole)
        if not turn_id:
            return
        self.service.resolve_turn_verification(turn_id, status)
        self.refresh()

    def _show_actions(self) -> None:
        delivery_id = self._selected()
        if not delivery_id:
            return
        actions = self.service.recovery_actions(delivery_id)
        if not actions:
            self.actions.setHtml("<i>尚未人工处理；外部操作结果未知。</i>")
            return
        lines = [
            f"{a.created_at} · {a.action} · {a.before_status} → {a.after_status} · {a.note or ''}"
            for a in actions
        ]
        self.actions.setPlainText("\n".join(lines))

    def _resolve(self, action: str) -> None:
        delivery_id = self._selected()
        if not delivery_id:
            return
        labels = {"requeue": "重新排队", "accept": "确认已完成", "discard": "放弃恢复"}
        if action == "requeue" and not self.force.isChecked():
            QMessageBox.information(self, "需要核验", "请先核对审计记录并勾选“已人工核验”，再重新排队。")
            return
        if QMessageBox.question(
            self, labels[action], f"对投递 {delivery_id} 执行“{labels[action]}”？"
        ) != QMessageBox.StandardButton.Yes:
            return
        try:
            asyncio.ensure_future(self._do_resolve(
                delivery_id, action, labels[action], self.force.isChecked()
            ))
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "恢复失败", str(exc))

    async def _do_resolve(self, delivery_id: str, action: str, label: str, force: bool) -> None:
        try:
            result = await self.service.resolve_uncertain_delivery(
                delivery_id, action, note=f"UI 人工核验：{label}", force=force,
            )
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "恢复失败", str(exc))
            return
        if result.get("status") != "ok":
            QMessageBox.critical(self, "恢复失败", result.get("error", "未知错误"))
            return
        self.refresh()
