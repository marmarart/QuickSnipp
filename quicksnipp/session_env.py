"""Desktop session helpers shared by capture and recording backends."""

from __future__ import annotations

import os
import shutil

from PyQt6.QtCore import QRect
from PyQt6.QtGui import QGuiApplication


def on_wayland() -> bool:
    if os.environ.get("WAYLAND_DISPLAY"):
        return True
    if os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland":
        return True
    runtime = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    return os.path.exists(os.path.join(runtime, "wayland-0"))


def desktop_id() -> str:
    return (os.environ.get("XDG_CURRENT_DESKTOP") or "").lower()


def is_gnome() -> bool:
    return "gnome" in desktop_id()


def prefer_grim() -> bool:
    """Pi OS (labwc), Sway, Hyprland — grim talks wlr-screencopy directly."""
    if is_gnome():
        return False
    d = desktop_id()
    if "kde" in d or "plasma" in d:
        return False
    keys = ("labwc", "wayfire", "sway", "hyprland", "wlroots", "river",
            "lxqt", "lxde")
    return any(k in d for k in keys) or shutil.which("grim") is not None


def virtual_desktop() -> QRect | None:
    app = QGuiApplication.instance()
    screens = app.screens() if app is not None else []
    if not screens:
        return None
    virt = screens[0].geometry()
    for s in screens[1:]:
        virt = virt.united(s.geometry())
    return virt
