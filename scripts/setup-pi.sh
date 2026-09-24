#!/usr/bin/env bash
# Raspberry Pi 5 / ARM64 helper — same repo as Intel/AMD PCs.
# Installs distro packages needed for capture on labwc / wlroots, then
# runs the normal per-user install (app menu + CLI).
set -e
cd "$(dirname "$0")/.."

arch=$(uname -m)
if [ "$arch" != "aarch64" ] && [ "$arch" != "arm64" ]; then
    echo "This helper is for 64-bit Raspberry Pi OS / Ubuntu on Pi (aarch64)."
    echo "On an Intel/AMD PC use:"
    echo "  ./install.sh"
    exit 1
fi

echo "Installing system packages (needs sudo)…"
sudo apt-get update
sudo apt-get install -y \
    python3 python3-venv python3-pip python3-pyqt6 python3-pyqt6.qtsvg \
    qt6-wayland \
    grim \
    gstreamer1.0-tools gstreamer1.0-plugins-good gstreamer1.0-pipewire \
    ffmpeg \
    curl

if apt-cache show wf-recorder >/dev/null 2>&1; then
    sudo apt-get install -y wf-recorder
else
    echo "Note: wf-recorder is not in this apt repo. Video recording needs it:"
    echo "  sudo apt install wf-recorder"
    echo "  or build https://github.com/ammen99/wf-recorder"
fi

echo
./install.sh

echo
echo "Pi setup done. Launch from the app menu or run: ./run.sh"
