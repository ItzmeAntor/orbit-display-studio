#!/usr/bin/env sh
# Per-user install from a source checkout: ./packaging/linux/install.sh
set -e
HERE="$(cd "$(dirname "$0")/../.." && pwd)"
python3 -m pip install --user "$HERE[desktop]"
mkdir -p "$HOME/.local/share/applications"
cp "$HERE/packaging/linux/orbit-display.desktop" "$HOME/.local/share/applications/"
echo "Installed. For DDC/CI without root, see packaging/linux/45-orbit-display-i2c.rules"
