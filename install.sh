#!/usr/bin/env bash
# Install QuickSnipp for the current user (no sudo).
# - App menu launcher + icon
# - Optional CLI command: ~/.local/bin/quicksnipp
# Safe to re-run on every device after git clone / git pull.
set -e
cd "$(dirname "$0")"
APP_DIR="$(pwd)"

chmod +x run.sh install.sh uninstall.sh scripts/*.sh 2>/dev/null || true
./scripts/ensure-venv.sh

DESKTOP_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
ICON_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps"
BIN_DIR="$HOME/.local/bin"
mkdir -p "$DESKTOP_DIR" "$ICON_DIR" "$BIN_DIR"

if [ -f "packaging/io.github.marmarart.QuickSnipp.svg" ]; then
    cp "packaging/io.github.marmarart.QuickSnipp.svg" \
       "$ICON_DIR/io.github.marmarart.QuickSnipp.svg"
fi

cat > "$DESKTOP_DIR/quicksnipp.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=QuickSnipp
Comment=Fast snipping tool — capture, annotate, copy, record (1.2.0)
Exec=$APP_DIR/run.sh %U
TryExec=$APP_DIR/run.sh
Path=$APP_DIR
Icon=io.github.marmarart.QuickSnipp
Terminal=false
Categories=Utility;Graphics;
Keywords=screenshot;snip;capture;snipping;annotate;record;video;
StartupNotify=false
StartupWMClass=quicksnipp
DBusActivatable=false
EOF
chmod +x "$DESKTOP_DIR/quicksnipp.desktop"

# Remove leftover Flatpak-style launcher from older installs.
rm -f "$DESKTOP_DIR/io.github.marmarart.QuickSnipp.desktop"

# CLI wrapper so `quicksnipp` / `quicksnipp -s` works from a terminal.
cat > "$BIN_DIR/quicksnipp" <<EOF
#!/usr/bin/env bash
exec "$APP_DIR/run.sh" "\$@"
EOF
chmod +x "$BIN_DIR/quicksnipp"

command -v update-desktop-database >/dev/null 2>&1 && \
    update-desktop-database "$DESKTOP_DIR" || true
command -v gtk-update-icon-cache >/dev/null 2>&1 && \
    gtk-update-icon-cache -f -t "${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor" || true

echo
echo "QuickSnipp is installed for this user."
echo "  App menu:  search for QuickSnipp"
echo "  Terminal:  quicksnipp    (or $APP_DIR/run.sh)"
echo "  Snip now:  quicksnipp -s"
echo
if ! echo ":$PATH:" | grep -q ":$BIN_DIR:"; then
    echo "Note: $BIN_DIR is not on your PATH yet."
    echo "  Add this to ~/.bashrc (or ~/.zshrc), then open a new terminal:"
    echo "    export PATH=\"\$HOME/.local/bin:\$PATH\""
    echo
fi
echo "Keyboard shortcut (GNOME): Settings → Keyboard → Custom Shortcuts"
echo "  Name:    QuickSnipp"
echo "  Command: $APP_DIR/run.sh -s"
echo "  Key:     Print  (or Super+Shift+S)"
echo
echo "Or bind PrintScreen + Super+Shift+S automatically (like Windows):"
echo "  ./scripts/setup-hotkey.sh"
echo "  (app does NOT need to stay open — GNOME starts it on key press)"
echo
if [ -t 0 ] && [ "${QUICKSNIPP_SKIP_HOTKEY:-}" != "1" ]; then
    printf "Bind PrintScreen + Super+Shift+S to QuickSnipp now? [y/N] "
    read -r ans || true
    case "$ans" in
        y|Y|yes|YES)
            chmod +x scripts/setup-hotkey.sh scripts/remove-hotkey.sh 2>/dev/null || true
            ./scripts/setup-hotkey.sh
            ;;
    esac
fi
echo
echo "Docs: INSTALL.md"
