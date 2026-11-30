from __future__ import annotations

from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

# One restrained commercial theme: neutral surfaces, one blue accent, clear
# hierarchy. Keep it as QSS instead of per-widget styles so dialogs and future
# windows stay visually consistent without a design-system rewrite.
COLORS = {
    "bg": "#f5f6f8",
    "surface": "#ffffff",
    "surface_alt": "#fafbfc",
    "border": "#e3e6ea",
    "text": "#1f2328",
    "muted": "#667085",
    "accent": "#2563eb",
    "accent_soft": "#eaf1ff",
    "danger": "#b42318",
}

STYLESHEET = f"""
QWidget {{
    color: {COLORS["text"]};
    font-family: "Segoe UI Variable", "Segoe UI", "Microsoft YaHei UI";
    font-size: 13px;
}}
QMainWindow, QDialog {{ background: {COLORS["bg"]}; }}
QToolBar {{
    background: {COLORS["surface"]};
    border: none;
    border-bottom: 1px solid {COLORS["border"]};
    spacing: 4px;
    padding: 6px 10px;
}}
QToolBar QToolButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 7px;
    padding: 6px 10px;
    color: {COLORS["text"]};
}}
QToolBar QToolButton:hover {{ background: {COLORS["accent_soft"]}; color: {COLORS["accent"]}; }}
QToolBar QToolButton:pressed {{ background: #dbe7ff; }}
QStatusBar {{
    background: {COLORS["surface"]};
    border-top: 1px solid {COLORS["border"]};
    color: {COLORS["muted"]};
}}
QStatusBar::item {{ border: none; }}
QWidget#sidebar {{
    background: {COLORS["surface_alt"]};
    border-right: 1px solid {COLORS["border"]};
}}
QLabel#brand {{ font-size: 18px; font-weight: 700; color: {COLORS["text"]}; }}
QLabel#subtitle {{ color: {COLORS["muted"]}; font-size: 12px; }}
QLabel#sidebarFooter {{ color: {COLORS["muted"]}; font-size: 11px; }}
QLabel#sectionTitle {{ color: {COLORS["muted"]}; font-size: 12px; font-weight: 600; }}
QLabel#sessionHeader {{
    background: {COLORS["surface"]};
    border: 1px solid {COLORS["border"]};
    border-radius: 10px;
    padding: 10px 12px;
    font-size: 14px;
    font-weight: 600;
}}
QLabel#subtle {{ color: {COLORS["muted"]}; }}
QLabel#taskCard {{
    background: {COLORS["surface_alt"]};
    border: 1px solid {COLORS["border"]};
    border-radius: 8px;
    padding: 8px 10px;
}}
QLineEdit, QPlainTextEdit, QTextBrowser, QTableWidget, QListWidget, QComboBox, QDoubleSpinBox {{
    background: {COLORS["surface"]};
    border: 1px solid {COLORS["border"]};
    border-radius: 8px;
    selection-background-color: {COLORS["accent_soft"]};
    selection-color: {COLORS["text"]};
}}
QLineEdit {{ padding: 6px 9px; }}
QPlainTextEdit {{ padding: 6px; }}
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QDoubleSpinBox:focus {{
    border: 1px solid {COLORS["accent"]};
}}
QListWidget {{ background: transparent; border: none; padding: 2px; }}
QListWidget::item {{
    padding: 8px 10px;
    border-radius: 8px;
    margin: 2px 0;
    color: {COLORS["text"]};
}}
QListWidget::item:hover {{ background: #eef2f7; }}
QListWidget::item:selected {{ background: {COLORS["accent_soft"]}; color: {COLORS["accent"]}; }}
QTextBrowser {{ padding: 8px; }}
QTableWidget {{
    gridline-color: #eef0f3;
    alternate-background-color: {COLORS["surface_alt"]};
    border-radius: 8px;
}}
QHeaderView::section {{
    background: {COLORS["surface_alt"]};
    border: none;
    border-bottom: 1px solid {COLORS["border"]};
    padding: 6px 8px;
    font-weight: 600;
    color: {COLORS["muted"]};
}}
QTableCornerButton::section {{ background: {COLORS["surface_alt"]}; border: none; }}
QPushButton {{
    background: {COLORS["surface"]};
    border: 1px solid {COLORS["border"]};
    border-radius: 7px;
    padding: 6px 13px;
}}
QPushButton:hover {{ background: #f0f3f7; }}
QPushButton:pressed {{ background: #e6eaf0; }}
QPushButton:disabled {{ color: #a0a7b2; background: {COLORS["surface_alt"]}; }}
QPushButton#primary {{
    background: {COLORS["accent"]};
    border-color: {COLORS["accent"]};
    color: white;
    font-weight: 600;
}}
QPushButton#primary:hover {{ background: #1d4ed8; }}
QPushButton#danger {{ color: {COLORS["danger"]}; }}
QSplitter::handle {{ background: {COLORS["border"]}; }}
QSplitter::handle:horizontal {{ width: 1px; }}
QSplitter::handle:vertical {{ height: 1px; }}
QTabWidget::pane {{ border: 1px solid {COLORS["border"]}; border-radius: 8px; background: {COLORS["surface"]}; }}
QTabBar::tab {{
    background: transparent;
    color: {COLORS["muted"]};
    padding: 7px 14px;
    border-bottom: 2px solid transparent;
}}
QTabBar::tab:selected {{ color: {COLORS["accent"]}; border-bottom: 2px solid {COLORS["accent"]}; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #c9d0d8; border-radius: 4px; min-height: 28px; }}
QScrollBar::handle:vertical:hover {{ background: #aeb7c2; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QToolTip {{
    background: #1f2328;
    color: white;
    border: none;
    padding: 5px 7px;
}}
"""


def install_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    font = QFont("Segoe UI Variable", 10)
    font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    app.setFont(font)
    app.setStyleSheet(STYLESHEET)
