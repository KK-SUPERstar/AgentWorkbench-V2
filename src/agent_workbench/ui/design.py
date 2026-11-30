from __future__ import annotations

from string import Template

from PySide6.QtCore import QObject, QSettings, Qt, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication
from PySide6.QtWidgets import QApplication

# Graphite Workbench tokens. Dark is the product default; light and system are
# first-class modes (the user asked for all three).
DARK = {
    "canvas": "#0B0D10",
    "surface": "#111419",
    "surface_2": "#151920",
    "surface_3": "#1A1F27",
    "surface_4": "#202630",
    "line": "#252B35",
    "line_soft": "#1C2129",
    "text": "#EDF0F4",
    "text_2": "#A9B2BF",
    "text_3": "#7C8797",
    "lime": "#C8F26B",
    "lime_soft": "rgba(200,242,107,0.11)",
    "blue": "#7FA6FF",
    "blue_soft": "rgba(127,166,255,0.12)",
    "purple": "#C7A6FF",
    "purple_soft": "rgba(199,166,255,0.12)",
    "red": "#FF7B72",
    "red_soft": "rgba(255,123,114,0.12)",
    "amber": "#F3C56B",
    "amber_soft": "rgba(243,197,107,0.12)",
    "green": "#78E0A5",
    "green_soft": "rgba(120,224,165,0.12)",
    "tool_bg": "#0E1116",
    "tool_head": "#0B0E12",
    "node_bg": "#111419",
    "node_border": "#2A313C",
    "edge": "#39414D",
    "shadow": "rgba(0,0,0,0.45)",
    "primary_bg": "#C8F26B",
    "primary_fg": "#0B0D10",
    "primary_hover": "#D8FA8E",
    "selection_bg": "rgba(200,242,107,0.11)",
}

LIGHT = {
    "canvas": "#F6F7F9",
    "surface": "#FFFFFF",
    "surface_2": "#F1F3F6",
    "surface_3": "#E9EDF2",
    "surface_4": "#E1E6EC",
    "line": "#D8DEE6",
    "line_soft": "#E8ECF1",
    "text": "#15181D",
    "text_2": "#4E5866",
    "text_3": "#7A8494",
    "lime": "#5C8A00",
    "lime_soft": "rgba(92,138,0,0.12)",
    "blue": "#2F5FD0",
    "blue_soft": "rgba(47,95,208,0.09)",
    "purple": "#6B45C9",
    "purple_soft": "rgba(107,69,201,0.09)",
    "red": "#C02B22",
    "red_soft": "rgba(192,43,34,0.08)",
    "amber": "#946200",
    "amber_soft": "rgba(148,98,0,0.09)",
    "green": "#1F7A4C",
    "green_soft": "rgba(31,122,76,0.09)",
    "tool_bg": "#FAFBFC",
    "tool_head": "#F4F6F8",
    "node_bg": "#FFFFFF",
    "node_border": "#D8DEE6",
    "edge": "#B9C2CE",
    "shadow": "rgba(20,30,45,0.16)",
    "primary_bg": "#15181D",
    "primary_fg": "#FFFFFF",
    "primary_hover": "#2A2F37",
    "selection_bg": "rgba(120,180,0,0.12)",
}

QSS = Template(
    """
QWidget {
    color: $text;
    font-family: "Segoe UI Variable Text", "Segoe UI", "Microsoft YaHei UI", "PingFang SC";
    font-size: 13px;
}
QMainWindow, QDialog, QWidget#AppRoot { background: $canvas; }
QWidget#Rail { background: $canvas; border-right: 1px solid $line_soft; }
QWidget#Sidebar { background: $surface; border-right: 1px solid $line_soft; }
QWidget#TopBar { background: $canvas; border-bottom: 1px solid $line_soft; }
QWidget#Inspector { background: $surface; border-left: 1px solid $line_soft; }
QWidget#Card, QFrame#Card {
    background: $surface_2;
    border: 1px solid $line_soft;
    border-radius: 10px;
}
QWidget#RaisedCard {
    background: $surface_3;
    border: 1px solid $line;
    border-radius: 10px;
}
QLabel { background: transparent; }
QLabel#Brand { font-size: 17px; font-weight: 700; letter-spacing: -0.3px; }
QLabel#PageTitle { font-size: 28px; font-weight: 700; letter-spacing: -0.8px; }
QLabel#PageSub { color: $text_3; font-size: 11.5px; }
QLabel#Section {
    color: $text_3;
    font-size: 9.5px;
    font-weight: 700;
    letter-spacing: 1.1px;
}
QLabel#Muted { color: $text_3; }
QLabel#Secondary { color: $text_2; }
QLabel#Error { color: $red; font-size: 10.5px; }
QPushButton {
    background: $surface_2;
    color: $text;
    border: 1px solid $line;
    border-radius: 6px;
    padding: 6px 12px;
    min-height: 20px;
}
QPushButton:hover { background: $surface_3; }
QPushButton:pressed { background: $surface_4; }
QPushButton:disabled { color: $text_3; background: $surface_2; border-color: $line_soft; }
QPushButton#Primary {
    background: $primary_bg;
    color: $primary_fg;
    border-color: $primary_bg;
    font-weight: 650;
}
QPushButton#Primary:hover { background: $primary_hover; }
QPushButton#Primary:disabled { background: $surface_3; color: $text_3; border-color: $line; }
QPushButton#Danger { color: $red; border-color: $red; background: $red_soft; }
QPushButton#Ghost { background: transparent; border-color: transparent; color: $text_2; }
QPushButton#Ghost:hover { background: $surface_3; color: $text; }
QPushButton#Icon { padding: 4px; border-radius: 6px; background: transparent; border-color: transparent; }
QPushButton#Icon:hover { background: $surface_3; }
QPushButton#RailButton {
    background: transparent;
    border: none;
    border-radius: 9px;
    padding: 0;
    min-width: 38px;
    max-width: 38px;
    min-height: 38px;
    max-height: 38px;
}
QPushButton#RailButton:hover { background: $surface_2; }
QPushButton#RailButton:checked { background: $selection_bg; }
QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background: $surface_2;
    color: $text;
    border: 1px solid $line;
    border-radius: 6px;
    padding: 6px 9px;
    selection-background-color: $selection_bg;
    selection-color: $text;
}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {
    border: 1px solid $lime;
}
QLineEdit::placeholder, QPlainTextEdit::placeholder { color: $text_3; }
QComboBox::drop-down { border: none; width: 22px; }
QComboBox QAbstractItemView {
    background: $surface_2;
    color: $text;
    border: 1px solid $line;
    selection-background-color: $surface_4;
    outline: none;
}
QListWidget { background: transparent; border: none; outline: none; }
QListWidget::item { border: none; padding: 0; }
QListWidget::item:selected { background: transparent; }
QScrollArea { background: transparent; border: none; }
QScrollArea > QWidget > QWidget { background: transparent; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: $surface_4; border-radius: 4px; min-height: 28px; }
QScrollBar::handle:vertical:hover { background: $text_3; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle:horizontal { background: $surface_4; border-radius: 4px; min-width: 28px; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QSplitter::handle { background: $line_soft; }
QSplitter::handle:horizontal { width: 1px; }
QTabWidget::pane { border: 1px solid $line; border-radius: 8px; background: $surface; }
QTabBar::tab {
    background: transparent;
    color: $text_3;
    padding: 7px 14px;
    border-bottom: 2px solid transparent;
}
QTabBar::tab:selected { color: $text; border-bottom: 2px solid $lime; }
QTableWidget, QTableView {
    background: $surface;
    alternate-background-color: $surface_2;
    gridline-color: $line_soft;
    border: 1px solid $line;
    border-radius: 8px;
    selection-background-color: $surface_3;
    selection-color: $text;
}
QHeaderView::section {
    background: $surface_2;
    color: $text_3;
    border: none;
    border-bottom: 1px solid $line;
    padding: 6px 8px;
    font-size: 11px;
    font-weight: 600;
}
QTableCornerButton::section { background: $surface_2; border: none; }
QCheckBox::indicator {
    width: 15px; height: 15px;
    border: 1px solid $line;
    border-radius: 4px;
    background: $surface_2;
}
QCheckBox::indicator:checked { background: $lime; border-color: $lime; }
QProgressBar {
    background: $line_soft;
    border: none;
    border-radius: 3px;
    height: 4px;
    text-align: center;
}
QProgressBar::chunk { background: $lime; border-radius: 3px; }
QToolTip {
    background: $surface_4;
    color: $text;
    border: 1px solid $line;
    padding: 5px 7px;
    border-radius: 5px;
}
QMenu {
    background: $surface_2;
    color: $text;
    border: 1px solid $line;
    padding: 5px;
}
QMenu::item { padding: 6px 22px 6px 10px; border-radius: 5px; }
QMenu::item:selected { background: $surface_4; }
QMenu::separator { height: 1px; background: $line; margin: 5px 8px; }
QStatusBar { background: $canvas; color: $text_3; border-top: 1px solid $line_soft; }
QStatusBar::item { border: none; }
"""
)


class ThemeBus(QObject):
    changed = Signal(str)


theme_bus = ThemeBus()


class ThemeManager:
    _instance: "ThemeManager | None" = None

    def __init__(self) -> None:
        self.settings = QSettings("AgentWorkbench", "AgentWorkbench")
        self.mode = str(self.settings.value("ui/theme", "system") or "system")

    @classmethod
    def instance(cls) -> "ThemeManager":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def resolved_mode(self) -> str:
        if self.mode in ("dark", "light"):
            return self.mode
        try:
            scheme = QGuiApplication.styleHints().colorScheme()
            if scheme == Qt.ColorScheme.Light:
                return "light"
        except Exception:
            pass
        return "dark"

    def colors(self) -> dict[str, str]:
        return LIGHT if self.resolved_mode() == "light" else DARK

    def set_mode(self, mode: str) -> None:
        if mode not in ("system", "dark", "light"):
            return
        self.mode = mode
        self.settings.setValue("ui/theme", mode)
        self.apply()
        theme_bus.changed.emit(self.resolved_mode())

    def apply(self) -> None:
        app = QApplication.instance()
        if app is None:
            return
        colors = self.colors()
        app.setStyleSheet(QSS.substitute(**colors))
        app.setProperty("aw_theme", self.resolved_mode())
        palette = app.palette()
        palette.setColor(palette.ColorRole.Window, QColor(colors["canvas"]))
        palette.setColor(palette.ColorRole.Base, QColor(colors["surface"]))
        palette.setColor(palette.ColorRole.AlternateBase, QColor(colors["surface_2"]))
        palette.setColor(palette.ColorRole.Text, QColor(colors["text"]))
        palette.setColor(palette.ColorRole.WindowText, QColor(colors["text"]))
        palette.setColor(palette.ColorRole.Button, QColor(colors["surface_2"]))
        palette.setColor(palette.ColorRole.ButtonText, QColor(colors["text"]))
        palette.setColor(palette.ColorRole.Highlight, QColor(colors["lime"]))
        palette.setColor(palette.ColorRole.HighlightedText, QColor(colors["primary_fg"]))
        app.setPalette(palette)


def install_theme(app: QApplication) -> ThemeManager:
    app.setStyle("Fusion")
    font = QFont("Segoe UI Variable Text")
    font.setPixelSize(13)
    font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    app.setFont(font)
    manager = ThemeManager.instance()
    manager.apply()
    return manager


def connect_theme(widget, callback) -> None:
    """Connect a widget to the global theme bus with a dead-object guard.

    The shell is rebuilt when the theme changes, so old widgets are deleted
    while their theme connections still exist. Qt would otherwise call the
    Python wrapper of a deleted C++ object and print a RuntimeError.
    """

    try:
        import shiboken6

        def alive() -> bool:
            return shiboken6.isValid(widget)

    except Exception:  # pragma: no cover - shiboken is always present in PySide6

        def alive() -> bool:
            return True

    def _safe(mode: str) -> None:
        if not alive():
            return
        try:
            try:
                callback(mode)
            except TypeError:
                callback()
        except RuntimeError:
            pass

    theme_bus.changed.connect(_safe)

    def _drop(*_args) -> None:
        try:
            theme_bus.changed.disconnect(_safe)
        except Exception:  # noqa: BLE001
            pass

    try:
        widget.destroyed.connect(_drop)
    except Exception:  # noqa: BLE001
        pass


def colors() -> dict[str, str]:
    return ThemeManager.instance().colors()


def color(name: str, fallback: str = "#FF00FF") -> QColor:
    return QColor(colors().get(name, fallback))


def px(value: int) -> int:
    return value
