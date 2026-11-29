"""QuickSnipp application entry point."""

import argparse
import platform
import shutil
import subprocess
import sys

from PyQt6.QtCore import PYQT_VERSION_STR, QT_VERSION_STR, QTimer
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import QApplication

from . import __version__
from .editor import EditorWindow
from .session_env import (desktop_file_id, desktop_id, in_flatpak, in_sandbox,
                          in_snap, on_wayland, user_dir)
from .theme import apply_app_theme

# GStreamer elements the capture/record pipelines use.
GST_ELEMENTS = ("pipewiresrc", "videoconvert", "videoscale", "videocrop",
                "pngenc", "vp8enc", "webmmux", "filesink")


def run_self_check(app: QApplication) -> int:
    """Print what QuickSnipp can use here; non-zero if something is missing.

    Used by CI to smoke-test the built snap, and handy in bug reports.
    """
    problems = []
    print(f"QuickSnipp {__version__}")
    print(f"Python {platform.python_version()} · PyQt {PYQT_VERSION_STR} · Qt {QT_VERSION_STR}")
    print(f"Qt platform: {QGuiApplication.platformName()}")
    if in_snap():
        sandbox = "snap"
    elif in_flatpak():
        sandbox = "flatpak"
    elif in_sandbox():
        sandbox = "simulated (QUICKSNIPP_SANDBOX=1)"
    else:
        sandbox = "none"
    print(f"Session: {'wayland' if on_wayland() else 'x11'} · "
          f"desktop={desktop_id() or '?'} · sandbox={sandbox}")
    print(f"Pictures: {user_dir('PICTURES')}")
    print(f"Videos:   {user_dir('VIDEOS')}")

    try:
        win = EditorWindow()
        win.apply_chrome_theme()
        win.deleteLater()
        print("Editor window: ok")
    except Exception as exc:  # noqa: BLE001 - report anything
        problems.append(f"editor window failed: {exc}")

    gst = shutil.which("gst-launch-1.0")
    inspect = shutil.which("gst-inspect-1.0")
    print(f"gst-launch-1.0: {gst or 'missing'}")
    if gst is None:
        problems.append("gst-launch-1.0 not found (needed on GNOME and in the snap)")
    if inspect is not None:
        missing = []
        for element in GST_ELEMENTS:
            try:
                ok = subprocess.run(
                    [inspect, "--exists", element], timeout=20,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                ).returncode == 0
            except (OSError, subprocess.SubprocessError):
                ok = False
            if not ok:
                missing.append(element)
        print("GStreamer elements: " + ("all present" if not missing
                                        else "missing " + ", ".join(missing)))
        if missing:
            problems.append("missing GStreamer elements: " + ", ".join(missing))
    for tool in ("grim", "wf-recorder", "ffmpeg"):
        print(f"{tool}: {shutil.which(tool) or '-'}")

    for p in problems:
        print(f"PROBLEM: {p}", file=sys.stderr)
    print("OK" if not problems else "FAILED")
    return 0 if not problems else 1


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
        "--check", action="store_true",
        help="Print which capture/record tools are available, then exit",
    )
    parser.add_argument(
        "-v", "--version", action="version", version=f"QuickSnipp {__version__}",
    )

    args = parser.parse_args(argv)

    # Must match the installed .desktop file so the GNOME Dock groups us as
    # QuickSnipp (otherwise the window app_id is "python3" and the default
    # Python icon shows). Inside a snap the file is quicksnipp_quicksnipp.
    QGuiApplication.setDesktopFileName(desktop_file_id())
    app = QApplication(sys.argv if argv is None else [sys.argv[0], *argv])
    app.setApplicationName("QuickSnipp")
    app.setApplicationDisplayName("QuickSnipp")
    app.setDesktopFileName(desktop_file_id())
    app.setOrganizationName("QuickSnipp")
    app.setApplicationVersion(__version__)
    app.setStyle("Fusion")
    apply_app_theme(app)

    if args.check:
        return run_self_check(app)

    window = EditorWindow()
    window.apply_chrome_theme()

    def _on_system_scheme_changed(scheme):
        apply_app_theme(app)
        window.apply_chrome_theme()

    hints = QGuiApplication.styleHints()
    if hints is not None and hasattr(hints, "colorSchemeChanged"):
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
