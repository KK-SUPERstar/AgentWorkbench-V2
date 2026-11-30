from __future__ import annotations

from PySide6.QtCore import QLocale, QSettings


def _detect() -> str:
    return "zh" if QLocale.system().name().lower().startswith("zh") else "en"


class _I18n:
    def __init__(self) -> None:
        self.settings = QSettings("AgentWorkbench", "AgentWorkbench")
        self.mode = str(self.settings.value("ui/language", "system") or "system")

    def language(self) -> str:
        if self.mode in ("zh", "en"):
            return self.mode
        return _detect()

    def set_language(self, mode: str) -> None:
        if mode not in ("system", "zh", "en"):
            return
        self.mode = mode
        self.settings.setValue("ui/language", mode)


_i18n = _I18n()


def language() -> str:
    return _i18n.language()


def set_language(mode: str) -> None:
    _i18n.set_language(mode)


def t(zh: str, en: str) -> str:
    return zh if language() == "zh" else en


def status_text(status: str) -> str:
    """Localized lifecycle status; unknown states fall back to the raw value."""
    mapping = {
        "idle": t("空闲", "Idle"),
        "running": t("运行中", "Running"),
        "tool": t("工具中", "Tool"),
        "queued": t("排队中", "Queued"),
        "paused": t("已暂停", "Paused"),
        "failed": t("失败", "Failed"),
        "completed": t("已完成", "Completed"),
        "cancelled": t("已取消", "Cancelled"),
        "archived": t("已归档", "Archived"),
        "starting": t("启动中", "Starting"),
        "waiting": t("等待中", "Waiting"),
        "unknown": t("状态未知", "Unknown"),
    }
    return mapping.get(str(status), str(status))


def tool_status_text(status: str) -> str:
    mapping = {
        "success": t("成功", "success"),
        "failed": t("失败", "failed"),
        "error": t("错误", "error"),
        "timeout": t("超时", "timeout"),
        "running": t("执行中", "running"),
    }
    return mapping.get(str(status), str(status))
