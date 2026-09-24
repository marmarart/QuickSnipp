"""QuickSnipp application entry point."""

import argparse
import sys

from PyQt6.QtCore import QTimer
from PyQt6.QtGui import QColor, QGuiApplication, QPalette
from PyQt6.QtWidgets import QApplication

from .editor import EditorWindow

# Calm IDE-neutral palette (light, like VS Code / JetBrains)
BG = "#f3f3f3"
PANEL = "#ffffff"
PANEL_ALT = "#ebebeb"
BORDER = "#d4d4d4"
TEXT = "#333333"
TEXT_MUTED = "#6e6e6e"
ACCENT = "#0e639c"
ACCENT_SOFT = "#e8f2f8"
HOVER = "#e8e8e8"

QSS = f"""
QMainWindow, QDialog {{
    background: {BG};
    color: {TEXT};
}}
QWidget {{
    font-size: 13px;
    font-family: "Segoe UI", "Ubuntu", "Noto Sans", sans-serif;
}}
QMenuBar {{
    background: {PANEL};
    color: {TEXT};
    border-bottom: 1px solid {BORDER};
    padding: 2px 4px;
}}
QMenuBar::item {{
    padding: 4px 10px;
    border-radius: 3px;
}}
QMenuBar::item:selected {{
    background: {HOVER};
}}
QToolBar {{
    background: {PANEL};
    border: none;
    border-bottom: 1px solid {BORDER};
    padding: 4px;
    spacing: 4px;
}}
QToolButton, QPushButton {{
    background: {PANEL};
    color: {TEXT};
    border: 1px solid {BORDER};
    border-radius: 3px;
    padding: 5px 10px;
}}
QToolButton:hover, QPushButton:hover {{
    background: {HOVER};
    border-color: #b8b8b8;
}}
QToolButton:pressed, QPushButton:pressed {{
    background: {PANEL_ALT};
}}
QToolButton:checked {{
    background: {ACCENT_SOFT};
    color: {ACCENT};
    border-color: {ACCENT};
    font-weight: 600;
}}
QScrollArea {{
    background: {PANEL_ALT};
    border: none;
}}
QStatusBar {{
    background: {PANEL};
    color: {TEXT_MUTED};
    border-top: 1px solid {BORDER};
}}
QMenu {{
    background: {PANEL};
    color: {TEXT};
    border: 1px solid {BORDER};
    padding: 4px;
}}
QMenu::item {{
    padding: 6px 24px;
    border-radius: 3px;
}}
QMenu::item:selected {{
    background: {ACCENT_SOFT};
    color: {ACCENT};
}}
QSpinBox, QLineEdit {{
    background: {PANEL};
    color: {TEXT};
    border: 1px solid {BORDER};
    border-radius: 3px;
    padding: 4px 8px;
}}
QSpinBox:focus, QLineEdit:focus {{
    border-color: {ACCENT};
}}
QToolTip {{
    background: {PANEL};
    color: {TEXT};
    border: 1px solid {BORDER};
    padding: 4px 8px;
}}
"""


def apply_theme_palette(app: QApplication):
    pal = app.palette()
    pal.setColor(QPalette.ColorRole.Window, QColor(BG))
    pal.setColor(QPalette.ColorRole.WindowText, QColor(TEXT))
    pal.setColor(QPalette.ColorRole.Base, QColor(PANEL))
    pal.setColor(QPalette.ColorRole.AlternateBase, QColor(PANEL_ALT))
    pal.setColor(QPalette.ColorRole.Text, QColor(TEXT))
    pal.setColor(QPalette.ColorRole.Button, QColor(PANEL))
    pal.setColor(QPalette.ColorRole.ButtonText, QColor(TEXT))
    pal.setColor(QPalette.ColorRole.Highlight, QColor(ACCENT))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    pal.setColor(QPalette.ColorRole.PlaceholderText, QColor(TEXT_MUTED))
    pal.setColor(QPalette.ColorRole.Light, QColor(PANEL))
    pal.setColor(QPalette.ColorRole.Mid, QColor(BORDER))
    pal.setColor(QPalette.ColorRole.Dark, QColor("#a0a0a0"))
    app.setPalette(pal)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="quicksnipp",
        description="QuickSnipp — fast snipping tool for Linux (Wayland and X11)",
    )
    parser.add_argument(
        "-s", "--snip", action="store_true",
        help="Start interactive snip capture immediately",
    )
    parser.add_argument(
        "-f", "--fullscreen", action="store_true",
        help="Capture fullscreen immediately",
    )
    parser.add_argument(
        "-c", "--clipboard", action="store_true",
        help="Copy captured image directly to clipboard and exit",
    )
    parser.add_argument(
        "-d", "--delay", type=float, default=0.0,
        metavar="SECONDS", help="Delay in seconds before capturing",
    )
    parser.add_argument(
        "-o", "--output", type=str, default=None,
        metavar="PATH", help="Save captured image or recording directly to PATH",
    )
    parser.add_argument(
        "-r", "--record", action="store_true",
        help="Start region video recording (select area, then Record)",
    )
    parser.add_argument(
        "-v", "--version", action="version", version="QuickSnipp 1.2.0",
    )

    args = parser.parse_args(argv)

    # Must match quicksnipp.desktop so GNOME Dock groups us as QuickSnipp
    # (otherwise the window app_id is "python3" and the default Python icon shows).
    QGuiApplication.setDesktopFileName("quicksnipp")
    app = QApplication(sys.argv if argv is None else [sys.argv[0], *argv])
    app.setApplicationName("QuickSnipp")
    app.setApplicationDisplayName("QuickSnipp")
    app.setDesktopFileName("quicksnipp")
    app.setOrganizationName("QuickSnipp")
    app.setStyle("Fusion")
    apply_theme_palette(app)
    app.setStyleSheet(QSS)

    window = EditorWindow()

    delay_ms = max(0, int(args.delay * 1000))

    if args.fullscreen:
        if delay_ms > 0:
            QTimer.singleShot(delay_ms, lambda: window.capture_fullscreen(
                copy_to_clipboard=args.clipboard, output_path=args.output))
        else:
            window.capture_fullscreen(
                copy_to_clipboard=args.clipboard, output_path=args.output)
    elif args.record:
        if delay_ms > 0:
            QTimer.singleShot(delay_ms, lambda: window.start_record(
                output_path=args.output, exit_on_cancel=True))
        else:
            window.start_record(
                output_path=args.output, exit_on_cancel=True)
    elif args.snip or args.clipboard or args.output:
        if delay_ms > 0:
            QTimer.singleShot(delay_ms, lambda: window.start_snip(
                copy_to_clipboard=args.clipboard, output_path=args.output,
                exit_on_cancel=True))
        else:
            window.start_snip(
                copy_to_clipboard=args.clipboard, output_path=args.output,
                exit_on_cancel=True)
    else:
        window.show()

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
