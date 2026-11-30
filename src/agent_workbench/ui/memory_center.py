"""长期记忆系统 M1：记忆中心六区页面 + 授权/继承对话框 + 设置分区。

所有数据与写操作均走真实 AppService（M0 服务层），不在页面内写 SQL，
不展示假数据；无数据时呈现空状态。Agent 工具注册表不包含这些 API，
页面说明中已注明记忆配置只能由人工在界面上修改。
"""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QTextBlockFormat, QTextCursor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from agent_workbench.application.service import AppService
from agent_workbench.ui.components import Card, IconButton, SectionLabel, ToggleRow
from agent_workbench.ui.design import colors, connect_theme
from agent_workbench.ui.i18n import t


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _spawn(coro) -> None:
    """Run a coroutine from a Qt slot; fall back for non-qasync smoke runs."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        asyncio.run(coro)
        return
    loop.create_task(coro)


def _fmt(value: str | None) -> str:
    if not value:
        return "—"
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt.strftime("%m-%d %H:%M")
    except Exception:
        return str(value)[:16]


def _fmt_full(value: str | None) -> str:
    if not value:
        return "—"
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return str(value)[:24]


def _session_name(service: AppService, session_id: str | None) -> str:
    if not session_id:
        return "—"
    session = service.get_session(session_id)
    return session.name if session is not None else session_id[:8]


def _space_label(service: AppService, space: dict[str, Any]) -> str:
    if space["kind"] == "session":
        return _session_name(service, space["owner_id"])
    if space.get("name"):
        return str(space["name"])
    labels = {"project": t("项目记忆", "Project memory"), "workgroup": t("工作组记忆", "Workgroup memory")}
    return labels.get(space["kind"], space["id"])


def _space_subtitle(service: AppService, space: dict[str, Any]) -> str:
    if space["kind"] == "session":
        return f"session · {space['owner_id'][:8]}"
    if space["kind"] == "workgroup":
        return f"workgroup · {space.get('workgroup_id') or space['id'][:8]}"
    return f"project · owner={space.get('owner_id') or 'default'}"


def _style_list(widget: QListWidget) -> None:
    c = colors()
    widget.setStyleSheet(
        f"QListWidget{{color:{c['text_2']};font-size:10px;}}"
        f"QListWidget::item{{padding:6px 7px;border-radius:5px;}}"
        f"QListWidget::item:selected{{background:{c['selection_bg']};color:{c['text']};}}"
    )


def _body_edit(edit: QPlainTextEdit) -> None:
    """阅读型正文控件：16px；行高在填文本时按 25px 固定设置。"""
    edit.setStyleSheet("QPlainTextEdit{font-size:16px;padding:10px 12px;}")
    font = edit.font()
    font.setPixelSize(16)
    edit.setFont(font)


def _fill_body(edit: QPlainTextEdit, text: str) -> None:
    """写入正文并把每个文本块固定到 25px 行高（24–26px 区间）。"""
    edit.setPlainText(text)
    fmt = QTextBlockFormat()
    # FixedHeight = 2（QTextBlockFormat::LineHeightType）
    fmt.setLineHeight(25.0, 2)
    block = edit.document().firstBlock()
    while block.isValid():
        QTextCursor(block).setBlockFormat(fmt)
        block = block.next()


# ---------------------------------------------------------------------------
# dialogs
# ---------------------------------------------------------------------------


class EntryEditDialog(QDialog):
    """新建 / 编辑记忆条目。保存由调用方经服务层执行。"""

    KINDS = ["note", "turn_summary", "fact", "preference", "other"]

    def __init__(self, service: AppService, space: dict[str, Any], entry: dict[str, Any] | None = None, parent=None):
        super().__init__(parent)
        self.service = service
        self.space = space
        self.entry = entry
        self.setWindowTitle(t("编辑记忆条目", "Edit memory entry") if entry else t("新建记忆条目", "New memory entry"))
        self.resize(520, 420)

        form = QVBoxLayout(self)
        form.setContentsMargins(18, 16, 18, 14)
        form.setSpacing(10)

        title_row = QHBoxLayout()
        title_row.addWidget(QLabel(t("标题", "Title")))
        self.title = QLineEdit(entry["title"] if entry and entry.get("title") else "")
        self.title.setPlaceholderText(t("条目标题", "Entry title"))
        title_row.addWidget(self.title, 1)
        form.addLayout(title_row)

        kind_row = QHBoxLayout()
        kind_row.addWidget(QLabel(t("类型", "Kind")))
        self.kind = QComboBox()
        for kind in self.KINDS:
            self.kind.addItem(kind, kind)
        current = entry["kind"] if entry else "note"
        idx = self.kind.findData(current)
        if idx >= 0:
            self.kind.setCurrentIndex(idx)
        else:
            self.kind.addItem(current, current)
            self.kind.setCurrentIndex(self.kind.count() - 1)
        kind_row.addWidget(self.kind, 1)
        form.addLayout(kind_row)

        form.addWidget(SectionLabel(t("内容", "Content")))
        self.content = QPlainTextEdit()
        _body_edit(self.content)
        self.content.setPlaceholderText(t("记忆内容…", "Memory content…"))
        if entry and entry.get("content"):
            _fill_body(self.content, entry["content"])
        form.addWidget(self.content, 1)

        self.error = QLabel("")
        self.error.setObjectName("Error")
        self.error.setWordWrap(True)
        self.error.setVisible(False)
        form.addWidget(self.error)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setObjectName("Primary")
        buttons.accepted.connect(self._validate)
        buttons.rejected.connect(self.reject)
        form.addWidget(buttons)

    def _validate(self) -> None:
        if not self.content.toPlainText().strip():
            self.error.setText(t("内容不能为空。", "Content cannot be empty."))
            self.error.setVisible(True)
            return
        self.accept()

    def values(self) -> dict[str, Any]:
        return {
            "title": self.title.text().strip(),
            "content": self.content.toPlainText().strip(),
            "kind": str(self.kind.currentData()),
        }


class GrantDialog(QDialog):
    """新建记忆授权：会话 / 空间 / 读写 / 单次·限时·持续。"""

    def __init__(self, service: AppService, parent=None, *, preset_session_id: str | None = None, preset_space_id: str | None = None):
        super().__init__(parent)
        self.service = service
        self.setWindowTitle(t("新建记忆授权", "Grant memory access"))
        self.resize(520, 380)

        form = QFormLayout(self)
        form.setContentsMargins(18, 16, 18, 14)
        form.setSpacing(10)

        self.session = QComboBox()
        self.session.addItem(t("全部会话", "All sessions"), None)
        for sess in service.list_sessions():
            self.session.addItem(f"{sess.name} · {sess.id[:8]}", sess.id)
        if preset_session_id:
            idx = self.session.findData(preset_session_id)
            if idx >= 0:
                self.session.setCurrentIndex(idx)
        form.addRow(t("会话", "Session"), self.session)

        self.space = QComboBox()
        self.space.addItem(t("全部空间", "All spaces"), None)
        for space in service.list_memory_spaces():
            if space["status"] != "active":
                continue
            self.space.addItem(f"{_space_label(service, space)} · {space['kind']}", space["id"])
        if preset_space_id:
            idx = self.space.findData(preset_space_id)
            if idx >= 0:
                self.space.setCurrentIndex(idx)
        form.addRow(t("记忆空间", "Memory space"), self.space)

        self.permission = QComboBox()
        self.permission.addItem(t("只读", "Read"), "read")
        self.permission.addItem(t("读写", "Read / write"), "write")
        form.addRow(t("权限", "Permission"), self.permission)

        self.mode = QComboBox()
        self.mode.addItem(t("单次", "Once"), "once")
        self.mode.addItem(t("限时", "Timed"), "timed")
        self.mode.addItem(t("持续", "Persistent"), "persistent")
        self.mode.currentIndexChanged.connect(self._mode_changed)
        form.addRow(t("有效期", "Mode"), self.mode)

        self.ttl = QSpinBox()
        self.ttl.setRange(1, 7 * 24 * 3600)
        self.ttl.setSuffix(t(" 秒", " sec"))
        self.ttl.setValue(3600)
        form.addRow(t("TTL（秒）", "TTL (seconds)"), self.ttl)

        self.reason = QLineEdit()
        self.reason.setPlaceholderText(t("授权原因（可选）", "Reason (optional)"))
        form.addRow(t("原因", "Reason"), self.reason)

        self.error = QLabel("")
        self.error.setObjectName("Error")
        self.error.setWordWrap(True)
        self.error.setVisible(False)
        form.addRow(self.error)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setObjectName("Primary")
        buttons.accepted.connect(self._validate)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

        self._mode_changed()

    def _mode_changed(self) -> None:
        self.ttl.setEnabled(str(self.mode.currentData()) == "timed")

    def _validate(self) -> None:
        session_id = self.session.currentData()
        space_id = self.space.currentData()
        if not session_id:
            self.error.setText(t("请选择会话。", "Choose a session."))
            self.error.setVisible(True)
            return
        if not space_id:
            self.error.setText(t("请选择记忆空间。", "Choose a memory space."))
            self.error.setVisible(True)
            return
        if str(self.mode.currentData()) == "timed" and self.ttl.value() <= 0:
            self.error.setText(t("限时授权必须提供正的 TTL。", "Timed grants need a positive TTL."))
            self.error.setVisible(True)
            return
        self.accept()

    def values(self) -> dict[str, Any]:
        mode = str(self.mode.currentData())
        return {
            "session_id": self.session.currentData(),
            "space_id": self.space.currentData(),
            "permission": str(self.permission.currentData()),
            "mode": mode,
            "ttl_seconds": self.ttl.value() if mode == "timed" else None,
            "reason": self.reason.text().strip() or None,
        }


class InheritDialog(QDialog):
    """继承 / 转移 / 合并条目到目标空间；提交前预显影响范围。"""

    def __init__(
        self,
        service: AppService,
        source_space: dict[str, Any],
        entry_ids: list[str],
        parent=None,
    ):
        super().__init__(parent)
        self.service = service
        self.source = source_space
        self.entry_ids = entry_ids
        self.result: dict[str, Any] | None = None
        self.setWindowTitle(t("继承 / 转移 / 合并条目", "Inherit / transfer / merge entries"))
        self.resize(540, 400)

        form = QVBoxLayout(self)
        form.setContentsMargins(18, 16, 18, 14)
        form.setSpacing(10)

        form.addWidget(SectionLabel(t("源空间", "Source space")))
        form.addWidget(QLabel(f"{_space_label(service, source_space)} · {source_space['kind']}"))

        self.target = QComboBox()
        for space in service.list_memory_spaces():
            if space["status"] != "active" or space["id"] == source_space["id"]:
                continue
            self.target.addItem(f"{_space_label(service, space)} · {space['kind']}", space["id"])
        target_row = QHBoxLayout()
        target_row.addWidget(QLabel(t("目标空间", "Target space")))
        target_row.addWidget(self.target, 1)
        form.addLayout(target_row)

        self.mode = QComboBox()
        self.mode.addItem(t("继承（复制，保留源条目）", "Inherit (copy, keep source)"), "inherit")
        self.mode.addItem(t("转移（源条目软删除）", "Transfer (soft-delete source)"), "transfer")
        self.mode.addItem(t("合并（跳过同内容条目）", "Merge (skip duplicates)"), "merge")
        self.mode.currentIndexChanged.connect(self._refresh_preview)
        mode_row = QHBoxLayout()
        mode_row.addWidget(QLabel(t("模式", "Mode")))
        mode_row.addWidget(self.mode, 1)
        form.addLayout(mode_row)

        self.preview = QLabel("")
        self.preview.setWordWrap(True)
        self.preview.setObjectName("Muted")
        form.addWidget(self.preview)

        self.entry_list = QListWidget()
        self.entry_list.setFixedHeight(140)
        for entry in service.list_memory_entries(source_space["id"], include_deleted=False):
            if entry_ids and entry["id"] not in entry_ids:
                continue
            item = QListWidgetItem(f"{entry.get('title') or t('（无标题）', '(untitled)')} · {entry['kind']}")
            item.setData(Qt.ItemDataRole.UserRole, entry["id"])
            item.setCheckState(Qt.CheckState.Checked)
            self.entry_list.addItem(item)
        form.addWidget(self.entry_list)

        self.error = QLabel("")
        self.error.setObjectName("Error")
        self.error.setWordWrap(True)
        self.error.setVisible(False)
        form.addWidget(self.error)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setObjectName("Primary")
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        form.addWidget(buttons)

        self._refresh_preview()

    def _selected_ids(self) -> list[str]:
        ids: list[str] = []
        for index in range(self.entry_list.count()):
            item = self.entry_list.item(index)
            if item.checkState() == Qt.CheckState.Checked:
                ids.append(str(item.data(Qt.ItemDataRole.UserRole)))
        return ids

    def _refresh_preview(self) -> None:
        target_id = self.target.currentData()
        mode = str(self.mode.currentData())
        ids = self._selected_ids()
        if not target_id or not ids:
            self.preview.setText(t("选择目标空间与条目后显示影响范围。", "Pick a target space and entries to preview."))
            return
        skipped = 0
        if mode == "merge":
            target_entries = self.service.list_memory_entries(target_id, include_deleted=False)
            target_hashes = {e.get("content_hash") for e in target_entries}
            for entry in self.service.list_memory_entries(self.source["id"], include_deleted=False):
                if entry["id"] in ids and entry.get("content_hash") in target_hashes:
                    skipped += 1
        action = {"inherit": t("继承", "inherit"), "transfer": t("转移", "transfer"), "merge": t("合并", "merge")}[mode]
        text = t(
            f"将 {len(ids)} 条{action}到目标空间",
            f"{len(ids)} entries will be {action}ed to the target space",
        )
        if mode == "merge":
            text += t(f"；预计跳过 {skipped} 条同内容条目", f"; {skipped} duplicate(s) will be skipped")
        if mode == "transfer":
            text += t("；源条目将被软删除", "; source entries will be soft-deleted")
        self.preview.setText(text)

    def _accept(self) -> None:
        target_id = self.target.currentData()
        ids = self._selected_ids()
        if not target_id:
            self.error.setText(t("请选择目标空间。", "Choose a target space."))
            self.error.setVisible(True)
            return
        if not ids:
            self.error.setText(t("请至少勾选一条条目。", "Select at least one entry."))
            self.error.setVisible(True)
            return
        self.target_id = target_id
        self.selected_ids = ids
        self.accept()


# ---------------------------------------------------------------------------
# shared browser: spaces + entries + detail
# ---------------------------------------------------------------------------


class SpaceBrowser(QWidget):
    """会话 / 项目 / 工作组共用的空间-条目-详情浏览区。"""

    def __init__(
        self,
        service: AppService,
        kind: str,
        *,
        allow_batch: bool = False,
        show_members: bool = False,
        parent=None,
    ):
        super().__init__(parent)
        self.service = service
        self.kind = kind
        self.allow_batch = allow_batch
        self.show_members = show_members
        self._space_id: str | None = None
        self._entry_id: str | None = None
        connect_theme(self, self.refresh)
        self._build()

    # -- construction ----------------------------------------------------

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 10, 18, 14)
        root.setSpacing(10)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        self.search = QLineEdit()
        self.search.setPlaceholderText(t("搜索标题或内容…", "Search title or content…"))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._reload_entries)
        toolbar.addWidget(self.search, 1)

        self.kind_filter = QComboBox()
        self.kind_filter.addItem(t("全部类型", "All kinds"), None)
        for kind in ("note", "turn_summary", "fact", "preference", "other"):
            self.kind_filter.addItem(kind, kind)
        self.kind_filter.currentIndexChanged.connect(self._reload_entries)
        toolbar.addWidget(self.kind_filter)

        refresh = IconButton("refresh", 30, t("刷新", "Refresh"))
        refresh.clicked.connect(self.refresh)
        toolbar.addWidget(refresh)
        root.addLayout(toolbar)

        if self.kind == "project":
            note = QLabel(
                t(
                    "项目空间以 owner_id 绑定；迁移项目目录后记忆仍保持关联，不随文件路径变化。",
                    "Project spaces are bound by owner_id; memory stays linked after the project directory moves.",
                )
            )
            note.setWordWrap(True)
            note.setObjectName("Muted")
            root.addWidget(note)

        body = QHBoxLayout()
        body.setSpacing(10)

        # left: spaces (+ members for workgroups)
        left = Card()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(10, 10, 10, 10)
        ll.setSpacing(6)
        ll.addWidget(SectionLabel(t("空间", "Spaces")))
        self.spaces = QListWidget()
        _style_list(self.spaces)
        self.spaces.currentItemChanged.connect(self._space_changed)
        ll.addWidget(self.spaces, 1)
        if self.show_members:
            ll.addWidget(SectionLabel(t("成员贡献", "Members")))
            self.members = QListWidget()
            _style_list(self.members)
            self.members.setFixedHeight(130)
            ll.addWidget(self.members)
            self.remove_member_btn = QPushButton(t("移除成员 / 退出撤销", "Remove member / revoke on leave"))
            self.remove_member_btn.setObjectName("Ghost")
            self.remove_member_btn.clicked.connect(self._remove_member)
            ll.addWidget(self.remove_member_btn)
        body.addWidget(left, 0)
        left.setFixedWidth(260)

        # middle: entries
        mid = Card()
        ml = QVBoxLayout(mid)
        ml.setContentsMargins(10, 10, 10, 10)
        ml.setSpacing(6)
        head_row = QHBoxLayout()
        head_row.addWidget(SectionLabel(t("条目", "Entries")))
        head_row.addStretch(1)
        self.new_btn = QPushButton(t("新建", "New"))
        self.new_btn.setObjectName("Ghost")
        self.new_btn.clicked.connect(self._new_entry)
        head_row.addWidget(self.new_btn)
        ml.addLayout(head_row)
        self.entries = QListWidget()
        _style_list(self.entries)
        self.entries.currentItemChanged.connect(self._entry_changed)
        ml.addWidget(self.entries, 1)
        body.addWidget(mid, 2)

        # right: detail
        right = Card(raised=True)
        rl = QVBoxLayout(right)
        rl.setContentsMargins(12, 11, 12, 11)
        rl.setSpacing(6)
        rl.addWidget(SectionLabel(t("详情", "Detail")))
        self.detail_title = QLabel(t("选择条目", "Select an entry"))
        self.detail_title.setWordWrap(True)
        self.detail_title.setStyleSheet("font-size:14px;font-weight:700;")
        rl.addWidget(self.detail_title)
        self.detail_meta = QLabel("")
        self.detail_meta.setWordWrap(True)
        self.detail_meta.setStyleSheet(f"color:{colors()['text_2']};font-size:9.5px;line-height:1.6;")
        rl.addWidget(self.detail_meta)
        self.detail_content = QPlainTextEdit()
        _body_edit(self.detail_content)
        self.detail_content.setReadOnly(True)
        rl.addWidget(self.detail_content, 1)
        self.detail_lineage = QLabel("")
        self.detail_lineage.setObjectName("Muted")
        self.detail_lineage.setWordWrap(True)
        rl.addWidget(self.detail_lineage)

        actions = QHBoxLayout()
        self.edit_btn = QPushButton(t("编辑", "Edit"))
        self.edit_btn.clicked.connect(self._edit_entry)
        self.delete_btn = QPushButton(t("软删除", "Delete"))
        self.delete_btn.setObjectName("Danger")
        self.delete_btn.clicked.connect(self._soft_delete)
        actions.addWidget(self.edit_btn)
        actions.addWidget(self.delete_btn)
        rl.addLayout(actions)

        if self.allow_batch:
            self.batch_btn = QPushButton(t("继承 / 转移 / 合并…", "Inherit / transfer / merge…"))
            self.batch_btn.clicked.connect(self._batch_inherit)
            rl.addWidget(self.batch_btn)

        if self.show_members:
            self.archive_btn = QPushButton(t("归档空间", "Archive space"))
            self.archive_btn.clicked.connect(self._archive_space)
            rl.addWidget(self.archive_btn)

        self.status = QLabel("")
        self.status.setObjectName("Muted")
        self.status.setWordWrap(True)
        rl.addWidget(self.status)

        body.addWidget(right, 1)
        root.addLayout(body, 1)

    # -- data loading ---------------------------------------------------

    def refresh(self) -> None:
        _style_list(self.spaces)
        _style_list(self.entries)
        if self.show_members:
            _style_list(self.members)
        try:
            spaces = self.service.list_memory_spaces(self.kind)
        except Exception as exc:  # noqa: BLE001
            self._show_error(exc)
            return
        self.spaces.blockSignals(True)
        self.spaces.clear()
        for space in spaces:
            item = QListWidgetItem(f"{_space_label(self.service, space)}\n{_space_subtitle(self.service, space)}")
            item.setData(Qt.ItemDataRole.UserRole, space)
            self.spaces.addItem(item)
        self.spaces.blockSignals(False)
        if self._space_id:
            for index in range(self.spaces.count()):
                data = self.spaces.item(index).data(Qt.ItemDataRole.UserRole)
                if data and data["id"] == self._space_id:
                    self.spaces.setCurrentRow(index)
                    break
        if self.spaces.count():
            self.spaces.setCurrentRow(0)
        else:
            self._space_id = None
            self._reload_entries()

    def _current_space(self) -> dict[str, Any] | None:
        item = self.spaces.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _space_changed(self, current, _previous) -> None:
        if current is None:
            return
        space = current.data(Qt.ItemDataRole.UserRole)
        self._space_id = space["id"]
        self._entry_id = None
        self._reload_entries()
        if self.show_members:
            self._reload_members()

    def _reload_entries(self) -> None:
        space = self._current_space()
        self.entries.blockSignals(True)
        self.entries.clear()
        self.entries.blockSignals(False)
        if space is None:
            self._show_detail(None, space)
            return
        query = self.search.text().strip() or None
        kind = self.kind_filter.currentData()
        try:
            if query:
                found = self.service.search_memory(query, space_kind=self.kind)
                entries = [e for e in found if e["space_id"] == space["id"]]
            else:
                entries = self.service.list_memory_entries(
                    space["id"], kind=kind, include_deleted=False,
                )
            if kind:
                entries = [e for e in entries if e["kind"] == kind]
        except Exception as exc:  # noqa: BLE001
            self._show_error(exc)
            return
        if not entries:
            hint = QListWidgetItem(t("暂无条目。", "No entries."))
            hint.setFlags(Qt.ItemFlag.NoItemFlags)
            self.entries.addItem(hint)
            self._show_detail(None, space)
            return
        for entry in entries:
            item = QListWidgetItem(f"{entry.get('title') or t('（无标题）', '(untitled)')} · {entry['kind']}")
            item.setData(Qt.ItemDataRole.UserRole, entry["id"])
            if self.allow_batch:
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(Qt.CheckState.Unchecked)
            self.entries.addItem(item)
        self.entries.setCurrentRow(0)

    def _reload_members(self) -> None:
        space = self._current_space()
        self.members.clear()
        if space is None:
            return
        try:
            members = self.service.list_workgroup_members(space["id"], active_only=True)
            grants = self.service.list_memory_grants(space_id=space["id"], include_revoked=False)
        except Exception as exc:  # noqa: BLE001
            self._show_error(exc)
            return
        if not members:
            self.members.addItem(t("暂无成员。", "No members."))
        for member in members:
            grant = next((g for g in grants if g["session_id"] == member["session_id"]), None)
            grant_text = grant["permission"] if grant else t("无读权", "no grant")
            item = QListWidgetItem(
                f"{_session_name(self.service, member['session_id'])} · {member['role']} · {grant_text}"
            )
            item.setData(Qt.ItemDataRole.UserRole, member)
            self.members.addItem(item)

    def _selected_entry(self) -> dict[str, Any] | None:
        if not self._space_id:
            return None
        item = self.entries.currentItem()
        if item is None or not item.data(Qt.ItemDataRole.UserRole):
            return None
        entry_id = str(item.data(Qt.ItemDataRole.UserRole))
        return self.service.read_memory_entry(entry_id)

    def _entry_changed(self, current, _previous) -> None:
        if current is None:
            return
        entry_id = current.data(Qt.ItemDataRole.UserRole)
        if not entry_id:
            return
        self._entry_id = str(entry_id)
        entry = self.service.read_memory_entry(self._entry_id)
        self._show_detail(entry, self._current_space())

    def _show_detail(self, entry: dict[str, Any] | None, space: dict[str, Any] | None) -> None:
        if entry is None:
            self.detail_title.setText(t("选择条目", "Select an entry"))
            self.detail_meta.setText("")
            self.detail_content.setPlainText("")
            self.detail_lineage.setText("")
            self.edit_btn.setEnabled(False)
            self.delete_btn.setEnabled(False)
            return
        self.detail_title.setText(entry.get("title") or t("（无标题）", "(untitled)"))
        contributed = _session_name(self.service, entry.get("contributed_session_id"))
        self.detail_meta.setText(
            f"{t('来源', 'Source')}: {entry.get('source') or '—'}\n"
            f"{t('归属空间', 'Space')}: {_space_label(self.service, space) if space else '—'}\n"
            f"{t('贡献会话', 'Contributed by')}: {contributed}\n"
            f"{t('创建', 'Created')}: {_fmt_full(entry.get('created_at'))}\n"
            f"{t('更新', 'Updated')}: {_fmt_full(entry.get('updated_at'))}"
        )
        _fill_body(self.detail_content, entry.get("content") or "")
        lineage = entry.get("lineage_id")
        self.detail_lineage.setText(
            t("继承自条目", "Lineage") + f"  {lineage[:8]}" if lineage else t("原始条目", "Original entry")
        )
        self.edit_btn.setEnabled(True)
        self.delete_btn.setEnabled(True)

    def _show_error(self, exc: Exception) -> None:
        self.status.setText(f"{type(exc).__name__}: {exc}")

    # -- actions ---------------------------------------------------------

    def _actor_for(self, entry: dict[str, Any] | None, space: dict[str, Any]) -> str | None:
        if entry and entry.get("contributed_session_id"):
            return entry["contributed_session_id"]
        if space["kind"] == "session":
            return space.get("owner_id")
        return None

    def _new_entry(self) -> None:
        space = self._current_space()
        if space is None:
            return
        dialog = EntryEditDialog(self.service, space, None, self)
        if not dialog.exec():
            return
        values = dialog.values()
        actor = space.get("owner_id") if space["kind"] == "session" else None
        _spawn(self._upsert(space["id"], None, values, actor))

    def _edit_entry(self) -> None:
        entry = self._selected_entry()
        space = self._current_space()
        if entry is None or space is None:
            return
        dialog = EntryEditDialog(self.service, space, entry, self)
        if not dialog.exec():
            return
        values = dialog.values()
        actor = self._actor_for(entry, space)
        _spawn(self._upsert(space["id"], entry["id"], values, actor))

    async def _upsert(self, space_id: str, entry_id: str | None, values: dict[str, Any], actor: str | None) -> None:
        try:
            await self.service.upsert_memory_entry(
                space_id, values["title"], values["content"],
                kind=values["kind"], source="user",
                contributed_session_id=actor, entry_id=entry_id,
                actor_session_id=actor,
            )
            self.status.setText(t("已保存", "Saved"))
        except Exception as exc:  # noqa: BLE001
            self.status.setText(f"{type(exc).__name__}: {exc}")
        self._reload_entries()

    def _soft_delete(self) -> None:
        entry = self._selected_entry()
        if entry is None:
            return
        if QMessageBox.question(
            self, t("删除条目", "Delete entry"),
            t("将该条目移入归档？可在归档区恢复。", "Move this entry to archive? It can be restored there."),
        ) != QMessageBox.StandardButton.Yes:
            return
        _spawn(self._delete(entry["id"], hard=False))

    async def _delete(self, entry_id: str, hard: bool) -> None:
        try:
            await self.service.delete_memory_entry(entry_id, hard=hard)
            self.status.setText(t("已删除", "Deleted"))
        except Exception as exc:  # noqa: BLE001
            self.status.setText(f"{type(exc).__name__}: {exc}")
        self._reload_entries()

    def _batch_inherit(self) -> None:
        space = self._current_space()
        if space is None:
            return
        ids: list[str] = []
        for index in range(self.entries.count()):
            item = self.entries.item(index)
            if item.checkState() == Qt.CheckState.Checked:
                ids.append(str(item.data(Qt.ItemDataRole.UserRole)))
        if not ids:
            QMessageBox.information(self, t("未选择条目", "No selection"), t("请先勾选要继承 / 转移 / 合并的条目。", "Check entries first."))
            return
        dialog = InheritDialog(self.service, space, ids, self)
        if not dialog.exec():
            return
        _spawn(self._inherit(dialog))

    async def _inherit(self, dialog: InheritDialog) -> None:
        try:
            result = await self.service.inherit_memory_entries(
                self._space_id, dialog.target_id,
                entry_ids=dialog.selected_ids, mode=str(dialog.mode.currentData()),
            )
            self.status.setText(
                t(f"完成：复制 {result['copied']} 条，跳过 {result['skipped']} 条",
                  f"Done: copied {result['copied']}, skipped {result['skipped']}")
            )
        except Exception as exc:  # noqa: BLE001
            self.status.setText(f"{type(exc).__name__}: {exc}")
        self._reload_entries()

    def _archive_space(self) -> None:
        space = self._current_space()
        if space is None:
            return
        if QMessageBox.question(
            self, t("归档空间", "Archive space"),
            t("归档后该空间的授权将被撤销，历史条目保留在归档区。", "Grants are revoked on archive; history entries stay."),
        ) != QMessageBox.StandardButton.Yes:
            return
        try:
            self.service.archive_memory_space(space["id"])
            self.status.setText(t("空间已归档", "Space archived"))
        except Exception as exc:  # noqa: BLE001
            self._show_error(exc)
        self.refresh()

    def _remove_member(self) -> None:
        space = self._current_space()
        item = self.members.currentItem() if self.show_members else None
        if space is None or item is None:
            return
        member = item.data(Qt.ItemDataRole.UserRole)
        if QMessageBox.question(
            self, t("移除成员", "Remove member"),
            t("移除后该成员在本工作组的记忆授权一并撤销。", "The member's grants on this workgroup are revoked."),
        ) != QMessageBox.StandardButton.Yes:
            return
        try:
            self.service.remove_workgroup_member(space["id"], member["session_id"])
            self.status.setText(t("成员已移除", "Member removed"))
        except Exception as exc:  # noqa: BLE001
            self._show_error(exc)
        self._reload_members()


# ---------------------------------------------------------------------------
# archive panel
# ---------------------------------------------------------------------------


class ArchivePanel(QWidget):
    def __init__(self, service: AppService, parent=None):
        super().__init__(parent)
        self.service = service
        self._entry_id: str | None = None
        connect_theme(self, self.refresh)
        self._build()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 10, 18, 14)
        root.setSpacing(10)
        root.addWidget(SectionLabel(t("归档空间与已删除条目", "Archived spaces and deleted entries")))

        body = QHBoxLayout()
        body.setSpacing(10)

        left = Card()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(10, 10, 10, 10)
        ll.setSpacing(6)
        ll.addWidget(SectionLabel(t("归档空间", "Archived spaces")))
        self.spaces = QListWidget()
        _style_list(self.spaces)
        self.spaces.currentItemChanged.connect(self._space_changed)
        ll.addWidget(self.spaces, 1)
        body.addWidget(left, 0)
        left.setFixedWidth(260)

        mid = Card()
        ml = QVBoxLayout(mid)
        ml.setContentsMargins(10, 10, 10, 10)
        ml.addWidget(SectionLabel(t("已删除条目", "Deleted entries")))
        self.entries = QListWidget()
        _style_list(self.entries)
        self.entries.currentItemChanged.connect(self._entry_changed)
        ml.addWidget(self.entries, 1)
        body.addWidget(mid, 2)

        right = Card(raised=True)
        rl = QVBoxLayout(right)
        rl.setContentsMargins(12, 11, 12, 11)
        rl.setSpacing(6)
        rl.addWidget(SectionLabel(t("详情", "Detail")))
        self.title = QLabel(t("选择条目", "Select an entry"))
        self.title.setStyleSheet("font-size:14px;font-weight:700;")
        rl.addWidget(self.title)
        self.meta = QLabel("")
        self.meta.setWordWrap(True)
        self.meta.setStyleSheet(f"color:{colors()['text_2']};font-size:9.5px;line-height:1.6;")
        rl.addWidget(self.meta)
        self.content = QPlainTextEdit()
        _body_edit(self.content)
        self.content.setReadOnly(True)
        rl.addWidget(self.content, 1)
        actions = QHBoxLayout()
        self.restore_btn = QPushButton(t("恢复", "Restore"))
        self.restore_btn.clicked.connect(self._restore)
        self.hard_btn = QPushButton(t("永久删除", "Delete permanently"))
        self.hard_btn.setObjectName("Danger")
        self.hard_btn.clicked.connect(self._hard_delete)
        actions.addWidget(self.restore_btn)
        actions.addWidget(self.hard_btn)
        rl.addLayout(actions)
        self.status = QLabel("")
        self.status.setObjectName("Muted")
        rl.addWidget(self.status)
        body.addWidget(right, 1)
        root.addLayout(body, 1)

    def refresh(self) -> None:
        _style_list(self.spaces)
        _style_list(self.entries)
        self.spaces.blockSignals(True)
        self.spaces.clear()
        try:
            archived = [s for s in self.service.list_memory_spaces() if s["status"] == "archived"]
        except Exception as exc:  # noqa: BLE001
            self.status.setText(f"{type(exc).__name__}: {exc}")
            return
        if not archived:
            hint = QListWidgetItem(t("暂无归档空间。", "No archived spaces."))
            hint.setFlags(Qt.ItemFlag.NoItemFlags)
            self.spaces.addItem(hint)
        for space in archived:
            item = QListWidgetItem(f"{_space_label(self.service, space)} · {space['kind']}")
            item.setData(Qt.ItemDataRole.UserRole, space)
            self.spaces.addItem(item)
        self.spaces.blockSignals(False)
        self._reload_entries()

    def _current_space(self) -> dict[str, Any] | None:
        item = self.spaces.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _space_changed(self, _current, _previous) -> None:
        self._reload_entries()

    def _reload_entries(self) -> None:
        space = self._current_space()
        self.entries.blockSignals(True)
        self.entries.clear()
        self.entries.blockSignals(False)
        entries: list[dict[str, Any]] = []
        try:
            if space is not None:
                entries = self.service.list_memory_entries(space["id"], include_deleted=True)
            else:
                # deleted entries across all spaces
                for sp in self.service.list_memory_spaces():
                    entries.extend(
                        self.service.list_memory_entries(sp["id"], include_deleted=True)
                    )
            entries = [e for e in entries if e.get("deleted_at")]
        except Exception as exc:  # noqa: BLE001
            self.status.setText(f"{type(exc).__name__}: {exc}")
            return
        if not entries:
            hint = QListWidgetItem(t("暂无已删除条目。", "No deleted entries."))
            hint.setFlags(Qt.ItemFlag.NoItemFlags)
            self.entries.addItem(hint)
            self._show_detail(None)
            return
        for entry in entries:
            item = QListWidgetItem(f"{entry.get('title') or t('（无标题）', '(untitled)')} · {entry['kind']}")
            item.setData(Qt.ItemDataRole.UserRole, entry["id"])
            self.entries.addItem(item)
        self.entries.setCurrentRow(0)

    def _entry_changed(self, current, _previous) -> None:
        if current is None:
            return
        entry_id = current.data(Qt.ItemDataRole.UserRole)
        if not entry_id:
            return
        self._entry_id = str(entry_id)
        self._show_detail(self.service.read_memory_entry(self._entry_id))

    def _show_detail(self, entry: dict[str, Any] | None) -> None:
        if entry is None:
            self.title.setText(t("选择条目", "Select an entry"))
            self.meta.setText("")
            self.content.setPlainText("")
            self.restore_btn.setEnabled(False)
            self.hard_btn.setEnabled(False)
            return
        self.title.setText(entry.get("title") or t("（无标题）", "(untitled)"))
        space = self.service.get_memory_space(entry["space_id"])
        self.meta.setText(
            f"{t('空间', 'Space')}: {_space_label(self.service, space) if space else entry['space_id'][:8]}\n"
            f"{t('类型', 'Kind')}: {entry['kind']} · {t('来源', 'Source')} {entry.get('source') or '—'}\n"
            f"{t('删除于', 'Deleted')}: {_fmt_full(entry.get('deleted_at'))}\n"
            f"{t('更新', 'Updated')}: {_fmt_full(entry.get('updated_at'))}"
        )
        _fill_body(self.content, entry.get("content") or "")
        self.restore_btn.setEnabled(True)
        self.hard_btn.setEnabled(True)

    def _restore(self) -> None:
        if not self._entry_id:
            return
        _spawn(self._restore_async(self._entry_id))

    async def _restore_async(self, entry_id: str) -> None:
        try:
            await self.service.restore_memory_entry(entry_id)
            self.status.setText(t("已恢复", "Restored"))
        except Exception as exc:  # noqa: BLE001
            self.status.setText(f"{type(exc).__name__}: {exc}")
        self._reload_entries()

    def _hard_delete(self) -> None:
        if not self._entry_id:
            return
        first = QMessageBox.warning(
            self, t("永久删除", "Permanent delete"),
            t("永久删除后不可恢复。确认继续？", "This cannot be undone. Continue?"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if first != QMessageBox.StandardButton.Yes:
            return
        second = QMessageBox.question(
            self, t("再次确认", "Confirm again"),
            t("再次确认：该条目将从数据库中永久删除。", "Confirm: the entry will be permanently removed."),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if second != QMessageBox.StandardButton.Yes:
            return
        _spawn(self._hard_delete_async(self._entry_id))

    async def _hard_delete_async(self, entry_id: str) -> None:
        try:
            await self.service.delete_memory_entry(entry_id, hard=True)
            self.status.setText(t("已永久删除", "Permanently deleted"))
        except Exception as exc:  # noqa: BLE001
            self.status.setText(f"{type(exc).__name__}: {exc}")
        self._reload_entries()


# ---------------------------------------------------------------------------
# grants panel
# ---------------------------------------------------------------------------


class GrantsPanel(QWidget):
    def __init__(self, service: AppService, parent=None):
        super().__init__(parent)
        self.service = service
        connect_theme(self, self.refresh)
        self._build()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 10, 18, 14)
        root.setSpacing(10)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        self.session_filter = QComboBox()
        self.session_filter.addItem(t("全部会话", "All sessions"), None)
        for sess in self.service.list_sessions():
            self.session_filter.addItem(f"{sess.name} · {sess.id[:8]}", sess.id)
        self.session_filter.currentIndexChanged.connect(self.refresh)
        toolbar.addWidget(self.session_filter)

        self.space_filter = QComboBox()
        self.space_filter.addItem(t("全部空间", "All spaces"), None)
        for space in self.service.list_memory_spaces():
            self.space_filter.addItem(f"{_space_label(self.service, space)} · {space['kind']}", space["id"])
        self.space_filter.currentIndexChanged.connect(self.refresh)
        toolbar.addWidget(self.space_filter)

        self.include_revoked = QCheckBox(t("含已撤销 / 历史", "Include revoked / history"))
        self.include_revoked.stateChanged.connect(self.refresh)
        toolbar.addWidget(self.include_revoked)
        toolbar.addStretch(1)

        self.new_btn = QPushButton(t("新建授权…", "New grant…"))
        self.new_btn.setObjectName("Primary")
        self.new_btn.clicked.connect(self._new_grant)
        toolbar.addWidget(self.new_btn)
        self.prune_btn = QPushButton(t("清理过期授权", "Prune expired"))
        self.prune_btn.clicked.connect(self._prune)
        toolbar.addWidget(self.prune_btn)
        root.addLayout(toolbar)

        body = QHBoxLayout()
        body.setSpacing(10)
        mid = Card()
        ml = QVBoxLayout(mid)
        ml.setContentsMargins(10, 10, 10, 10)
        ml.addWidget(SectionLabel(t("授权列表", "Grants")))
        self.list = QListWidget()
        _style_list(self.list)
        self.list.currentItemChanged.connect(self._grant_changed)
        ml.addWidget(self.list, 1)
        body.addWidget(mid, 2)

        right = Card(raised=True)
        rl = QVBoxLayout(right)
        rl.setContentsMargins(12, 11, 12, 11)
        rl.setSpacing(6)
        rl.addWidget(SectionLabel(t("授权详情", "Grant detail")))
        self.detail = QLabel(t("选择授权", "Select a grant"))
        self.detail.setWordWrap(True)
        self.detail.setStyleSheet(f"color:{colors()['text_2']};font-size:9.5px;line-height:1.6;")
        rl.addWidget(self.detail, 1)
        actions = QHBoxLayout()
        self.revoke_btn = QPushButton(t("撤销", "Revoke"))
        self.revoke_btn.setObjectName("Danger")
        self.revoke_btn.clicked.connect(self._revoke)
        actions.addWidget(self.revoke_btn)
        rl.addLayout(actions)
        self.status = QLabel("")
        self.status.setObjectName("Muted")
        rl.addWidget(self.status)
        body.addWidget(right, 1)
        root.addLayout(body, 1)

    def refresh(self) -> None:
        _style_list(self.list)
        session_id = self.session_filter.currentData()
        space_id = self.space_filter.currentData()
        include = self.include_revoked.isChecked()
        try:
            grants = self.service.list_memory_grants(
                session_id=session_id, space_id=space_id, include_revoked=include,
            )
        except Exception as exc:  # noqa: BLE001
            self.status.setText(f"{type(exc).__name__}: {exc}")
            return
        self.list.clear()
        if not grants:
            hint = QListWidgetItem(t("暂无授权。", "No grants."))
            hint.setFlags(Qt.ItemFlag.NoItemFlags)
            self.list.addItem(hint)
            self.detail.setText(t("选择授权", "Select a grant"))
            self.revoke_btn.setEnabled(False)
            return
        for grant in grants:
            status = self._grant_status(grant)
            item = QListWidgetItem(
                f"{_session_name(self.service, grant['session_id'])} · {grant['permission']} · "
                f"{grant['mode']} · {status}"
            )
            item.setData(Qt.ItemDataRole.UserRole, grant)
            self.list.addItem(item)
        self.list.setCurrentRow(0)

    @staticmethod
    def _grant_status(grant: dict[str, Any]) -> str:
        if grant.get("revoked_at"):
            return t("已撤销", "revoked")
        if grant.get("consumed_at"):
            return t("已消费", "consumed")
        if grant.get("expires_at"):
            return t("限时", "timed")
        return t("有效", "active")

    def _current_grant(self) -> dict[str, Any] | None:
        item = self.list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _grant_changed(self, current, _previous) -> None:
        grant = self._current_grant()
        if grant is not None:
            self._show_detail(grant)

    def _show_detail(self, grant: dict[str, Any]) -> None:
        space = self.service.get_memory_space(grant["space_id"])
        self.detail.setText(
            f"{t('会话', 'Session')}: {_session_name(self.service, grant['session_id'])}\n"
            f"{t('空间', 'Space')}: {_space_label(self.service, space) if space else grant['space_id'][:8]}\n"
            f"{t('权限', 'Permission')}: {grant['permission']}\n"
            f"{t('模式', 'Mode')}: {grant['mode']}\n"
            f"{t('创建', 'Created')}: {_fmt_full(grant.get('created_at'))}\n"
            f"{t('过期', 'Expires')}: {_fmt_full(grant.get('expires_at'))}\n"
            f"{t('撤销', 'Revoked')}: {_fmt_full(grant.get('revoked_at'))}\n"
            f"{t('原因', 'Reason')}: {grant.get('reason') or '—'}\n"
            f"{t('授予方', 'Granted by')}: {grant.get('granted_by') or '—'}"
        )
        self.revoke_btn.setEnabled(not grant.get("revoked_at"))

    def _new_grant(self) -> None:
        dialog = GrantDialog(self.service, self)
        if not dialog.exec():
            return
        values = dialog.values()
        try:
            self.service.grant_memory_access(
                values["session_id"], values["space_id"], values["permission"], values["mode"],
                ttl_seconds=values["ttl_seconds"], reason=values["reason"],
            )
            self.status.setText(t("授权已创建", "Grant created"))
        except Exception as exc:  # noqa: BLE001
            self.status.setText(f"{type(exc).__name__}: {exc}")
        self.refresh()

    def _revoke(self) -> None:
        grant = self._current_grant()
        if grant is None:
            return
        if QMessageBox.question(
            self, t("撤销授权", "Revoke grant"),
            t("确认撤销该授权？", "Revoke this grant?"),
        ) != QMessageBox.StandardButton.Yes:
            return
        try:
            count = self.service.revoke_memory_access(grant_id=grant["id"])
            self.status.setText(t(f"已撤销 {count} 条授权", f"Revoked {count} grant(s)"))
        except Exception as exc:  # noqa: BLE001
            self.status.setText(f"{type(exc).__name__}: {exc}")
        self.refresh()

    def _prune(self) -> None:
        try:
            count = self.service.prune_expired_memory_grants()
            self.status.setText(t(f"清理过期授权 {count} 条", f"Pruned {count} expired grant(s)"))
        except Exception as exc:  # noqa: BLE001
            self.status.setText(f"{type(exc).__name__}: {exc}")
        self.refresh()


# ---------------------------------------------------------------------------
# audit panel
# ---------------------------------------------------------------------------


class AuditPanel(QWidget):
    ACTIONS = ["inject", "read", "write", "grant", "revoke", "denied", "inherit", "migrate", "delete"]

    def __init__(self, service: AppService, parent=None):
        super().__init__(parent)
        self.service = service
        connect_theme(self, self.refresh)
        self._build()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 10, 18, 14)
        root.setSpacing(10)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        self.action_filter = QComboBox()
        self.action_filter.addItem(t("全部动作", "All actions"), None)
        for action in self.ACTIONS:
            self.action_filter.addItem(action, action)
        self.action_filter.currentIndexChanged.connect(self.refresh)
        toolbar.addWidget(self.action_filter)

        self.session_filter = QComboBox()
        self.session_filter.addItem(t("全部会话", "All sessions"), None)
        for sess in self.service.list_sessions():
            self.session_filter.addItem(f"{sess.name} · {sess.id[:8]}", sess.id)
        self.session_filter.currentIndexChanged.connect(self.refresh)
        toolbar.addWidget(self.session_filter)

        self.space_filter = QComboBox()
        self.space_filter.addItem(t("全部空间", "All spaces"), None)
        for space in self.service.list_memory_spaces():
            self.space_filter.addItem(f"{_space_label(self.service, space)} · {space['kind']}", space["id"])
        self.space_filter.currentIndexChanged.connect(self.refresh)
        toolbar.addWidget(self.space_filter)
        toolbar.addStretch(1)
        refresh = IconButton("refresh", 30, t("刷新", "Refresh"))
        refresh.clicked.connect(self.refresh)
        toolbar.addWidget(refresh)
        root.addLayout(toolbar)

        body = QHBoxLayout()
        body.setSpacing(10)
        mid = Card()
        ml = QVBoxLayout(mid)
        ml.setContentsMargins(10, 10, 10, 10)
        ml.addWidget(SectionLabel(t("访问审计", "Access audit")))
        self.list = QListWidget()
        _style_list(self.list)
        self.list.currentItemChanged.connect(self._entry_changed)
        ml.addWidget(self.list, 1)
        body.addWidget(mid, 2)

        right = Card(raised=True)
        rl = QVBoxLayout(right)
        rl.setContentsMargins(12, 11, 12, 11)
        rl.addWidget(SectionLabel(t("审计详情", "Audit detail")))
        self.detail = QLabel(t("选择记录", "Select a record"))
        self.detail.setWordWrap(True)
        self.detail.setStyleSheet(f"color:{colors()['text_2']};font-size:9.5px;line-height:1.6;")
        rl.addWidget(self.detail, 1)
        body.addWidget(right, 1)
        root.addLayout(body, 1)

    def refresh(self) -> None:
        _style_list(self.list)
        action = self.action_filter.currentData()
        session_id = self.session_filter.currentData()
        space_id = self.space_filter.currentData()
        try:
            logs = self.service.list_memory_access_log(
                session_id=session_id, space_id=space_id, action=action, limit=200,
            )
        except Exception as exc:  # noqa: BLE001
            self.list.clear()
            hint = QListWidgetItem(f"{type(exc).__name__}: {exc}")
            hint.setFlags(Qt.ItemFlag.NoItemFlags)
            self.list.addItem(hint)
            return
        self.list.clear()
        if not logs:
            hint = QListWidgetItem(t("暂无审计记录。", "No audit records."))
            hint.setFlags(Qt.ItemFlag.NoItemFlags)
            self.list.addItem(hint)
            self.detail.setText(t("选择记录", "Select a record"))
            return
        for log in logs:
            tone = "error" if log["action"] == "denied" else "idle"
            item = QListWidgetItem(
                f"{_fmt_full(log.get('at'))} · {log['action']} · "
                f"{_session_name(self.service, log.get('session_id'))}"
            )
            item.setData(Qt.ItemDataRole.UserRole, log)
            self.list.addItem(item)
        self.list.setCurrentRow(0)

    def _current_log(self) -> dict[str, Any] | None:
        item = self.list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.refresh()

    def _entry_changed(self, current, _previous) -> None:
        if current is None:
            return
        log = current.data(Qt.ItemDataRole.UserRole)
        if not log:
            return
        space = self.service.get_memory_space(log.get("space_id"))
        reason = log.get("reason") or "—"
        self.detail.setText(
            f"{t('时间', 'Time')}: {_fmt_full(log.get('at'))}\n"
            f"{t('动作', 'Action')}: {log['action']}\n"
            f"{t('会话', 'Session')}: {_session_name(self.service, log.get('session_id'))}\n"
            f"{t('空间', 'Space')}: {_space_label(self.service, space) if space else (log.get('space_id') or '—')}\n"
            f"{t('条目', 'Entry')}: {str(log.get('entry_id') or '—')[:10]}\n"
            f"{t('来源', 'Source')}: {log.get('source') or '—'}\n"
            f"{t('原因 / 拒绝说明', 'Reason / denial')}: {reason}"
        )


# ---------------------------------------------------------------------------
# settings section (embedded in SettingsPage / SettingsDialog)
# ---------------------------------------------------------------------------


class MemorySettingsSection(QWidget):
    """设置页「记忆与权限」分区：自动记录、授权入口、存储档位与边界说明。"""

    def __init__(self, service: AppService, parent=None):
        super().__init__(parent)
        self.service = service
        self._build()
        self.refresh()

    def _build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(9)

        self.auto_record = ToggleRow(
            "brain", t("自动记录记忆", "Auto-record memory"),
            t("运行轮次结束后自动写入会话空间", "Write session space after each turn"),
            checked=True,
        )
        self.auto_record.switch.toggled.connect(self._toggle_auto_record)
        layout.addWidget(self.auto_record)

        actions = QHBoxLayout()
        self.grants_btn = QPushButton(t("授权管理…", "Manage grants…"))
        self.grants_btn.clicked.connect(self._open_grants)
        self.audit_btn = QPushButton(t("访问日志", "Access audit"))
        self.audit_btn.clicked.connect(self._open_audit)
        actions.addWidget(self.grants_btn)
        actions.addWidget(self.audit_btn)
        actions.addStretch(1)
        layout.addLayout(actions)

        storage_card = Card()
        sl = QVBoxLayout(storage_card)
        sl.setContentsMargins(12, 10, 12, 10)
        sl.setSpacing(7)
        sl.addWidget(SectionLabel(t("存储设置", "Storage")))

        self.storage_local = QPushButton(t("本地 SQLite（已实现）", "Local SQLite (implemented)"))
        self.storage_local.setEnabled(True)
        self.storage_local.setObjectName("Ghost")
        sl.addWidget(self.storage_local)

        self.storage_cloud = QPushButton(t("云端同步（未实现）", "Cloud sync (not implemented)"))
        self.storage_cloud.setEnabled(False)
        sl.addWidget(self.storage_cloud)

        self.storage_hybrid = QPushButton(t("混合存储（未实现）", "Hybrid storage (not implemented)"))
        self.storage_hybrid.setEnabled(False)
        sl.addWidget(self.storage_hybrid)
        layout.addWidget(storage_card)

        note = QLabel(
            t(
                "记忆设置与授权只能由人工在本界面修改；这些 API 不在 Agent 工具注册表内，Agent 无法自行授予、撤销或迁移记忆。",
                "Memory settings and grants are changed only here by a human. These APIs are not registered as Agent tools; the Agent cannot grant, revoke or migrate its own memory.",
            )
        )
        note.setWordWrap(True)
        note.setObjectName("Muted")
        layout.addWidget(note)

    def refresh(self) -> None:
        try:
            settings = self.service.memory_settings()
            self.auto_record.setChecked(bool(settings.get("auto_record", True)))
        except Exception:  # noqa: BLE001
            pass

    def _toggle_auto_record(self, checked: bool) -> None:
        try:
            self.service.update_memory_settings(auto_record=checked)
        except Exception:  # noqa: BLE001
            self.auto_record.setChecked(not checked)

    def _open_grants(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle(t("授权管理", "Grant management"))
        dialog.resize(640, 480)
        dl = QVBoxLayout(dialog)
        dl.addWidget(GrantsPanel(self.service, dialog))
        dialog.exec()
        self.refresh()

    def _open_audit(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle(t("访问日志", "Access audit"))
        dialog.resize(640, 480)
        dl = QVBoxLayout(dialog)
        dl.addWidget(AuditPanel(self.service, dialog))
        dialog.exec()


# ---------------------------------------------------------------------------
# page: six tabs
# ---------------------------------------------------------------------------


class MemoryCenterPage(QWidget):
    """记忆中心：会话 / 项目 / 工作组 / 归档 / 授权 / 审计六区。"""

    def __init__(self, service: AppService, parent=None):
        super().__init__(parent)
        self.service = service
        self._build()
        connect_theme(self, self.refresh)

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        head = QWidget()
        hl = QVBoxLayout(head)
        hl.setContentsMargins(22, 14, 18, 8)
        hl.setSpacing(2)
        title = QLabel(t("记忆中心", "Memory Center"))
        title.setStyleSheet("font-size:20px;font-weight:700;letter-spacing:-.4px;")
        subtitle = QLabel(t("会话 / 项目 / 工作组记忆、归档、授权与访问审计", "Session / project / workgroup memory, archive, grants and audit"))
        subtitle.setStyleSheet(f"color:{colors()['text_3']};font-size:10px;")
        hl.addWidget(title)
        hl.addWidget(subtitle)
        root.addWidget(head)

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)

        self.session_panel = SpaceBrowser(self.service, "session")
        self.project_panel = SpaceBrowser(self.service, "project", allow_batch=True)
        self.workgroup_panel = SpaceBrowser(self.service, "workgroup", show_members=True, allow_batch=True)
        self.archive_panel = ArchivePanel(self.service)
        self.grants_panel = GrantsPanel(self.service)
        self.audit_panel = AuditPanel(self.service)

        self.tabs.addTab(self.session_panel, t("会话记忆", "Session"))
        self.tabs.addTab(self.project_panel, t("项目记忆", "Project"))
        self.tabs.addTab(self.workgroup_panel, t("工作组记忆", "Workgroup"))
        self.tabs.addTab(self.archive_panel, t("归档", "Archive"))
        self.tabs.addTab(self.grants_panel, t("授权管理", "Grants"))
        self.tabs.addTab(self.audit_panel, t("访问审计", "Audit"))

        self.tabs.currentChanged.connect(self._tab_changed)
        root.addWidget(self.tabs, 1)

    def _tab_changed(self, index: int) -> None:
        panels = [
            self.session_panel, self.project_panel, self.workgroup_panel,
            self.archive_panel, self.grants_panel, self.audit_panel,
        ]
        if 0 <= index < len(panels):
            panels[index].refresh()

    def refresh(self) -> None:
        for panel in (
            self.session_panel, self.project_panel, self.workgroup_panel,
            self.archive_panel, self.grants_panel, self.audit_panel,
        ):
            panel.refresh()

    def on_event(self, kind: str, _session_id: str | None = None) -> None:
        """Refresh lazily on session / memory-related events; no full rebuild."""
        if kind in ("session_created", "session_deleted") or kind.startswith("memory"):
            self._tab_changed(self.tabs.currentIndex())
