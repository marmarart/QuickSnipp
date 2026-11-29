"""Region video recording backends.

GNOME (Mutter ScreenCast + GStreamer), the ScreenCast portal (strict snap,
Flatpak, KDE), wf-recorder (wlroots), and ffmpeg / GStreamer on X11.
"""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import time

from PyQt6.QtCore import QPoint, QRect, Qt, QTimer, pyqtSignal
from PyQt6.QtDBus import QDBus, QDBusConnection, QDBusMessage
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

from .mutter import (MUTTER_CURSOR_EMBEDDED, PORTAL_CURSOR_EMBEDDED,
                     MutterError, PortalCancelled, PortalError,
                     PortalScreenCast, PortalUnavailable, crop_in_stream,
                     dbus_call, pick_stream, start_area_stream)
from .session_env import (cache_dir, in_sandbox, is_gnome, on_wayland,
                          prefer_grim, user_dir)


class RecordError(RuntimeError):
    pass


class RecordCancelled(RecordError):
    """The user closed the desktop's screen-sharing dialog."""


class RecordingSession:
    """Active recording that can be stopped; stop() returns the output path."""

    def stop(self) -> str:
        raise NotImplementedError


def even_rect(rect: QRect) -> QRect:
    """H.264/VP8 need even dimensions; shrink width/height if odd."""
    w = rect.width() - (rect.width() % 2)
    h = rect.height() - (rect.height() % 2)
    if w < 2 or h < 2:
        raise RecordError("Selected area is too small to record")
    return QRect(rect.x(), rect.y(), w, h)


def _videos_dir() -> str:
    return user_dir("VIDEOS")


def _default_path(ext: str, output_path: str | None = None) -> str:
    if output_path:
        root, given_ext = os.path.splitext(output_path)
        if not given_ext:
            return output_path + f".{ext}"
        return output_path
    folder = _videos_dir()
    os.makedirs(folder, exist_ok=True)
    base = time.strftime("snipp-%Y%m%d-%H%M%S")
    path = os.path.join(folder, f"{base}.{ext}")
    n = 2
    while os.path.exists(path):
        path = os.path.join(folder, f"{base}-{n}.{ext}")
        n += 1
    return path


def _log_path(label: str) -> str:
    folder = cache_dir()
    try:
        os.makedirs(folder, exist_ok=True)
    except OSError:
        folder = "/tmp"
    safe = "".join(c if c.isalnum() or c in "-_" else "-" for c in label)
    return os.path.join(folder, f"record-{safe}.log")


def _spawn(cmd: list[str], label: str, pass_fds=()) -> tuple[subprocess.Popen, str]:
    """Start an encoder with stderr going to a log file.

    A pipe that nobody reads fills up after ~64 KB of warnings and then
    blocks the encoder mid-recording; a file never does.
    """
    log = _log_path(label)
    with open(log, "wb") as err:
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=err,
                                pass_fds=tuple(pass_fds))
    return proc, log


def _startup_error(proc: subprocess.Popen, log: str, wait: float) -> str | None:
    """None if the encoder is still running after ``wait`` s, else why not."""
    try:
        proc.wait(timeout=wait)
    except subprocess.TimeoutExpired:
        return None
    try:
        with open(log, "rb") as fh:
            detail = fh.read()[-2000:].decode("utf-8", "replace").strip()
    except OSError:
        detail = ""
    return detail or f"exit {proc.returncode}"


def _stop_process(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    proc.send_signal(signal.SIGINT)
    try:
        proc.wait(timeout=8)
    except subprocess.TimeoutExpired:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=2)


class _ProcessRecordingSession(RecordingSession):
    def __init__(self, proc: subprocess.Popen, path: str, cleanup=None):
        self._proc = proc
        self._path = path
        self._cleanup = cleanup
        self._stopped = False

    def stop(self) -> str:
        if self._stopped:
            return self._path
        self._stopped = True
        try:
            _stop_process(self._proc)
        finally:
            if self._cleanup is not None:
                self._cleanup()
        return self._path


def _vp8_webm_tail(path: str) -> list[str]:
    return ["!", "videoconvert",
            "!", "queue",
            "!", "vp8enc", "deadline=1", "cpu-used=16", "max-quantizer=17",
            "!", "webmmux",
            "!", "filesink", f"location={path}"]


def _start_mutter_gst(rect: QRect, output_path: str | None,
                      errors: list[str]) -> RecordingSession | None:
    """GNOME/Mutter region stream + gst-launch (works when the Shell helper cannot)."""
    if shutil.which("gst-launch-1.0") is None:
        errors.append("mutter-gst: gst-launch-1.0 not found")
        return None

    try:
        stream = start_area_stream(
            rect, cursor_mode=MUTTER_CURSOR_EMBEDDED, is_recording=True)
    except MutterError as exc:
        msg = str(exc)
        if "mutter not available" in msg:
            return None  # not GNOME
        errors.append(f"mutter-gst: {msg}")
        return None

    path = _default_path("webm", output_path)
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    cmd = [
        "gst-launch-1.0", "-e", "-q",
        "pipewiresrc", f"path={stream.node}",
        "do-timestamp=true", "keepalive-time=1000", "resend-last=true",
        *_vp8_webm_tail(path),
    ]
    try:
        proc, log = _spawn(cmd, "mutter-gst")
    except OSError as exc:
        stream.stop()
        errors.append(f"mutter-gst: {exc}")
        return None
    err = _startup_error(proc, log, 0.5)
    if err is None:
        return _ProcessRecordingSession(proc, path, cleanup=stream.stop)
    stream.stop()
    errors.append(f"mutter-gst encoder: {err}")
    return None


def _screen_dpr(logical_rect: QRect) -> float:
    app = QGuiApplication.instance()
    if app is None:
        return 1.0
    screen = QGuiApplication.screenAt(logical_rect.center())
    if screen is None:
        screens = app.screens()
        screen = screens[0] if screens else None
    return float(screen.devicePixelRatio()) if screen is not None else 1.0


def _start_portal_gst(rect: QRect, output_path: str | None,
                      errors: list[str]) -> RecordingSession | None:
    """ScreenCast portal (monitor stream) cropped to the region.

    Sandbox-safe: used by the strict snap and on desktops without Mutter.
    The region must lie on one monitor; it is clipped to the monitor that
    holds its centre.
    """
    if shutil.which("gst-launch-1.0") is None:
        errors.append("portal: gst-launch-1.0 not found")
        return None
    try:
        cast = PortalScreenCast.start(cursor_mode=PORTAL_CURSOR_EMBEDDED)
    except PortalUnavailable:
        return None
    except PortalCancelled as exc:
        raise RecordCancelled("Screen sharing was cancelled") from exc
    except PortalError as exc:
        errors.append(f"portal: {exc}")
        return None

    stream = pick_stream(cast.streams, rect)
    if stream is None:
        cast.close()
        errors.append("portal: the shared screen does not contain the selected "
                      "area (share the monitor with the area, or all monitors)")
        return None
    stream_rect = stream.rect() or QRect(rect)
    try:
        (frame_w, frame_h, left, top, right, bottom,
         out_w, out_h) = crop_in_stream(stream_rect, rect, _screen_dpr(stream_rect))
        fd = cast.open_pipewire_remote()
    except PortalError as exc:
        cast.close()
        errors.append(f"portal: {exc}")
        return None

    path = _default_path("webm", output_path)
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    cmd = [
        "gst-launch-1.0", "-e", "-q",
        "pipewiresrc", f"fd={fd}", f"path={stream.node}",
        "do-timestamp=true", "keepalive-time=1000", "resend-last=true",
        "!", "videoconvert",
        # Scale to the expected pixel size first so the crop is exact.
        "!", "videoscale", "add-borders=false",
        "!", f"video/x-raw,width={frame_w},height={frame_h},pixel-aspect-ratio=1/1",
        "!", "videocrop", f"left={left}", f"top={top}",
        f"right={right}", f"bottom={bottom}",
        *_vp8_webm_tail(path),
    ]
    try:
        proc, log = _spawn(cmd, "portal-gst", pass_fds=(fd,))
    except OSError as exc:
        os.close(fd)
        cast.close()
        errors.append(f"portal: {exc}")
        return None
    os.close(fd)  # the encoder holds its own copy
    err = _startup_error(proc, log, 0.8)
    if err is None:
        return _ProcessRecordingSession(proc, path, cleanup=cast.close)
    cast.close()
    errors.append(f"portal encoder: {err}")
    return None


def _start_gnome_shell(rect: QRect, output_path: str | None,
                       errors: list[str]) -> RecordingSession | None:
    """Older/alternate GNOME helper (often fails on GNOME 50 DMA-BUF)."""
    bus = QDBusConnection.sessionBus()
    if not bus.isConnected():
        return None
    # GNOME appends the container extension itself; strip .webm if present.
    path = _default_path("webm", output_path)
    stem, ext = os.path.splitext(path)
    if ext.lower() == ".webm":
        path = stem
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    msg = QDBusMessage.createMethodCall(
        "org.gnome.Shell.Screencast",
        "/org/gnome/Shell/Screencast",
        "org.gnome.Shell.Screencast",
        "ScreencastArea",
    )
    # Plain values: PyQt6 wraps dict values in a variant itself.
    options = {
        "framerate": 30,
        "draw-cursor": True,
        "pipeline": (
            "videoconvert chroma-mode=none dither=none ! "
            "queue ! vp8enc cpu-used=16 max-quantizer=17 deadline=1 ! webmmux"
        ),
    }
    msg.setArguments([
        int(rect.x()), int(rect.y()),
        int(rect.width()), int(rect.height()),
        path,
        options,
    ])
    reply = bus.call(msg, QDBus.CallMode.Block, 30000)
    if reply.type() == QDBusMessage.MessageType.ErrorMessage:
        err = reply.errorName() or ""
        if "ServiceUnknown" in err or "NameHasNoOwner" in err:
            return None
        errors.append(f"gnome-shell: {reply.errorMessage() or err}")
        return None
    args = reply.arguments()
    if not args or not args[0]:
        errors.append("gnome-shell: ScreencastArea returned failure")
        return None
    used = str(args[1]) if len(args) > 1 and args[1] else path
    # Stop via the shell helper; wrap as a process-less session.
    return _GnomeShellSession(used)


class _GnomeShellSession(RecordingSession):
    def __init__(self, path: str):
        self._path = path
        self._stopped = False

    def stop(self) -> str:
        if self._stopped:
            return self._path
        self._stopped = True
        bus = QDBusConnection.sessionBus()
        if bus.isConnected():
            dbus_call(bus, "org.gnome.Shell.Screencast",
                      "/org/gnome/Shell/Screencast",
                      "org.gnome.Shell.Screencast", "StopScreencast", [],
                      timeout=10000)
        return self._path


def _start_process(cmd: list[str], path: str,
                   errors: list[str], label: str) -> RecordingSession | None:
    if shutil.which(cmd[0]) is None:
        return None
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    try:
        proc, log = _spawn(cmd, label)
    except OSError as exc:
        errors.append(f"{label}: {exc}")
        return None
    err = _startup_error(proc, log, 0.4)
    if err is None:
        return _ProcessRecordingSession(proc, path)
    errors.append(f"{label}: {err}")
    return None


def _start_wf_recorder(rect: QRect, output_path: str | None,
                       errors: list[str]) -> RecordingSession | None:
    path = _default_path("mp4", output_path)
    geom = f"{rect.x()},{rect.y()} {rect.width()}x{rect.height()}"
    return _start_process(
        ["wf-recorder", "-g", geom, "-f", path], path, errors, "wf-recorder")


def _x11_pixel_rect(rect: QRect) -> QRect:
    """X11 grabs use device pixels; convert from Qt's logical coords."""
    app = QGuiApplication.instance()
    dpr = 1.0
    if app is not None:
        screens = app.screens()
        if screens:
            dpr = max(s.devicePixelRatio() for s in screens)
    if abs(dpr - 1.0) > 0.01:
        return even_rect(QRect(
            int(rect.x() * dpr), int(rect.y() * dpr),
            int(rect.width() * dpr), int(rect.height() * dpr),
        ))
    return rect


def _start_ffmpeg_x11(rect: QRect, output_path: str | None,
                      errors: list[str]) -> RecordingSession | None:
    if on_wayland():
        return None
    if shutil.which("ffmpeg") is None:
        return None
    display = os.environ.get("DISPLAY") or ":0"
    rect = _x11_pixel_rect(rect)
    path = _default_path("mp4", output_path)
    grab = f"{display}+{rect.x()},{rect.y()}"
    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error",
        "-y", "-nostdin",
        "-f", "x11grab",
        "-video_size", f"{rect.width()}x{rect.height()}",
        "-framerate", "30",
        "-i", grab,
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
        path,
    ]
    return _start_process(cmd, path, errors, "ffmpeg")


def _start_gst_x11(rect: QRect, output_path: str | None,
                   errors: list[str]) -> RecordingSession | None:
    """X11 region via GStreamer ximagesrc (no ffmpeg needed, e.g. the snap)."""
    if on_wayland():
        return None
    if shutil.which("gst-launch-1.0") is None:
        return None
    rect = _x11_pixel_rect(rect)
    path = _default_path("webm", output_path)
    cmd = [
        "gst-launch-1.0", "-e", "-q",
        "ximagesrc", f"startx={rect.x()}", f"starty={rect.y()}",
        f"endx={rect.x() + rect.width() - 1}",
        f"endy={rect.y() + rect.height() - 1}",
        "use-damage=false", "show-pointer=true",
        "!", "video/x-raw,framerate=30/1",
        *_vp8_webm_tail(path),
    ]
    return _start_process(cmd, path, errors, "gst-x11")


def record_backends():
    """Backends to try, in order, for this session."""
    if in_sandbox():
        if not on_wayland():
            return (_start_gst_x11, _start_ffmpeg_x11)
        if prefer_grim():
            return (_start_wf_recorder, _start_portal_gst)
        return (_start_portal_gst, _start_wf_recorder)
    if is_gnome():
        return (_start_mutter_gst, _start_gnome_shell, _start_portal_gst,
                _start_wf_recorder, _start_ffmpeg_x11, _start_gst_x11)
    # Raspberry Pi OS / Sway / Hyprland: wf-recorder talks to the compositor.
    return (_start_wf_recorder, _start_mutter_gst, _start_gnome_shell,
            _start_portal_gst, _start_ffmpeg_x11, _start_gst_x11)


def start_region_recording(rect: QRect, output_path: str | None = None) -> RecordingSession:
    """Start recording `rect` (virtual logical coords) to a file under ~/Videos."""
    rect = even_rect(rect)
    errors: list[str] = []
    for backend in record_backends():
        try:
            session = backend(rect, output_path, errors)
        except RecordError:
            raise
        except Exception as exc:  # noqa: BLE001 - try the next backend
            errors.append(f"{backend.__name__}: {exc}")
            continue
        if session is not None:
            return session
    detail = "; ".join(errors) or "no working backend found"
    hint = ""
    if on_wayland():
        hint = ("\n\nOn GNOME, screen recording must be allowed if prompted. "
                "On Raspberry Pi OS / Sway / labwc, install wf-recorder:\n"
                "  sudo apt install wf-recorder grim")
    raise RecordError(f"Could not start region recording ({detail}){hint}")


class RecordingBar(QWidget):
    """Always-on-top timer + Stop control, placed outside the recorded region."""

    stop_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(
            parent,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool,
        )
        self.setWindowTitle("QuickSnipp Recording")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._started = time.monotonic()

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(10)

        dot = QLabel("●")
        dot.setStyleSheet("color: #ff3b30; font-size: 16px; font-weight: bold;")
        layout.addWidget(dot)

        rec = QLabel("REC")
        rec.setStyleSheet("color: #ff3b30; font-weight: bold; font-size: 13px;")
        layout.addWidget(rec)

        self._time = QLabel("00:00")
        self._time.setStyleSheet(
            "color: #e6e6e6; font-weight: bold; font-size: 14px; padding: 0 6px;")
        layout.addWidget(self._time)

        stop = QPushButton("Stop")
        stop.setCursor(Qt.CursorShape.PointingHandCursor)
        stop.setFixedHeight(30)
        stop.clicked.connect(self.stop_requested.emit)
        layout.addWidget(stop)

        self.setStyleSheet("""
            RecordingBar {
                background: #1b1e23;
                color: #e6e6e6;
                border: 1px solid #3a4048;
                border-radius: 10px;
            }
            QPushButton {
                background: #c62828;
                color: #ffffff;
                border: none;
                border-radius: 6px;
                padding: 4px 16px;
                font-weight: bold;
                font-size: 13px;
            }
            QPushButton:hover { background: #e53935; }
        """)
        self.adjustSize()
        self.setFixedHeight(self.sizeHint().height())

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(200)

    def _tick(self):
        elapsed = int(time.monotonic() - self._started)
        self._time.setText(f"{elapsed // 60:02d}:{elapsed % 60:02d}")

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Escape, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.stop_requested.emit()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event):
        self.stop_requested.emit()
        super().closeEvent(event)

    def place_outside(self, region: QRect):
        self.adjustSize()
        screens = QGuiApplication.screens()
        if not screens:
            return
        virtual = screens[0].geometry()
        for s in screens[1:]:
            virtual = virtual.united(s.geometry())
        w, h = self.width(), self.height()

        def clamp(p: QPoint) -> QPoint:
            x = min(max(p.x(), virtual.left() + 8), max(virtual.left() + 8, virtual.right() - w - 8))
            y = min(max(p.y(), virtual.top() + 8), max(virtual.top() + 8, virtual.bottom() - h - 8))
            return QPoint(x, y)

        def overlaps(p: QPoint) -> bool:
            return QRect(p.x(), p.y(), w, h).intersects(region)

        candidates = [
            QPoint(region.center().x() - w // 2, region.top() - h - 12),
            QPoint(region.center().x() - w // 2, region.bottom() + 12),
            QPoint(region.left(), region.top() - h - 12),
            QPoint(virtual.right() - w - 16, virtual.top() + 16),
            QPoint(virtual.left() + 16, virtual.top() + 16),
        ]
        chosen = None
        for raw in candidates:
            p = clamp(raw)
            if not overlaps(p):
                chosen = p
                break
        if chosen is None:
            chosen = clamp(candidates[-1])
        self.move(chosen)
