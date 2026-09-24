#!/usr/bin/env bash
# Remove QuickSnipp GNOME hotkeys and restore Print to GNOME Screenshot.
set -e

SCHEMA_LIST="org.gnome.settings-daemon.plugins.media-keys"
BASE="/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings"
SLOTS=("quicksnipp" "quicksnipp-print" "quicksnipp-super" "quicksnipp-custom")

if ! command -v gsettings >/dev/null 2>&1; then
    echo "gsettings not found — nothing to do."
    exit 0
fi

for slot in "${SLOTS[@]}"; do
    path_key="${BASE}/${slot}/"
    schema_item="org.gnome.settings-daemon.plugins.media-keys.custom-keybinding:${path_key}"
    gsettings reset "$schema_item" name 2>/dev/null || true
    gsettings reset "$schema_item" command 2>/dev/null || true
    gsettings reset "$schema_item" binding 2>/dev/null || true
done

python3 - <<'PY' || true
import subprocess
raw = subprocess.check_output(
    ["gsettings", "get", "org.gnome.settings-daemon.plugins.media-keys", "custom-keybindings"],
    text=True,
).strip()
drop = {
    "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/quicksnipp/",
    "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/quicksnipp-print/",
    "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/quicksnipp-super/",
    "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/quicksnipp-custom/",
}
items = [x.strip().strip("'\"") for x in raw.strip("[]").split(",") if x.strip()]
items = [i for i in items if i and i not in drop]
out = "[" + ", ".join(f"'{i}'" for i in items) + "]"
subprocess.check_call([
    "gsettings", "set",
    "org.gnome.settings-daemon.plugins.media-keys", "custom-keybindings", out,
])
PY

ui=$(gsettings get org.gnome.shell.keybindings show-screenshot-ui 2>/dev/null || echo "[]")
if [ "$ui" = "@as []" ] || [ "$ui" = "[]" ]; then
    gsettings set org.gnome.shell.keybindings show-screenshot-ui "['Print']"
    echo "Restored Print → GNOME Screenshot UI."
fi

echo "QuickSnipp hotkeys removed."
