"""System light/dark theme tokens and stylesheets for QuickSnipp."""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QGuiApplication, QPalette
from PyQt6.QtWidgets import QApplication

# Shared accent works on both themes (calm IDE blue).
ACCENT = "#0e639c"
ACCENT_HOVER = "#1177bb"
RECORD = "#a1260d"

LIGHT = {
    "bg": "#f3f3f3",
    "panel": "#ffffff",
    "panel_alt": "#ebebeb",
    "border": "#d4d4d4",
    "border_strong": "#b8b8b8",
    "text": "#333333",
    "text_muted": "#6e6e6e",
    "hover": "#e8e8e8",
    "accent": ACCENT,
    "accent_hover": ACCENT_HOVER,
    "accent_soft": "#e8f2f8",
    "accent_on": "#ffffff",
    "record": RECORD,
    "record_soft": "#fde7e9",
    "scroll": "#c0c0c0",
    "swatch_ring": "#c0c0c0",
}

DARK = {
    "bg": "#1e1e1e",
    "panel": "#252526",
    "panel_alt": "#1e1e1e",
    "border": "#3c3c3c",
    "border_strong": "#555555",
    "text": "#cccccc",
    "text_muted": "#9d9d9d",
    "hover": "#2a2d2e",
    "accent": "#3c9fd8",
    "accent_hover": "#4db0e8",
    "accent_soft": "#1a3a4d",
    "accent_on": "#ffffff",
    "record": "#f14c4c",
    "record_soft": "#3f1d1d",
    "scroll": "#5a5a5a",
    "swatch_ring": "#666666",
}

_current: dict[str, str] = dict(LIGHT)


def current() -> dict[str, str]:
    return _current


def system_prefers_dark() -> bool:
    hints = QGuiApplication.styleHints()
    if hints is None:
        return False
    scheme = hints.colorScheme()
    if scheme == Qt.ColorScheme.Dark:
        return True
    if scheme == Qt.ColorScheme.Light:
        return False
    # Unknown: fall back to window luminance from the system palette.
    app = QGuiApplication.instance()
    if app is None:
        return False
    window = app.palette().color(QPalette.ColorRole.Window)
    return window.lightness() < 128


def tokens_for_system() -> dict[str, str]:
    return dict(DARK if system_prefers_dark() else LIGHT)


def build_app_qss(t: dict[str, str]) -> str:
    return f"""
QMainWindow, QDialog {{
    background: {t['bg']};
    color: {t['text']};
}}
QWidget {{
    font-size: 13px;
    font-family: "Segoe UI", "Ubuntu", "Noto Sans", sans-serif;
}}
QMenuBar {{
    background: {t['panel']};
    color: {t['text']};
    border-bottom: 1px solid {t['border']};
    padding: 2px 4px;
}}
QMenuBar::item {{
    padding: 4px 10px;
    border-radius: 3px;
}}
QMenuBar::item:selected {{
    background: {t['hover']};
}}
QToolBar {{
    background: {t['panel']};
    border: none;
    border-bottom: 1px solid {t['border']};
    padding: 4px;
    spacing: 4px;
}}
QToolButton, QPushButton {{
    background: {t['panel']};
    color: {t['text']};
    border: 1px solid {t['border']};
    border-radius: 3px;
    padding: 5px 10px;
}}
QToolButton:hover, QPushButton:hover {{
    background: {t['hover']};
    border-color: {t['border_strong']};
}}
QToolButton:pressed, QPushButton:pressed {{
    background: {t['panel_alt']};
}}
QToolButton:checked {{
    background: {t['accent_soft']};
    color: {t['accent']};
    border-color: {t['accent']};
    font-weight: 600;
}}
QScrollArea {{
    background: {t['panel_alt']};
    border: none;
}}
QStatusBar {{
    background: {t['panel']};
    color: {t['text_muted']};
    border-top: 1px solid {t['border']};
}}
QMenu {{
    background: {t['panel']};
    color: {t['text']};
    border: 1px solid {t['border']};
    padding: 4px;
}}
QMenu::item {{
    padding: 6px 24px;
    border-radius: 3px;
}}
QMenu::item:selected {{
    background: {t['accent_soft']};
    color: {t['accent']};
}}
QSpinBox, QLineEdit {{
    background: {t['panel']};
    color: {t['text']};
    border: 1px solid {t['border']};
    border-radius: 3px;
    padding: 4px 8px;
}}
QSpinBox:focus, QLineEdit:focus {{
    border-color: {t['accent']};
}}
QToolTip {{
    background: {t['panel']};
    color: {t['text']};
    border: 1px solid {t['border']};
    padding: 4px 8px;
}}
"""


def apply_palette(app: QApplication, t: dict[str, str]) -> None:
    pal = app.palette()
    pal.setColor(QPalette.ColorRole.Window, QColor(t["bg"]))
    pal.setColor(QPalette.ColorRole.WindowText, QColor(t["text"]))
    pal.setColor(QPalette.ColorRole.Base, QColor(t["panel"]))
    pal.setColor(QPalette.ColorRole.AlternateBase, QColor(t["panel_alt"]))
    pal.setColor(QPalette.ColorRole.Text, QColor(t["text"]))
    pal.setColor(QPalette.ColorRole.Button, QColor(t["panel"]))
    pal.setColor(QPalette.ColorRole.ButtonText, QColor(t["text"]))
    pal.setColor(QPalette.ColorRole.Highlight, QColor(t["accent"]))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor(t["accent_on"]))
    pal.setColor(QPalette.ColorRole.PlaceholderText, QColor(t["text_muted"]))
    pal.setColor(QPalette.ColorRole.Light, QColor(t["panel"]))
    pal.setColor(QPalette.ColorRole.Mid, QColor(t["border"]))
    pal.setColor(QPalette.ColorRole.Dark, QColor(t["border_strong"]))
    app.setPalette(pal)


def apply_app_theme(app: QApplication, t: dict[str, str] | None = None) -> dict[str, str]:
    """Apply palette + global stylesheet. Returns the active token dict."""
    global _current
    tokens = dict(t) if t is not None else tokens_for_system()
    _current = tokens
    apply_palette(app, tokens)
    app.setStyleSheet(build_app_qss(tokens))
    return tokens
