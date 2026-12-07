#!/bin/sh
# Installs Restaurant Manager for the current user on Linux (also Raspberry Pi OS):
# a private Python environment in ~/.local/share/restaurant-manager-app, a launcher command
# `restaurant-manager` and an app-menu entry. Run from the repo folder:  sh packaging/install-linux.sh
set -eu
SRC=$(cd "$(dirname "$0")/.." && pwd)
APP=${XDG_DATA_HOME:-$HOME/.local/share}/restaurant-manager-app
BIN=$HOME/.local/bin
MENU=${XDG_DATA_HOME:-$HOME/.local/share}/applications
command -v python3 >/dev/null || { echo "python3 is needed"; exit 1; }
python3 -m venv "$APP/venv" || { echo "Install python3-venv first (Debian/Ubuntu: sudo apt install python3-venv)"; exit 1; }
"$APP/venv/bin/pip" install -q --upgrade pip
"$APP/venv/bin/pip" install -q "$SRC"
mkdir -p "$BIN" "$MENU" "$APP"
cp "$SRC/restomgr/assets/icon.png" "$APP/icon.png"
ln -sf "$APP/venv/bin/restaurant-manager" "$BIN/restaurant-manager"
cat > "$MENU/restaurant-manager.desktop" <<DESK
[Desktop Entry]
Type=Application
Name=Restaurant Manager
Comment=Orders, bills, expenses and profit
Exec=$APP/venv/bin/restaurant-manager
Icon=$APP/icon.png
Categories=Office;Finance;
StartupWMClass=restaurant-manager
DESK
echo "Installed. Start it from the app menu or run: restaurant-manager   (demo data: restaurant-manager --demo)"
echo "Your data is kept in ${XDG_DATA_HOME:-$HOME/.local/share}/restaurant-manager"
