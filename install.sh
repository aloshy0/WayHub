#!/usr/bin/env bash

# Installer for Waybar & Wofi status bar configurations
# Safely backups configurations and handles dependencies on Arch Linux

set -u

# Define colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

echo -e "${GREEN}=========================================="
echo -e "   Waybar & Wofi Configurations Installer"
echo -e "==========================================${NC}\n"

# 1. Dependency checks
dependencies=("waybar" "wofi" "nmcli" "bluetoothctl" "python3")
pkg_names=("waybar" "wofi" "networkmanager" "bluez-utils" "python")
missing_deps=()
missing_pkgs=()

for i in "${!dependencies[@]}"; do
    dep="${dependencies[$i]}"
    pkg="${pkg_names[$i]}"
    if ! command -v "$dep" >/dev/null 2>&1; then
        missing_deps+=("$dep")
        missing_pkgs+=("$pkg")
    fi
done

# Check for Python DBus, GObject, and Layer Shell dependencies if python3 is available
if command -v python3 >/dev/null 2>&1; then
    if ! python3 -c "import dbus" >/dev/null 2>&1; then
        missing_deps+=("python-dbus")
        missing_pkgs+=("python-dbus")
    fi
    if ! python3 -c "import gi" >/dev/null 2>&1; then
        missing_deps+=("python-gobject")
        missing_pkgs+=("python-gobject")
    fi
    if ! python3 -c "import gi; gi.require_version('GtkLayerShell', '0.1'); from gi.repository import GtkLayerShell" >/dev/null 2>&1; then
        missing_deps+=("gtk-layer-shell")
        missing_pkgs+=("gtk-layer-shell")
    fi
fi

if [ ${#missing_deps[@]} -ne 0 ]; then
    echo -e "${YELLOW}Detected missing dependencies:${NC}"
    for dep in "${missing_deps[@]}"; do
        echo -e "  - $dep"
    done
    echo

    # Check if we are on Arch Linux
    if [ -f /etc/arch-release ] || command -v pacman >/dev/null 2>&1; then
        read -r -p "Would you like to install the missing packages (${missing_pkgs[*]}) using pacman now? [y/N]: " choice
        case "$choice" in
            [yY][eE][sS]|[yY])
                echo -e "${YELLOW}Installing missing packages...${NC}"
                if sudo pacman -S --needed --noconfirm "${missing_pkgs[@]}"; then
                    echo -e "${GREEN}Dependencies installed successfully!${NC}\n"
                else
                    echo -e "${RED}Failed to install packages. Please install them manually.${NC}"
                    exit 1
                fi
                ;;
            *)
                echo -e "${RED}Installation aborted. Please install the required dependencies first.${NC}"
                exit 1
                ;;
        esac
    else
        echo -e "${RED}Please install the following packages manually before running this installer:${NC}"
        echo -e "  ${missing_pkgs[*]}"
        exit 1
    fi
fi

# Ensure target directories exist
mkdir -p "$HOME/.config/waybar"
mkdir -p "$HOME/.config/wofi"

# Helper function to backup and copy
safe_install() {
    local src="$1"
    local dest="$2"
    local dest_dir
    dest_dir=$(dirname "$dest")

    # If destination exists and is different from source, back it up
    if [ -f "$dest" ]; then
        if ! cmp -s "$src" "$dest"; then
            local backup_file="${dest}.$(date +%Y%m%d_%H%M%S).bak"
            echo -e "${YELLOW}Backing up existing $(basename "$dest") to $(basename "$backup_file")${NC}"
            cp "$dest" "$backup_file"
        else
            echo -e "No changes in $(basename "$dest"). Skipping backup."
        fi
    fi

    # Copy new file
    cp "$src" "$dest"
}

# 2. Install Waybar files
echo -e "${YELLOW}Installing Waybar files...${NC}"
safe_install "waybar/config.jsonc" "$HOME/.config/waybar/config.jsonc"
safe_install "waybar/config-autohide.jsonc" "$HOME/.config/waybar/config-autohide.jsonc"
safe_install "waybar/style.css" "$HOME/.config/waybar/style.css"
safe_install "waybar/style-autohide.css" "$HOME/.config/waybar/style-autohide.css"

# 3. Install scripts
echo -e "${YELLOW}Installing helper scripts...${NC}"
safe_install "scripts/wifi-menu.sh" "$HOME/.config/waybar/wifi-menu.sh"
safe_install "scripts/wifi-menu.py" "$HOME/.config/waybar/wifi-menu.py"
safe_install "scripts/bluetooth-menu.sh" "$HOME/.config/waybar/bluetooth-menu.sh"
safe_install "scripts/bluetooth-menu.py" "$HOME/.config/waybar/bluetooth-menu.py"
safe_install "scripts/audio-menu.sh" "$HOME/.config/waybar/audio-menu.sh"
safe_install "scripts/audio-menu.py" "$HOME/.config/waybar/audio-menu.py"
safe_install "scripts/brightness-menu.sh" "$HOME/.config/waybar/brightness-menu.sh"
safe_install "scripts/brightness-menu.py" "$HOME/.config/waybar/brightness-menu.py"
safe_install "scripts/bt-agent.py" "$HOME/.config/waybar/bt-agent.py"
safe_install "scripts/battery.py" "$HOME/.config/waybar/battery.py"
safe_install "scripts/battery-reminder.py" "$HOME/.config/waybar/battery-reminder.py"
safe_install "scripts/calendar-menu.sh" "$HOME/.config/waybar/calendar-menu.sh"
safe_install "scripts/calendar-menu.py" "$HOME/.config/waybar/calendar-menu.py"
safe_install "scripts/power-menu.sh" "$HOME/.config/waybar/power-menu.sh"
safe_install "scripts/power-menu.py" "$HOME/.config/waybar/power-menu.py"
safe_install "scripts/power-profile-toggle.sh" "$HOME/.config/waybar/power-profile-toggle.sh"
safe_install "scripts/toggle-mode.sh" "$HOME/.config/waybar/toggle-mode.sh"
safe_install "scripts/toggle-visibility.sh" "$HOME/.config/waybar/toggle-visibility.sh"
safe_install "scripts/launch.sh" "$HOME/.config/waybar/launch.sh"
safe_install "scripts/autohide-daemon.py" "$HOME/.config/waybar/autohide-daemon.py"
safe_install "scripts/apps-menu.sh" "$HOME/.config/waybar/apps-menu.sh"
safe_install "scripts/apps-menu.py" "$HOME/.config/waybar/apps-menu.py"
safe_install "scripts/clipboard-menu.sh" "$HOME/.config/waybar/clipboard-menu.sh"
safe_install "scripts/clipboard-menu.py" "$HOME/.config/waybar/clipboard-menu.py"
safe_install "scripts/screenshot.sh" "$HOME/.config/waybar/screenshot.sh"
safe_install "scripts/gpu-temp.sh" "$HOME/.config/waybar/gpu-temp.sh"
chmod +x "$HOME/.config/waybar/wifi-menu.sh"
chmod +x "$HOME/.config/waybar/wifi-menu.py"
chmod +x "$HOME/.config/waybar/bluetooth-menu.sh"
chmod +x "$HOME/.config/waybar/bluetooth-menu.py"
chmod +x "$HOME/.config/waybar/audio-menu.sh"
chmod +x "$HOME/.config/waybar/audio-menu.py"
chmod +x "$HOME/.config/waybar/brightness-menu.sh"
chmod +x "$HOME/.config/waybar/brightness-menu.py"
chmod +x "$HOME/.config/waybar/bt-agent.py"
chmod +x "$HOME/.config/waybar/battery.py"
chmod +x "$HOME/.config/waybar/battery-reminder.py"
chmod +x "$HOME/.config/waybar/calendar-menu.sh"
chmod +x "$HOME/.config/waybar/calendar-menu.py"
chmod +x "$HOME/.config/waybar/power-menu.sh"
chmod +x "$HOME/.config/waybar/power-menu.py"
chmod +x "$HOME/.config/waybar/power-profile-toggle.sh"
chmod +x "$HOME/.config/waybar/toggle-mode.sh"
chmod +x "$HOME/.config/waybar/toggle-visibility.sh"
chmod +x "$HOME/.config/waybar/launch.sh"
chmod +x "$HOME/.config/waybar/autohide-daemon.py"
chmod +x "$HOME/.config/waybar/apps-menu.sh"
chmod +x "$HOME/.config/waybar/apps-menu.py"
chmod +x "$HOME/.config/waybar/clipboard-menu.sh"
chmod +x "$HOME/.config/waybar/clipboard-menu.py"
chmod +x "$HOME/.config/waybar/screenshot.sh"
chmod +x "$HOME/.config/waybar/gpu-temp.sh"

# 4. Install Wofi files
echo -e "${YELLOW}Installing Wofi files...${NC}"
safe_install "wofi/config" "$HOME/.config/wofi/config"
safe_install "wofi/style.css" "$HOME/.config/wofi/style.css"

# 4.5 Install systemd user timers (24h clipboard auto-clear & 10-day screenshot cleanup)
mkdir -p "$HOME/Pictures/Screenshots"
if [ -d "systemd" ]; then
    echo -e "${YELLOW}Installing clipboard & screenshot auto-cleanup timers...${NC}"
    mkdir -p "$HOME/.config/systemd/user"
    safe_install "systemd/waybar-clipboard-prune.service" "$HOME/.config/systemd/user/waybar-clipboard-prune.service"
    safe_install "systemd/waybar-clipboard-prune.timer" "$HOME/.config/systemd/user/waybar-clipboard-prune.timer"
    safe_install "systemd/waybar-screenshot-prune.service" "$HOME/.config/systemd/user/waybar-screenshot-prune.service"
    safe_install "systemd/waybar-screenshot-prune.timer" "$HOME/.config/systemd/user/waybar-screenshot-prune.timer"
    if command -v systemctl >/dev/null 2>&1 && systemctl --user status >/dev/null 2>&1; then
        systemctl --user daemon-reload >/dev/null 2>&1 || true
        systemctl --user enable --now waybar-clipboard-prune.timer >/dev/null 2>&1 || true
        systemctl --user enable --now waybar-screenshot-prune.timer >/dev/null 2>&1 || true
    fi
fi

# 5. Optimize NetworkManager Wi-Fi profiles for auto-reconnect
if command -v nmcli >/dev/null 2>&1 && nmcli general status >/dev/null 2>&1; then
    echo -e "${YELLOW}Configuring saved Wi-Fi profiles for auto-reconnect...${NC}"
    while IFS= read -r conn; do
        [ -z "$conn" ] && continue
        nmcli connection modify "$conn" connection.autoconnect yes connection.autoconnect-retries 0 2>/dev/null || true
    done < <(nmcli -t -f NAME,TYPE connection show | awk -F: '$2 == "802-11-wireless" {print $1}')
fi

echo -e "\n${GREEN}Files installed successfully!${NC}"

# 6. Reload/restart Waybar if running
if pgrep -x waybar >/dev/null 2>&1; then
    echo -e "${YELLOW}Detected active Waybar process. Sending reload signal (SIGUSR2)...${NC}"
    killall -USR2 waybar
    echo -e "${GREEN}Waybar reloaded successfully!${NC}"
else
    echo -e "${YELLOW}Waybar is not currently running. Start it to see changes.${NC}"
fi

echo -e "\n${GREEN}Installation Complete!${NC}"
