"""Application-wide palettes and styles for the Linux Agent desktop UI."""

from __future__ import annotations

from typing import Final, Literal

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

ThemeName = Literal["light", "dark"]

TOKENS: Final[dict[str, dict[str, str]]] = {
    "light": {
        "bg": "#f3f4f8",
        "surf": "#ffffff",
        "surf2": "#eef0f6",
        "ink": "#10131c",
        "mute": "#667085",
        "line": "#e3e6ee",
        "acc": "#5457f5",
        "accb": "#ecedff",
        "ok": "#12805c",
        "okb": "#dff5ec",
        "warn": "#a15c07",
        "warnb": "#fff1d6",
        "err": "#c4281c",
        "errb": "#fde6e4",
    },
    "dark": {
        "bg": "#0e1015",
        "surf": "#171a22",
        "surf2": "#1f232e",
        "ink": "#eef0f6",
        "mute": "#98a1b3",
        "line": "#272c39",
        "acc": "#8b8dff",
        "accb": "#23264d",
        "ok": "#5ad6a4",
        "okb": "#12312a",
        "warn": "#f3bd5c",
        "warnb": "#3a2d12",
        "err": "#ff8b81",
        "errb": "#3d1b19",
    },
}


def apply_theme(application: QApplication, theme: str) -> ThemeName:
    """Set a complete Fusion palette and application-wide widget stylesheet."""
    mode: ThemeName = "dark" if theme.casefold() == "dark" else "light"
    application.setStyle("Fusion")
    colors = TOKENS[mode]
    palette = QPalette()

    palette.setColor(QPalette.ColorRole.Window, QColor(colors["bg"]))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(colors["ink"]))
    palette.setColor(QPalette.ColorRole.Base, QColor(colors["surf"]))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor(colors["surf2"]))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor(colors["surf"]))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor(colors["ink"]))
    palette.setColor(QPalette.ColorRole.Text, QColor(colors["ink"]))
    palette.setColor(QPalette.ColorRole.Button, QColor(colors["surf"]))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(colors["ink"]))
    palette.setColor(QPalette.ColorRole.BrightText, QColor(colors["err"]))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(colors["acc"]))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor(colors["surf"]))
    palette.setColor(QPalette.ColorRole.PlaceholderText, QColor(colors["mute"]))
    palette.setColor(
        QPalette.ColorGroup.Disabled,
        QPalette.ColorRole.WindowText,
        QColor(colors["mute"]),
    )
    palette.setColor(
        QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor(colors["mute"])
    )
    palette.setColor(
        QPalette.ColorGroup.Disabled,
        QPalette.ColorRole.ButtonText,
        QColor(colors["mute"]),
    )
    application.setPalette(palette)
    application.setStyleSheet(_stylesheet(colors))
    return mode


def _stylesheet(colors: dict[str, str]) -> str:
    c = colors
    return f"""
QMainWindow, QWidget, QStackedWidget {{
    background-color: {c["bg"]};
    color: {c["ink"]};
}}
QWidget#central, QWidget#page, QWidget#pageContent {{
    background-color: {c["bg"]};
    color: {c["ink"]};
}}
QWidget#sidebar, QFrame#surface {{
    background-color: {c["surf"]};
    color: {c["ink"]};
    border: 1px solid {c["line"]};
    border-radius: 14px;
}}
QLabel {{
    color: {c["ink"]};
    background-color: transparent;
}}
QLabel#pageTitle {{
    color: {c["ink"]};
    font-size: 24px;
    font-weight: 650;
}}
QLabel#brand {{
    color: {c["ink"]};
}}
QLabel#welcomeTitle {{
    color: {c["ink"]};
    font-size: 24px;
    font-weight: 650;
    padding-bottom: 4px;
}}
QLabel#muted {{
    color: {c["mute"]};
}}
QLabel#statusOk {{
    color: {c["ok"]};
    background-color: {c["okb"]};
    border-radius: 9px;
    padding: 5px 10px;
}}
QLabel#statusWarn {{
    color: {c["warn"]};
    background-color: {c["warnb"]};
    border-radius: 9px;
    padding: 5px 10px;
}}
QLabel#statusError {{
    color: {c["err"]};
    background-color: {c["errb"]};
    border-radius: 9px;
    padding: 5px 10px;
}}
QLabel#approvalStatus {{
    color: {c["mute"]};
    background-color: {c["surf2"]};
    border-radius: 9px;
    padding: 7px 9px;
}}
QPushButton {{
    color: {c["ink"]};
    background-color: {c["surf"]};
    border: 1px solid {c["line"]};
    border-radius: 10px;
    padding: 8px 12px;
}}
QPushButton:hover {{
    background-color: {c["surf2"]};
    border-color: {c["acc"]};
}}
QPushButton:pressed {{
    background-color: {c["accb"]};
}}
QPushButton:disabled {{
    color: {c["mute"]};
    background-color: {c["surf2"]};
    border-color: {c["line"]};
}}
QPushButton#navButton {{
    color: {c["mute"]};
    background-color: transparent;
    border: 0;
    text-align: left;
    padding: 11px 12px;
}}
QPushButton#navButton:hover {{
    color: {c["ink"]};
    background-color: {c["surf2"]};
}}
QPushButton#navButton[active="true"] {{
    color: {c["acc"]};
    background-color: {c["accb"]};
    font-weight: 600;
}}
QPushButton#primaryButton {{
    color: {c["surf"]};
    background-color: {c["acc"]};
    border-color: {c["acc"]};
    font-weight: 600;
}}
QPushButton#primaryButton:hover {{
    background-color: {c["acc"]};
    border-color: {c["acc"]};
}}
QPushButton#dangerButton {{
    color: {c["err"]};
}}
QPushButton#secondaryButton {{
    color: {c["ink"]};
}}
QPushButton#suggestionButton {{
    text-align: left;
    white-space: normal;
    padding: 12px 14px;
    min-height: 46px;
}}
QLineEdit, QPlainTextEdit, QTextBrowser, QComboBox, QListWidget,
QTableWidget, QTableView {{
    color: {c["ink"]};
    background-color: {c["surf"]};
    selection-color: {c["surf"]};
    selection-background-color: {c["acc"]};
    border: 1px solid {c["line"]};
    border-radius: 9px;
    padding: 8px;
}}
QPlainTextEdit, QTextBrowser {{
    background-color: {c["surf"]};
}}
QListWidget::item, QTableWidget::item {{
    color: {c["ink"]};
    background-color: {c["surf"]};
    padding: 5px;
}}
QListWidget::item:selected, QTableWidget::item:selected {{
    color: {c["surf"]};
    background-color: {c["acc"]};
}}
QHeaderView::section {{
    color: {c["ink"]};
    background-color: {c["surf2"]};
    border: 1px solid {c["line"]};
    padding: 6px;
}}
QComboBox QAbstractItemView {{
    color: {c["ink"]};
    background-color: {c["surf"]};
    selection-color: {c["surf"]};
    selection-background-color: {c["acc"]};
}}
QScrollArea {{
    background-color: {c["bg"]};
    border: 0;
}}
QScrollArea > QWidget > QWidget {{
    background-color: {c["bg"]};
}}
QScrollBar:vertical, QScrollBar:horizontal {{
    background-color: {c["bg"]};
    border: 0;
}}
QToolTip {{
    color: {c["ink"]};
    background-color: {c["surf"]};
    border: 1px solid {c["line"]};
}}
"""
