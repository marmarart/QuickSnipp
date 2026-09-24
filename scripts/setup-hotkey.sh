#!/usr/bin/env bash
# Bind PrintScreen AND Super+Shift+S to QuickSnipp (Windows-like).
# GNOME/Ubuntu only. Safe to re-run. No sudo.
#
# Important: the app does NOT need to be running. GNOME launches
#   run.sh -s
# whenever you press the key — same idea as a desktop shortcut.
set -e
cd "$(dirname "$0")/.."
APP_DIR="$(pwd)"
CMD="$APP_DIR/run.sh -s"

if ! command -v gsettings >/dev/null 2>&1; then
    echo "gsettings not found — this helper is for GNOME (Ubuntu default)."
    echo "On KDE: System Settings → Shortcuts → Custom → Command: $CMD"
    exit 1
fi

desktop=$(echo "${XDG_CURRENT_DESKTOP:-}" | tr '[:upper:]' '[:lower:]')
if [[ "$desktop" != *gnome* ]] && [[ "${XDG_SESSION_DESKTOP:-}" != *gnome* ]]; then
    echo "This desktop does not look like GNOME ($XDG_CURRENT_DESKTOP)."
    echo "Set a custom shortcut manually to: $CMD"
    exit 1
fi

SCHEMA_LIST="org.gnome.settings-daemon.plugins.media-keys"
BASE="/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings"

# Mode:
#   (no args)           → bind BOTH Print and Super+Shift+S
#   Print               → Print only
#   '<Super><Shift>s'   → Super+Shift+S only
MODE="${1:-both}"

bind_one() {
    local slot="$1" name="$2" binding="$3"
    local path_key="${BASE}/${slot}/"
    local schema_item="org.gnome.settings-daemon.plugins.media-keys.custom-keybinding:${path_key}"

    gsettings set "$schema_item" name "$name"
    gsettings set "$schema_item" command "$CMD"
    gsettings set "$schema_item" binding "$binding"

    local list
    list=$(gsettings get "$SCHEMA_LIST" custom-keybindings)
    if [[ "$list" != *"$path_key"* ]]; then
        if [ "$list" = "@as []" ] || [ "$list" = "[]" ]; then
            gsettings set "$SCHEMA_LIST" custom-keybindings "['$path_key']"
        else
            gsettings set "$SCHEMA_LIST" custom-keybindings "${list%]*}, '$path_key']"
        fi
    fi
    echo "  ✓ $name → $binding"
}

# Free Print from GNOME's built-in screenshot UI when we take Print.
need_print=0
case "$MODE" in
    both|Print|print) need_print=1 ;;
esac
if [ "$need_print" = 1 ]; then
    current=$(gsettings get org.gnome.shell.keybindings show-screenshot-ui 2>/dev/null || echo "[]")
    if [[ "$current" == *Print* ]]; then
        gsettings set org.gnome.shell.keybindings show-screenshot-ui "[]"
        echo "Freed Print from GNOME Screenshot UI."
        echo "  (Restore with: ./scripts/remove-hotkey.sh)"
    fi
fi

echo "Binding QuickSnipp (app does not need to stay open)…"
case "$MODE" in
    both)
        bind_one "quicksnipp-print" "QuickSnipp (Print)" "Print"
        bind_one "quicksnipp-super" "QuickSnipp (Super+Shift+S)" "<Super><Shift>s"
        ;;
    Print|print)
        bind_one "quicksnipp-print" "QuickSnipp (Print)" "Print"
        ;;
    \<Super\>\<Shift\>s|"<Super><Shift>s"|super)
        bind_one "quicksnipp-super" "QuickSnipp (Super+Shift+S)" "<Super><Shift>s"
        ;;
    *)
        # Treat unknown arg as a raw GTK accelerator string.
        bind_one "quicksnipp-custom" "QuickSnipp" "$MODE"
        ;;
esac

# Remove legacy single-slot name from older script versions.
legacy="${BASE}/quicksnipp/"
list=$(gsettings get "$SCHEMA_LIST" custom-keybindings)
if [[ "$list" == *"$legacy"* ]]; then
    gsettings reset "org.gnome.settings-daemon.plugins.media-keys.custom-keybinding:${legacy}" name 2>/dev/null || true
    gsettings reset "org.gnome.settings-daemon.plugins.media-keys.custom-keybinding:${legacy}" command 2>/dev/null || true
    gsettings reset "org.gnome.settings-daemon.plugins.media-keys.custom-keybinding:${legacy}" binding 2>/dev/null || true
fi

echo
echo "Command: $CMD"
echo "Try PrintScreen and/or Super+Shift+S now."
echo "Remove later: ./scripts/remove-hotkey.sh"
