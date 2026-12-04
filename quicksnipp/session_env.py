"""Desktop session helpers shared by capture and recording backends."""

from __future__ import annotations

import os
import shutil
import subprocess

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
    if any(k in d for k in keys):
        return True
    # A snap stages grim for wlroots desktops only. Its mere presence must
    # not make it win over the ScreenCast portal on other desktops.
    if in_sandbox():
        return False
    return shutil.which("grim") is not None


def virtual_desktop() -> QRect | None:
    app = QGuiApplication.instance()
    screens = app.screens() if app is not None else []
    if not screens:
        return None
    virt = screens[0].geometry()
    for s in screens[1:]:
        virt = virt.united(s.geometry())
    return virt


# --- sandboxes (snap / Flatpak) ---------------------------------------------


def in_snap() -> bool:
    return bool(os.environ.get("SNAP_NAME"))


def in_flatpak() -> bool:
    return os.path.exists("/.flatpak-info")


def in_sandbox() -> bool:
    """Strict snap or Flatpak: only portals reach the compositor.

    QUICKSNIPP_SANDBOX=1 forces the sandbox (portal) code path, to test the
    snap's behaviour from a normal checkout.
    """
    if os.environ.get("QUICKSNIPP_SANDBOX") == "1":
        return True
    return in_snap() or in_flatpak()


def desktop_file_id() -> str:
    """Must match the installed .desktop file so the dock shows our icon.

    snapd installs ``<snap>_<app>.desktop``; native installs use
    ``quicksnipp.desktop``.
    """
    if in_snap():
        return f"{os.environ['SNAP_NAME']}_quicksnipp"
    return "quicksnipp"


def real_home() -> str:
    """The user's real home (inside a snap $HOME is ~/snap/<name>/<rev>)."""
    return os.environ.get("SNAP_REAL_HOME") or os.path.expanduser("~")


def config_dir() -> str:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "quicksnipp")


def cache_dir() -> str:
    base = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    return os.path.join(base, "quicksnipp")


_USER_DIR_FALLBACK = {"PICTURES": "Pictures", "VIDEOS": "Videos"}

# The snap's `home` plug cannot read hidden files, so ~/.config/user-dirs.dirs
# may be invisible. Before falling back to English names, look for an
# existing localised folder in the real home.
_USER_DIR_LOCALISED = {
    "PICTURES": ("Pictures", "Bilder", "Images", "Imágenes", "Immagini",
                 "Imagens", "Afbeeldingen", "Obrazy", "Slike", "Картинки",
                 "Изображения", "画像", "图片", "圖片"),
    "VIDEOS": ("Videos", "Vidéos", "Vídeos", "Video", "Videók", "Wideo",
               "Filmy", "Videozapisi", "Видео", "ビデオ", "视频", "視訊",
               "Videoer", "Filmer"),
}


def _in_private_snap_home(path: str) -> bool:
    """True for paths under a snap's private $HOME (invisible to the user)."""
    if not in_snap():
        return False
    private = os.path.normpath(os.path.expanduser("~"))
    if private == os.path.normpath(real_home()):
        return False
    path = os.path.normpath(path)
    return path == private or path.startswith(private + os.sep)


def _parse_user_dirs(path: str, home: str) -> dict[str, str]:
    out: dict[str, str] = {}
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line.startswith("XDG_") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                value = value.strip().strip('"')
                value = value.replace("$HOME", home)
                out[key.strip()] = value
    except OSError:
        pass
    return out


def user_dir(kind: str) -> str:
    """XDG user folder (PICTURES, VIDEOS) in the real home, localised.

    Works natively and inside a strict snap, where xdg-user-dir would answer
    for the snap's private $HOME instead of the user's.
    """
    kind = kind.upper()
    key = f"XDG_{kind}_DIR"
    home = real_home()
    env = os.environ.get(key)
    if env and not _in_private_snap_home(env):
        return env
    if not in_sandbox():
        try:
            out = subprocess.check_output(
                ["xdg-user-dir", kind], text=True, timeout=2,
                stderr=subprocess.DEVNULL).strip()
            if out and os.path.normpath(out) != os.path.normpath(home):
                return out
        except (OSError, subprocess.SubprocessError):
            pass
    parsed = _parse_user_dirs(
        os.path.join(home, ".config", "user-dirs.dirs"), home).get(key)
    if parsed and os.path.normpath(parsed) != os.path.normpath(home):
        return parsed
    english = os.path.join(home, _USER_DIR_FALLBACK.get(kind, kind.title()))
    if not os.path.isdir(english):
        for name in _USER_DIR_LOCALISED.get(kind, ()):
            candidate = os.path.join(home, name)
            if os.path.isdir(candidate):
                return candidate
    return english
