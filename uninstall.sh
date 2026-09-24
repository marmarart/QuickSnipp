#!/usr/bin/env bash
# Remove the per-user launcher, icon, and CLI wrapper. Does not delete the repo.
set -e

DESKTOP_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
ICON_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps"
BIN_DIR="$HOME/.local/bin"

rm -f "$DESKTOP_DIR/quicksnipp.desktop"
rm -f "$DESKTOP_DIR/io.github.marmarart.QuickSnipp.desktop"
rm -f "$ICON_DIR/io.github.marmarart.QuickSnipp.svg"
rm -f "$BIN_DIR/quicksnipp"

command -v update-desktop-database >/dev/null 2>&1 && \
    update-desktop-database "$DESKTOP_DIR" || true

# Best-effort: remove GNOME PrintScreen binding if we installed it.
ROOT="$(cd "$(dirname "$0")" && pwd)"
if [ -x "$ROOT/scripts/remove-hotkey.sh" ]; then
    "$ROOT/scripts/remove-hotkey.sh" 2>/dev/null || true
fi

echo "Removed QuickSnipp from the app menu and ~/.local/bin."
echo "The project folder itself was not deleted — remove it manually if you want."
