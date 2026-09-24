#!/usr/bin/env bash
# Create/update the project virtualenv and install Python deps.
# Used by run.sh and install.sh. Safe to run multiple times.
set -e
cd "$(dirname "$0")/.."

if [ -x .venv/bin/python ] && \
   .venv/bin/python -c "from PyQt6.QtWidgets import QApplication" 2>/dev/null; then
    exit 0
fi

echo "Setting up Python environment…" >&2
arch=$(uname -m)

# Raspberry Pi / ARM: use distro PyQt6 (pip wheels are huge / slow to build).
if [ "$arch" = "aarch64" ] || [ "$arch" = "arm64" ]; then
    python3 -m venv --system-site-packages .venv 2>/dev/null \
        || python3 -m venv --system-site-packages --without-pip .venv
else
    python3 -m venv .venv 2>/dev/null || python3 -m venv --without-pip .venv
fi

if [ ! -x .venv/bin/pip ]; then
    if command -v curl >/dev/null 2>&1; then
        curl -sSL https://bootstrap.pypa.io/get-pip.py | .venv/bin/python
    else
        echo "pip is missing and curl is not installed. Install python3-pip or curl." >&2
        exit 1
    fi
fi

if .venv/bin/python -c "from PyQt6.QtWidgets import QApplication" 2>/dev/null; then
    echo "Using system PyQt6" >&2
else
    .venv/bin/pip install -r requirements.txt
fi
