"""Shared Mutter ScreenCast + PipeWire helpers for still capture and recording."""

from __future__ import annotations

from dataclasses import dataclass

from PyQt6.QtCore import QEventLoop, QObject, QRect, QTimer, pyqtSlot
from PyQt6.QtDBus import QDBus, QDBusConnection, QDBusMessage, QDBusVariant


class MutterError(RuntimeError):
    pass


def dbus_call(bus, dest, path, iface, method, args, timeout=15000):
    msg = QDBusMessage.createMethodCall(dest, path, iface, method)
    msg.setArguments(args)
    return bus.call(msg, QDBus.CallMode.Block, timeout)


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
    if reply.type() == QDBusMessage.MessageType.ErrorMessage:
        err = reply.errorName() or ""
        if "ServiceUnknown" in err or "NameHasNoOwner" in err:
            raise MutterError("mutter not available")
        raise MutterError(reply.errorMessage() or err or "CreateSession failed")
    if not reply.arguments():
        raise MutterError("CreateSession returned no path")
    session_path = str(reply.arguments()[0])

    def fail(msg: str):
        stop_session(session_path)
        raise MutterError(msg)

    opts = {
        "is-recording": QDBusVariant(True),
        "cursor-mode": QDBusVariant(1),
    }
    reply = dbus_call(
        bus, "org.gnome.Mutter.ScreenCast", session_path,
        "org.gnome.Mutter.ScreenCast.Session", "RecordArea",
        [int(rect.x()), int(rect.y()), int(rect.width()), int(rect.height()),
         opts])
    if reply.type() == QDBusMessage.MessageType.ErrorMessage or not reply.arguments():
        fail(reply.errorMessage() or "RecordArea failed")
    stream_path = str(reply.arguments()[0])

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
    if not bus.connect(None, stream_path, "org.gnome.Mutter.ScreenCast.Stream",
                       "PipeWireStreamAdded", handler.on_stream):
        fail("could not subscribe to PipeWireStreamAdded")

    reply = dbus_call(
        bus, "org.gnome.Mutter.ScreenCast", session_path,
        "org.gnome.Mutter.ScreenCast.Session", "Start", [])
    if reply.type() == QDBusMessage.MessageType.ErrorMessage:
        bus.disconnect(None, stream_path, "org.gnome.Mutter.ScreenCast.Stream",
                       "PipeWireStreamAdded", handler.on_stream)
        fail(reply.errorMessage() or "ScreenCast Start failed")

    if handler.node is None:
        QTimer.singleShot(wait_timeout_ms, handler.loop.quit)
        handler.loop.exec()
    bus.disconnect(None, stream_path, "org.gnome.Mutter.ScreenCast.Stream",
                   "PipeWireStreamAdded", handler.on_stream)
    if handler.node is None:
        fail("no PipeWire stream (timed out)")

    return MutterAreaStream(node=handler.node, session_path=session_path)
