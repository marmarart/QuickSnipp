"""Screen capture backends for Wayland (GNOME/wlroots/KDE) and X11.

capture_full_desktop() returns a QImage covering the whole virtual desktop
(all monitors stitched together) or raises CaptureError.
"""

import os
import shutil
import subprocess
import tempfile

from PyQt6.QtCore import QRect, QUrl
from PyQt6.QtDBus import QDBusConnection
from PyQt6.QtGui import QColor, QGuiApplication, QImage, QPainter

from .mutter import (MUTTER_CURSOR_HIDDEN, PORTAL_CURSOR_HIDDEN, MutterError,
                     PortalCancelled, PortalError, PortalScreenCast,
                     PortalUnavailable, portal_request, start_area_stream)
from .session_env import (
    in_flatpak,
    in_sandbox,
    in_snap,
    is_gnome,
    on_wayland,
    prefer_grim,
    virtual_desktop,
)


class CaptureError(RuntimeError):
    pass


class CaptureCancelled(CaptureError):
    """The user closed the desktop's screen-sharing dialog."""


def _load(path: str):
    img = QImage(path)
    try:
        os.unlink(path)
    except OSError:
        pass
    return img if not img.isNull() else None


def _unlink_quiet(path: str) -> None:
    try:
        os.unlink(path)
    except OSError:
        pass


def _capture_portal():
    """XDG desktop portal Screenshot (silent once the desktop allows it)."""
    bus = QDBusConnection.sessionBus()
    if not bus.isConnected():
        return None
    try:
        results = portal_request(
            bus, "org.freedesktop.portal.Screenshot", "Screenshot",
            [""], {"interactive": False})
    except PortalUnavailable:
        return None
    except PortalError as exc:
        raise CaptureError(str(exc)) from exc
    uri = results.get("uri")
    if not uri:
        raise CaptureError("screenshot portal returned no image")
    path = QUrl(str(uri)).toLocalFile()
    return _load(path) if path else None


def _capture_gnome_shell():
    """GNOME Shell's private D-Bus screenshot API (silent, all monitors)."""
    from PyQt6.QtDBus import QDBusMessage

    bus = QDBusConnection.sessionBus()
    if not bus.isConnected():
        return None
    fd, path = tempfile.mkstemp(suffix=".png", prefix="quicksnipp-")
    os.close(fd)
    msg = QDBusMessage.createMethodCall(
        "org.gnome.Shell",
        "/org/gnome/Shell/Screenshot",
        "org.gnome.Shell.Screenshot",
        "Screenshot",
    )
    msg.setArguments([False, False, path])  # include_cursor, flash, filename
    reply = bus.call(msg)  # default mode is blocking
    if reply.type() == QDBusMessage.MessageType.ErrorMessage:
        _unlink_quiet(path)
        raise CaptureError(reply.errorMessage() or reply.errorName())
    args = reply.arguments()
    if not args or not args[0]:
        _unlink_quiet(path)
        return None
    return _load(path)


def _grab_pipewire_png(node, fd: int | None = None, timeout: float = 8.0) -> QImage:
    """Save one frame of a PipeWire stream with gst-launch and load it.

    ``fd`` is a portal PipeWire connection (sandbox); without it the stream
    is looked up on the user's default PipeWire daemon (Mutter).
    """
    out_fd, path = tempfile.mkstemp(suffix=".png", prefix="quicksnipp-")
    os.close(out_fd)
    src = ["pipewiresrc"]
    if fd is not None:
        src.append(f"fd={fd}")
    src += [f"path={node}", "num-buffers=1", "do-timestamp=true",
            "keepalive-time=1000", "resend-last=true"]
    cmd = ["gst-launch-1.0", "-q", *src,
           "!", "videoconvert", "!", "pngenc",
           "!", "filesink", f"location={path}"]
    try:
        proc = subprocess.run(
            cmd, check=False, timeout=timeout,
            pass_fds=(fd,) if fd is not None else (),
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    except (subprocess.SubprocessError, OSError) as exc:
        _unlink_quiet(path)
        raise CaptureError(str(exc)) from exc
    if proc.returncode != 0 or not os.path.isfile(path) or os.path.getsize(path) < 32:
        detail = (proc.stderr or b"").decode("utf-8", "replace").strip()
        _unlink_quiet(path)
        raise CaptureError(detail or f"gst-launch exit {proc.returncode}")
    img = _load(path)
    if img is None:
        raise CaptureError("could not read the captured frame")
    return img


def _capture_mutter():
    """One still frame via Mutter ScreenCast + GStreamer.

    GNOME 47+ blocks org.gnome.Shell.Screenshot and silent portal shots
    ("Screenshot is not allowed" / portal code 2). ScreenCast is already
    allowed for QuickSnipp video, so a single PipeWire frame works.
    """
    if shutil.which("gst-launch-1.0") is None:
        return None
    virt = virtual_desktop()
    if virt is None or virt.width() < 2 or virt.height() < 2:
        return None

    w = virt.width() - (virt.width() % 2)
    h = virt.height() - (virt.height() % 2)
    rect = QRect(int(virt.x()), int(virt.y()), int(w), int(h))

    try:
        stream = start_area_stream(
            rect, cursor_mode=MUTTER_CURSOR_HIDDEN, is_recording=False)
    except MutterError as exc:
        msg = str(exc)
        if "mutter not available" in msg:
            return None
        raise CaptureError(msg) from exc
    try:
        return _grab_pipewire_png(stream.node)
    finally:
        stream.stop()


def stitch_frames(frames, virtual: QRect | None) -> QImage | None:
    """Place per-monitor frames at their logical positions in one image.

    ``frames`` is a list of (logical QRect or None, QImage). The result keeps
    the monitors' pixel density so the overlay's uniform scale still holds.
    Monitors the user did not share stay black.
    """
    frames = [(r, img) for r, img in frames if img is not None and not img.isNull()]
    if not frames:
        return None
    placed = [(r, img) for r, img in frames if r is not None and not r.isEmpty()]
    if len(frames) == 1 and (not placed or virtual is None
                             or placed[0][0] == virtual):
        return frames[0][1]
    if not placed or virtual is None or virtual.isEmpty():
        return frames[0][1]
    scale = max(img.width() / r.width() for r, img in placed)
    out = QImage(max(1, int(round(virtual.width() * scale))),
                 max(1, int(round(virtual.height() * scale))),
                 QImage.Format.Format_ARGB32_Premultiplied)
    out.fill(QColor(0, 0, 0))
    painter = QPainter(out)
    for r, img in placed:
        target = QRect(int(round((r.x() - virtual.x()) * scale)),
                       int(round((r.y() - virtual.y()) * scale)),
                       int(round(r.width() * scale)),
                       int(round(r.height() * scale)))
        painter.drawImage(target, img)
    painter.end()
    return out


def _capture_portal_screencast():
    """Still frame(s) through the ScreenCast portal (strict snap / Flatpak).

    The first use shows the desktop's "share screen" dialog; the selection is
    remembered with a restore token, so later snips are silent. No file is
    left behind (unlike the Screenshot portal, which writes a PNG).
    """
    if shutil.which("gst-launch-1.0") is None:
        return None
    try:
        cast = PortalScreenCast.start(cursor_mode=PORTAL_CURSOR_HIDDEN)
    except PortalUnavailable:
        return None
    except PortalCancelled as exc:
        raise CaptureCancelled("Screen sharing was cancelled") from exc
    except PortalError as exc:
        raise CaptureError(str(exc)) from exc
    frames = []
    try:
        for stream in cast.streams:
            fd = cast.open_pipewire_remote()
            try:
                frames.append((stream.rect(), _grab_pipewire_png(stream.node, fd)))
            finally:
                os.close(fd)
    except PortalError as exc:
        raise CaptureError(str(exc)) from exc
    finally:
        cast.close()
    return stitch_frames(frames, virtual_desktop())


def _capture_tool(argv):
    """Run an external capture tool writing to a file, return QImage or None."""
    if shutil.which(argv[0]) is None:
        return None
    fd, path = tempfile.mkstemp(suffix=".png", prefix="quicksnipp-")
    os.close(fd)
    try:
        subprocess.run(
            [*argv, path],
            check=True,
            timeout=15,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except (subprocess.SubprocessError, OSError):
        _unlink_quiet(path)
        return None
    return _load(path)


def _capture_grim():
    return _capture_tool(["grim"])


def _capture_gnome_screenshot():
    return _capture_tool(["gnome-screenshot", "-f"])


def _capture_spectacle():
    return _capture_tool(["spectacle", "--fullscreen", "--background", "--nonotify", "--output"])


def _capture_x11():
    """Stitch per-screen pixmaps into one virtual-desktop image (X11 only)."""
    app = QGuiApplication.instance()
    screens = app.screens()
    if not screens:
        return None
    virtual = screens[0].geometry()
    for s in screens[1:]:
        virtual = virtual.united(s.geometry())
    dpr = max(s.devicePixelRatio() for s in screens)
    img = QImage(int(virtual.width() * dpr), int(virtual.height() * dpr),
                 QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(0)
    painter = QPainter(img)
    for s in screens:
        pm = s.grabWindow(0)
        if pm.isNull():
            painter.end()
            return None
        target = s.geometry().translated(-virtual.topLeft())
        painter.drawPixmap(
            int(target.x() * dpr), int(target.y() * dpr),
            int(target.width() * dpr), int(target.height() * dpr),
            pm, 0, 0, pm.width(), pm.height(),
        )
    painter.end()
    return img


def _flatpak_app_id():
    """Our app-id when running inside a Flatpak sandbox, else None."""
    try:
        with open("/.flatpak-info", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("name="):
                    return line.strip().split("=", 1)[1]
    except OSError:
        pass
    return None


def capture_backends():
    """Backends to try, in order, for this session."""
    if in_sandbox():
        # Strict snap / Flatpak: compositor-private APIs are blocked, only
        # portals (and wlroots' screencopy via grim, X11 grabs) work.
        if not on_wayland():
            return (_capture_x11, _capture_portal)
        if prefer_grim():
            return (_capture_grim, _capture_portal_screencast, _capture_portal)
        return (_capture_portal_screencast, _capture_portal, _capture_grim)
    if on_wayland():
        if is_gnome():
            return (_capture_portal, _capture_gnome_shell, _capture_mutter,
                    _capture_portal_screencast, _capture_grim,
                    _capture_gnome_screenshot, _capture_spectacle,
                    _capture_x11)
        if prefer_grim():
            # Raspberry Pi OS / wlroots: skip GNOME APIs that hang or deny.
            return (_capture_grim, _capture_portal, _capture_spectacle,
                    _capture_gnome_screenshot, _capture_portal_screencast,
                    _capture_x11)
        return (_capture_portal, _capture_grim, _capture_spectacle,
                _capture_mutter, _capture_portal_screencast,
                _capture_gnome_screenshot, _capture_x11)
    return (_capture_portal, _capture_x11, _capture_spectacle,
            _capture_gnome_screenshot, _capture_gnome_shell,
            _capture_mutter)


def capture_full_desktop() -> QImage:
    errors = []
    for backend in capture_backends():
        try:
            img = backend()
        except CaptureCancelled:
            raise
        except Exception as exc:  # noqa: BLE001 - collect and try next backend
            errors.append(f"{backend.__name__}: {exc}")
            continue
        if img is not None and not img.isNull():
            return img
    detail = "; ".join(errors) or "no working backend found"
    hint = ""
    if in_snap() and on_wayland():
        hint = ("\n\nQuickSnipp asks the desktop to share your screen. If no "
                "dialog appeared, make sure xdg-desktop-portal is running and "
                "gst-launch is available (run `quicksnipp --check`).")
    elif in_flatpak() and on_wayland():
        app_id = _flatpak_app_id() or "io.github.marmarart.QuickSnipp"
        # GNOME's portal rejects silent screenshots until the user grants
        # the screenshot permission once; tell them how.
        hint = (f"\n\nIf you just installed QuickSnipp, grant the screenshot "
                f"permission once, either in GNOME Settings → Apps → "
                f"{app_id} → Screenshots, or by running:\n"
                f"flatpak permission-set screenshot screenshot {app_id} yes")
    if not hint and prefer_grim() and shutil.which("grim") is None:
        hint = ("\n\nOn Raspberry Pi OS / Sway / labwc install grim:\n"
                "  sudo apt install grim wf-recorder")
    raise CaptureError(f"Could not capture the screen ({detail}){hint}")
