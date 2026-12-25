#!/usr/bin/env bash

# Launch Python GTK3 Calendar Popup
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [ -f "$SCRIPT_DIR/calendar-menu.py" ] && command -v python3 >/dev/null 2>&1; then
    exec python3 "$SCRIPT_DIR/calendar-menu.py" "$@"
elif [ -f "$HOME/.config/waybar/calendar-menu.py" ] && command -v python3 >/dev/null 2>&1; then
    exec python3 "$HOME/.config/waybar/calendar-menu.py" "$@"
fi
