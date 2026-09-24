"""QuickSnipp application entry point."""

import argparse
import sys

from PyQt6.QtCore import QTimer
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import QApplication

from .editor import EditorWindow
from .theme import apply_app_theme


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
    apply_app_theme(app)

    window = EditorWindow()
    window.apply_chrome_theme()

    def _on_system_scheme_changed(scheme):
        apply_app_theme(app)
        window.apply_chrome_theme()

    hints = QGuiApplication.styleHints()
    if hints is not None:
        hints.colorSchemeChanged.connect(_on_system_scheme_changed)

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
