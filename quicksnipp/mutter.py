"""Screen-cast helpers shared by still capture and recording.

Two ways to get a PipeWire video stream of the screen:

* GNOME Mutter's private ``org.gnome.Mutter.ScreenCast`` API — silent and it
  can stream an arbitrary area, but it is unreachable from a strict snap or a
  Flatpak sandbox (and not a stable API).
* The XDG desktop portal ``org.freedesktop.portal.ScreenCast`` — works inside
  a sandbox and on GNOME, KDE and wlroots desktops. The first use shows the
  desktop's "share your screen" dialog; the choice is kept with a restore
  token so later captures are silent.

D-Bus note: PyQt6 already wraps each value of an ``a{sv}`` dict in a variant.
Wrapping it in ``QDBusVariant`` again sends a variant inside a variant, and
services that look options up by type (Mutter, GNOME Shell, the portals)
silently ignore it. Put plain values in option dicts and use ``u32()`` where
the API wants an unsigned int.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from PyQt6.QtCore import QEventLoop, QMetaType, QObject, QRect, QTimer, pyqtSlot
from PyQt6.QtDBus import (QDBus, QDBusArgument, QDBusConnection, QDBusMessage,
                          QDBusObjectPath, QDBusUnixFileDescriptor)

from .session_env import config_dir


class MutterError(RuntimeError):
    pass


class PortalError(RuntimeError):
    pass


class PortalUnavailable(PortalError):
    """No portal (or no ScreenCast interface) on this session bus."""


class PortalCancelled(PortalError):
    """The user dismissed or denied the portal dialog."""


# --- D-Bus helpers ----------------------------------------------------------


def u32(value: int) -> QDBusArgument:
    """A D-Bus ``uint32`` (a plain Python int is sent as ``int32``)."""
    arg = QDBusArgument()
    arg.add(int(value), QMetaType.Type.UInt.value)
    return arg


def dbus_call(bus, dest, path, iface, method, args, timeout=15000):
    msg = QDBusMessage.createMethodCall(dest, path, iface, method)
    msg.setArguments(args)
    return bus.call(msg, QDBus.CallMode.Block, timeout)


def is_error(reply) -> bool:
    return reply.type() == QDBusMessage.MessageType.ErrorMessage


def _path_str(value) -> str:
    """Object paths may arrive as str or QDBusObjectPath."""
    if value is None:
        return ""
    if isinstance(value, QDBusObjectPath):
        return value.path()
    return str(value)


def _unwrap(value):
    """Properties.Get returns a variant; PyQt may hand it back wrapped."""
    variant = getattr(value, "variant", None)
    return variant() if callable(variant) else value


# --- GNOME Mutter (private API, native installs only) -----------------------

# org.gnome.Mutter.ScreenCast cursor-mode values
MUTTER_CURSOR_HIDDEN = 0
MUTTER_CURSOR_EMBEDDED = 1


def mutter_record_area_options(*, cursor_mode: int, is_recording: bool) -> dict:
    return {"is-recording": bool(is_recording), "cursor-mode": u32(cursor_mode)}


def stop_session(session_path: str) -> None:
    bus = QDBusConnection.sessionBus()
    if not bus.isConnected():
        return
    dbus_call(
        bus, "org.gnome.Mutter.ScreenCast", session_path,
        "org.gnome.Mutter.ScreenCast.Session", "Stop", [], timeout=5000)


@dataclass
class MutterAreaStream:
    """Active Mutter area stream. Caller must call stop() when finished."""

    node: object
    session_path: str

    def stop(self) -> None:
        stop_session(self.session_path)


def start_area_stream(
    rect: QRect,
    *,
    cursor_mode: int = MUTTER_CURSOR_EMBEDDED,
    is_recording: bool = True,
    wait_timeout_ms: int = 8000,
) -> MutterAreaStream:
    """Create a Mutter ScreenCast area stream and return its PipeWire node.

    Raises MutterError on failure (including when Mutter is not available).
    Caller must call stream.stop() when finished with the PipeWire node.
    """
    bus = QDBusConnection.sessionBus()
    if not bus.isConnected():
        raise MutterError("no session bus")

    reply = dbus_call(
        bus, "org.gnome.Mutter.ScreenCast", "/org/gnome/Mutter/ScreenCast",
        "org.gnome.Mutter.ScreenCast", "CreateSession", [{}])
    if is_error(reply):
        err = reply.errorName() or ""
        if "ServiceUnknown" in err or "NameHasNoOwner" in err:
            raise MutterError("mutter not available")
        raise MutterError(reply.errorMessage() or err or "CreateSession failed")
    if not reply.arguments():
        raise MutterError("CreateSession returned no path")
    session_path = _path_str(reply.arguments()[0])

    def fail(msg: str):
        stop_session(session_path)
        raise MutterError(msg)

    opts = mutter_record_area_options(
        cursor_mode=cursor_mode, is_recording=is_recording)
    reply = dbus_call(
        bus, "org.gnome.Mutter.ScreenCast", session_path,
        "org.gnome.Mutter.ScreenCast.Session", "RecordArea",
        [int(rect.x()), int(rect.y()), int(rect.width()), int(rect.height()),
         opts])
    if is_error(reply) or not reply.arguments():
        fail(reply.errorMessage() or "RecordArea failed")
    stream_path = _path_str(reply.arguments()[0])

    class _PwHandler(QObject):
        def __init__(self):
            super().__init__()
            self.node = None
            self.loop = QEventLoop()

        @pyqtSlot("QDBusMessage")
        def on_stream(self, message):
            args = message.arguments()
            if args:
                self.node = args[0]
            if self.loop.isRunning():
                self.loop.quit()

    handler = _PwHandler()
    if not bus.connect("", stream_path, "org.gnome.Mutter.ScreenCast.Stream",
                       "PipeWireStreamAdded", handler.on_stream):
        fail("could not subscribe to PipeWireStreamAdded")

    reply = dbus_call(
        bus, "org.gnome.Mutter.ScreenCast", session_path,
        "org.gnome.Mutter.ScreenCast.Session", "Start", [])
    if is_error(reply):
        bus.disconnect("", stream_path, "org.gnome.Mutter.ScreenCast.Stream",
                       "PipeWireStreamAdded", handler.on_stream)
        fail(reply.errorMessage() or "ScreenCast Start failed")

    if handler.node is None:
        QTimer.singleShot(wait_timeout_ms, handler.loop.quit)
        handler.loop.exec()
    bus.disconnect("", stream_path, "org.gnome.Mutter.ScreenCast.Stream",
                   "PipeWireStreamAdded", handler.on_stream)
    if handler.node is None:
        fail("no PipeWire stream (timed out)")

    return MutterAreaStream(node=handler.node, session_path=session_path)


# --- XDG desktop portal (works in strict snaps and Flatpak) -----------------

PORTAL_BUS = "org.freedesktop.portal.Desktop"
PORTAL_PATH = "/org/freedesktop/portal/desktop"
SCREENCAST_IFACE = "org.freedesktop.portal.ScreenCast"
REQUEST_IFACE = "org.freedesktop.portal.Request"
SESSION_IFACE = "org.freedesktop.portal.Session"

SOURCE_MONITOR = 1
PORTAL_CURSOR_HIDDEN = 1
PORTAL_CURSOR_EMBEDDED = 2
PERSIST_UNTIL_REVOKED = 2

_token_counter = 0


def _next_token(prefix: str = "quicksnipp") -> str:
    global _token_counter
    _token_counter += 1
    return f"{prefix}_{os.getpid()}_{_token_counter}"


def request_path(unique_name: str, token: str) -> str:
    """Object path the portal will use for a Request with handle_token."""
    sender = unique_name.lstrip(":").replace(".", "_")
    return f"{PORTAL_PATH}/request/{sender}/{token}"


class _ResponseWaiter(QObject):
    def __init__(self):
        super().__init__()
        self.loop = QEventLoop()
        self.code: int | None = None
        self.results: dict = {}
        self.done = False

    @pyqtSlot("QDBusMessage")
    def on_response(self, message):
        args = message.arguments()
        try:
            self.code = int(args[0]) if args else 2
        except (TypeError, ValueError):
            self.code = 2
        if len(args) > 1 and isinstance(args[1], dict):
            self.results = args[1]
        self.done = True
        if self.loop.isRunning():
            self.loop.quit()


def portal_request(bus, iface: str, method: str, args: list, options: dict,
                   timeout_ms: int = 20000) -> dict:
    """Call a portal method that answers through a Request::Response signal.

    Returns the results dict. Raises PortalCancelled (code 1),
    PortalUnavailable or PortalError.
    """
    token = _next_token()
    path = request_path(bus.baseService(), token)
    waiter = _ResponseWaiter()
    # Subscribe before calling so a fast Response cannot be missed. The
    # signal comes from the portal's unique name, so match any sender.
    if not bus.connect("", path, REQUEST_IFACE, "Response", waiter.on_response):
        raise PortalError("could not subscribe to portal responses")
    try:
        opts = dict(options)
        opts["handle_token"] = token
        reply = dbus_call(bus, PORTAL_BUS, PORTAL_PATH, iface, method,
                          [*args, opts], timeout=30000)
        if is_error(reply):
            err = reply.errorName() or ""
            if ("ServiceUnknown" in err or "NameHasNoOwner" in err
                    or "UnknownInterface" in err or "UnknownMethod" in err):
                raise PortalUnavailable(f"{iface}.{method} not available")
            raise PortalError(reply.errorMessage() or err or f"{method} failed")
        returned = _path_str(reply.arguments()[0]) if reply.arguments() else ""
        if returned and returned != path:
            # Very old portals ignore handle_token; follow the real path.
            bus.disconnect("", path, REQUEST_IFACE, "Response", waiter.on_response)
            path = returned
            bus.connect("", path, REQUEST_IFACE, "Response", waiter.on_response)
        if not waiter.done:
            QTimer.singleShot(timeout_ms, waiter.loop.quit)
            waiter.loop.exec()
    finally:
        bus.disconnect("", path, REQUEST_IFACE, "Response", waiter.on_response)
    if not waiter.done:
        raise PortalError(f"{method}: no answer from the portal (timed out)")
    if waiter.code == 1:
        raise PortalCancelled(f"{method}: cancelled")
    if waiter.code != 0:
        raise PortalError(f"{method}: portal returned code {waiter.code}")
    return waiter.results


def portal_property(bus, iface: str, name: str, default=None):
    reply = dbus_call(bus, PORTAL_BUS, PORTAL_PATH,
                      "org.freedesktop.DBus.Properties", "Get", [iface, name],
                      timeout=5000)
    if is_error(reply) or not reply.arguments():
        return default
    return _unwrap(reply.arguments()[0])


def _token_file() -> str:
    return os.path.join(config_dir(), "screencast-restore-token")


def load_restore_token() -> str | None:
    try:
        with open(_token_file(), encoding="utf-8") as fh:
            token = fh.read().strip()
    except OSError:
        return None
    return token or None


def save_restore_token(token: str) -> None:
    path = _token_file()
    try:
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(token)
    except OSError:
        pass  # not fatal: the user just sees the share dialog again


@dataclass
class PortalStream:
    node: int
    position: tuple[int, int] | None = None
    size: tuple[int, int] | None = None

    def rect(self) -> QRect | None:
        """Logical (compositor) rectangle of a monitor stream, if known."""
        if self.position is None or self.size is None:
            return None
        return QRect(self.position[0], self.position[1],
                     self.size[0], self.size[1])


def _int_pair(value) -> tuple[int, int] | None:
    try:
        x, y = value
        return int(x), int(y)
    except (TypeError, ValueError):
        return None


def parse_streams(raw) -> list[PortalStream]:
    """Parse the ``streams`` result: a(ua{sv}) → [PortalStream]."""
    streams = []
    for item in raw or []:
        try:
            node = int(item[0])
        except (TypeError, ValueError, IndexError):
            continue
        props = item[1] if len(item) > 1 and isinstance(item[1], dict) else {}
        streams.append(PortalStream(
            node=node,
            position=_int_pair(props.get("position")),
            size=_int_pair(props.get("size")),
        ))
    return streams


def pick_stream(streams: list[PortalStream], region: QRect) -> PortalStream | None:
    """The monitor stream that contains the centre of ``region``."""
    if not streams:
        return None
    centre = region.center()
    for s in streams:
        r = s.rect()
        if r is not None and r.contains(centre):
            return s
    if len(streams) == 1 and streams[0].rect() is None:
        return streams[0]  # single monitor without geometry: assume it
    return None


def crop_in_stream(stream_rect: QRect, region: QRect, dpr: float):
    """Pixel geometry for cropping ``region`` out of a monitor stream.

    Returns (frame_w, frame_h, left, top, right, bottom, out_w, out_h): the
    frame is scaled to frame_w × frame_h first so the crop is exact even when
    the compositor scale is fractional. out_w/out_h are even (VP8/H.264).
    """
    dpr = dpr if dpr > 0 else 1.0
    frame_w = max(2, int(round(stream_rect.width() * dpr)))
    frame_h = max(2, int(round(stream_rect.height() * dpr)))
    local = region.intersected(stream_rect).translated(-stream_rect.topLeft())
    left = max(0, int(round(local.x() * dpr)))
    top = max(0, int(round(local.y() * dpr)))
    out_w = min(frame_w - left, int(round(local.width() * dpr)))
    out_h = min(frame_h - top, int(round(local.height() * dpr)))
    out_w -= out_w % 2
    out_h -= out_h % 2
    if out_w < 2 or out_h < 2:
        raise PortalError("selected area is too small to record")
    right = frame_w - left - out_w
    bottom = frame_h - top - out_h
    return frame_w, frame_h, left, top, right, bottom, out_w, out_h


def _close_portal_session(bus, session: str) -> None:
    if session:
        dbus_call(bus, PORTAL_BUS, session, SESSION_IFACE, "Close", [],
                  timeout=5000)


class PortalScreenCast:
    """One portal ScreenCast session sharing whole monitors."""

    def __init__(self, bus, session: str, streams: list[PortalStream]):
        self.bus = bus
        self.session = session
        self.streams = streams
        self._closed = False

    @classmethod
    def start(cls, *, cursor_mode: int = PORTAL_CURSOR_HIDDEN,
              dialog_timeout_ms: int = 120000) -> "PortalScreenCast":
        bus = QDBusConnection.sessionBus()
        if not bus.isConnected():
            raise PortalUnavailable("no session bus")
        version = portal_property(bus, SCREENCAST_IFACE, "version")
        if version is None:
            raise PortalUnavailable("no ScreenCast portal on this desktop")
        try:
            version = int(version)
        except (TypeError, ValueError):
            version = 1

        results = portal_request(
            bus, SCREENCAST_IFACE, "CreateSession", [],
            {"session_handle_token": _next_token("quicksnipp_session")})
        session = _path_str(results.get("session_handle"))
        if not session:
            raise PortalError("CreateSession returned no session")

        try:
            opts = {"types": u32(SOURCE_MONITOR), "multiple": True}
            try:
                modes = int(portal_property(
                    bus, SCREENCAST_IFACE, "AvailableCursorModes", 0) or 0)
            except (TypeError, ValueError):
                modes = 0
            if modes & cursor_mode:
                opts["cursor_mode"] = u32(cursor_mode)
            if version >= 4:
                opts["persist_mode"] = u32(PERSIST_UNTIL_REVOKED)
                token = load_restore_token()
                if token:
                    opts["restore_token"] = token
            portal_request(bus, SCREENCAST_IFACE, "SelectSources",
                           [QDBusObjectPath(session)], opts)
            # Start may show the share dialog; give the user time to answer.
            results = portal_request(bus, SCREENCAST_IFACE, "Start",
                                     [QDBusObjectPath(session), ""], {},
                                     timeout_ms=dialog_timeout_ms)
            token = results.get("restore_token")
            if token:
                save_restore_token(str(token))
            streams = parse_streams(results.get("streams"))
            if not streams:
                raise PortalError("the portal shared no screens")
        except BaseException:
            _close_portal_session(bus, session)
            raise
        return cls(bus, session, streams)

    def open_pipewire_remote(self) -> int:
        """A new PipeWire connection fd for this session (caller closes it)."""
        reply = dbus_call(self.bus, PORTAL_BUS, PORTAL_PATH, SCREENCAST_IFACE,
                          "OpenPipeWireRemote",
                          [QDBusObjectPath(self.session), {}])
        if is_error(reply) or not reply.arguments():
            raise PortalError(reply.errorMessage() or "OpenPipeWireRemote failed")
        fd = reply.arguments()[0]
        if isinstance(fd, QDBusUnixFileDescriptor):
            if not fd.isValid():
                raise PortalError("OpenPipeWireRemote returned no file descriptor")
            return os.dup(fd.fileDescriptor())
        return os.dup(int(fd))

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        _close_portal_session(self.bus, self.session)
