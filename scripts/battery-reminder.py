#!/usr/bin/env python3
"""
Top-center battery reminder overlay for Waybar / Hyprland.
Built with GTK3 & GtkLayerShell to match the Waybar popup aesthetic.

Modes:
  high  - Shown when battery >= 90% and charging ("Unplug Charger").
  low   - Shown when battery < 30% and discharging ("Plug In Charger").
"""

import argparse
import fcntl
import json
import math
import os
import signal
import socket
import sys
import threading
import time

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GtkLayerShell", "0.1")
from gi.repository import Gdk, GLib, Gtk, GtkLayerShell

import battery as battery_helper

SOCKET_PATH = f"/tmp/waybar_battery_reminder_{os.getuid()}.sock"
STATE_DIR = os.environ.get("XDG_STATE_HOME", os.path.expanduser("~/.local/state"))
REMINDER_STATE_FILE = os.path.join(STATE_DIR, "waybar-battery-reminder.json")
REMINDER_LOCK_PATH = f"/tmp/waybar_battery_reminder_{os.getuid()}.lock"

CSS_STYLE = """
* {
    all: unset;
    font-family: 'JetBrainsMono Nerd Font', 'JetBrains Mono', 'Inter', -apple-system, sans-serif;
}

window {
    background-color: transparent;
    background: transparent;
}

.reminder-card {
    background-color: transparent;
    padding: 12px 16px;
}

.reminder-icon-box {
    min-width: 34px;
    min-height: 34px;
    border-radius: 10px;
    margin-right: 12px;
}

.reminder-icon-box.high {
    background-color: rgba(85, 230, 165, 0.14);
}

.reminder-icon-box.low {
    background-color: rgba(255, 159, 67, 0.15);
}

.reminder-icon-box.critical {
    background-color: rgba(255, 92, 92, 0.18);
}

.reminder-icon {
    font-size: 19px;
}

.reminder-icon.high {
    color: #55e6a5;
}

.reminder-icon.low {
    color: #ff9f43;
}

.reminder-icon.critical {
    color: #ff5c5c;
}

.reminder-title {
    font-size: 13.5px;
    font-weight: 700;
    color: #ffffff;
    letter-spacing: 0.2px;
}

.reminder-title.high {
    color: #55e6a5;
}

.reminder-title.low {
    color: #ff9f43;
}

.reminder-title.critical {
    color: #ff5c5c;
}

.reminder-message {
    font-size: 11px;
    font-weight: 500;
    color: #cbd5e1;
}

.close-btn {
    background-color: #252f3d;
    border: 1px solid #3a4758;
    border-radius: 9px;
    padding: 6px 12px;
    margin-left: 16px;
    color: #e2e8f0;
    font-size: 11px;
    font-weight: 700;
    transition: all 120ms ease;
}

.close-btn:hover {
    background-color: #334155;
    border-color: #52647d;
    color: #ffffff;
}

.close-btn.high:hover {
    border-color: #55e6a5;
    color: #55e6a5;
}

.close-btn.low:hover {
    border-color: #ff9f43;
    color: #ff9f43;
}

.close-btn.critical:hover {
    border-color: #ff5c5c;
    color: #ff5c5c;
}
"""

ACCENT_RGB = {
    "high": (85 / 255.0, 230 / 255.0, 165 / 255.0),
    "low": (255 / 255.0, 159 / 255.0, 67 / 255.0),
    "critical": (255 / 255.0, 92 / 255.0, 92 / 255.0),
}


def _load_state():
    try:
        with open(REMINDER_STATE_FILE, "r") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save_state(data):
    try:
        os.makedirs(os.path.dirname(REMINDER_STATE_FILE), exist_ok=True)
        tmp_path = f"{REMINDER_STATE_FILE}.tmp.{os.getpid()}"
        with open(tmp_path, "w") as f:
            json.dump(data, f)
        os.replace(tmp_path, REMINDER_STATE_FILE)
    except OSError:
        pass


def record_dismissal(mode, cap):
    lock_fd = None
    try:
        lock_fd = os.open(REMINDER_LOCK_PATH, os.O_CREAT | os.O_RDWR, 0o600)
        fcntl.flock(lock_fd, fcntl.LOCK_EX)
    except OSError:
        pass
    try:
        state = _load_state()
        now = time.time()
        if mode == "high":
            state["high_dismissed"] = True
            state["high_dismissed_at"] = now
        else:
            state["low_dismissed"] = True
            state["low_dismissed_at"] = now
            if cap is not None and cap < battery_helper.CRITICAL_BATTERY_THRESHOLD:
                state["low_critical_dismissed"] = True
        _save_state(state)
    finally:
        if lock_fd is not None:
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_UN)
                os.close(lock_fd)
            except OSError:
                pass


class BatteryReminderWindow(Gtk.Window):
    """Non-blocking top-center LayerShell reminder banner with a Close button."""

    def __init__(self, mode, percent=None, test_mode=False):
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self.mode = mode
        self.percent = percent
        self.test_mode = test_mode
        self.server_sock = None
        self._closing = False

        GtkLayerShell.init_for_window(self)
        GtkLayerShell.set_namespace(self, "waybar-battery-reminder")
        GtkLayerShell.set_layer(self, GtkLayerShell.Layer.OVERLAY)
        GtkLayerShell.set_keyboard_mode(self, GtkLayerShell.KeyboardMode.NONE)
        # Anchor only to TOP so the compositor centers the banner horizontally
        # and lets clicks pass straight through everywhere outside the card.
        GtkLayerShell.set_anchor(self, GtkLayerShell.Edge.TOP, True)
        GtkLayerShell.set_margin(self, GtkLayerShell.Edge.TOP, 42)
        GtkLayerShell.set_exclusive_zone(self, 0)

        screen = self.get_screen()
        visual = screen.get_rgba_visual()
        if visual:
            self.set_visual(visual)
        self.set_app_paintable(True)

        self.connect("draw", self.on_window_draw)
        self.connect("destroy", self._on_destroy)

        self._apply_css()
        self._build_ui()
        self._refresh_visuals()

        if not self.test_mode:
            GLib.timeout_add(2000, self._poll_battery)

    def _visual_variant(self):
        if self.mode == "high":
            return "high"
        if self.percent is not None and self.percent < battery_helper.CRITICAL_BATTERY_THRESHOLD:
            return "critical"
        return "low"

    def _apply_css(self):
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS_STYLE.encode("utf-8"))
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(),
            provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )

    def _build_ui(self):
        self.card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.card.get_style_context().add_class("reminder-card")
        self.add(self.card)

        self.icon_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        self.icon_box.get_style_context().add_class("reminder-icon-box")
        self.icon_box.set_valign(Gtk.Align.CENTER)
        self.icon_lbl = Gtk.Label(label="󰂄")
        self.icon_lbl.get_style_context().add_class("reminder-icon")
        self.icon_lbl.set_halign(Gtk.Align.CENTER)
        self.icon_lbl.set_valign(Gtk.Align.CENTER)
        self.icon_box.pack_start(self.icon_lbl, True, True, 0)
        self.card.pack_start(self.icon_box, False, False, 0)

        text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        text_box.set_valign(Gtk.Align.CENTER)
        self.title_lbl = Gtk.Label(label="", xalign=0)
        self.title_lbl.get_style_context().add_class("reminder-title")
        self.msg_lbl = Gtk.Label(label="", xalign=0)
        self.msg_lbl.get_style_context().add_class("reminder-message")
        text_box.pack_start(self.title_lbl, False, False, 0)
        text_box.pack_start(self.msg_lbl, False, False, 0)
        self.card.pack_start(text_box, True, True, 0)

        self.close_btn = Gtk.Button(label="󰅖 Close")
        self.close_btn.get_style_context().add_class("close-btn")
        self.close_btn.set_valign(Gtk.Align.CENTER)
        self.close_btn.set_can_focus(False)
        self.close_btn.connect("clicked", self._on_close_clicked)
        self.card.pack_start(self.close_btn, False, False, 0)

    def _set_variant_class(self, widget, variant):
        ctx = widget.get_style_context()
        for cls in ("high", "low", "critical"):
            ctx.remove_class(cls)
        ctx.add_class(variant)

    def _refresh_visuals(self):
        variant = self._visual_variant()
        pct_str = f"{self.percent}%" if self.percent is not None else "--%"

        if self.mode == "high":
            self.icon_lbl.set_label("󰁹")
            self.title_lbl.set_label("Unplug Charger")
            self.msg_lbl.set_label(f"Battery at {pct_str} — unplug to protect battery health")
        elif variant == "critical":
            self.icon_lbl.set_label("󰁺")
            self.title_lbl.set_label("Battery Critical — Plug In Charger")
            self.msg_lbl.set_label(f"Battery is at {pct_str} — connect charger now")
        else:
            self.icon_lbl.set_label("󰁼")
            self.title_lbl.set_label("Charge Your Device")
            self.msg_lbl.set_label(f"Battery is low ({pct_str}) — plug in your charger")

        for widget in (self.icon_box, self.icon_lbl, self.title_lbl, self.close_btn):
            self._set_variant_class(widget, variant)

        self.queue_draw()

    def on_window_draw(self, widget, cr):
        cr.set_source_rgba(0, 0, 0, 0)
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.paint()

        alloc = self.card.get_allocation()
        if alloc.width > 1 and alloc.height > 1:
            cr.set_operator(cairo.OPERATOR_OVER)
            radius = 14.0
            inset = 0.75
            x = float(alloc.x) + inset
            y = float(alloc.y) + inset
            w = float(alloc.width) - 2 * inset
            h = float(alloc.height) - 2 * inset

            cr.new_sub_path()
            cr.arc(x + w - radius, y + radius, radius, -math.pi / 2, 0)
            cr.arc(x + w - radius, y + h - radius, radius, 0, math.pi / 2)
            cr.arc(x + radius, y + h - radius, radius, math.pi / 2, math.pi)
            cr.arc(x + radius, y + radius, radius, math.pi, 3 * math.pi / 2)
            cr.close_path()

            cr.set_source_rgba(27 / 255.0, 34 / 255.0, 42 / 255.0, 0.96)
            cr.fill_preserve()

            r, g, b = ACCENT_RGB[self._visual_variant()]
            cr.set_source_rgba(r, g, b, 0.85)
            cr.set_line_width(1.5)
            cr.stroke()

        return False

    def update_state(self, mode, percent):
        self.mode = mode
        if percent is not None:
            self.percent = percent
        self._refresh_visuals()
        return False

    def _poll_battery(self):
        if self._closing:
            return False
        status, cap, _est, _en, _ef, _cyc = battery_helper.read_battery_summary()
        is_charging = status.lower() in ("charging", "full")

        if self.mode == "high":
            if not is_charging or (cap is not None and cap < battery_helper.HIGH_CHARGE_THRESHOLD - 2):
                self._dismiss(user_initiated=False)
                return False
        else:
            if is_charging or (cap is not None and cap >= battery_helper.LOW_CHARGE_THRESHOLD + 2):
                self._dismiss(user_initiated=False)
                return False

        if cap is not None and cap != self.percent:
            self.percent = cap
            self._refresh_visuals()
        return True

    def _on_close_clicked(self, _btn):
        self._dismiss(user_initiated=True)

    def _dismiss(self, user_initiated):
        if self._closing:
            return
        self._closing = True
        if user_initiated and not self.test_mode:
            record_dismissal(self.mode, self.percent)
        self._cleanup_socket()
        self.close()

    def _cleanup_socket(self):
        if self.server_sock is not None:
            try:
                self.server_sock.close()
            except OSError:
                pass
            self.server_sock = None
        if os.path.exists(SOCKET_PATH):
            try:
                os.unlink(SOCKET_PATH)
            except OSError:
                pass

    def _on_destroy(self, _widget):
        self._cleanup_socket()
        Gtk.main_quit()


def start_ipc_server(win):
    if os.path.exists(SOCKET_PATH):
        try:
            os.unlink(SOCKET_PATH)
        except OSError:
            pass

    server_sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server_sock.bind(SOCKET_PATH)
    server_sock.listen(5)
    win.server_sock = server_sock

    def listen_loop():
        while True:
            try:
                conn, _ = server_sock.accept()
                msg = conn.recv(1024).decode("utf-8", errors="ignore").strip()
                conn.close()
            except OSError:
                break

            if msg in ("close", "quit"):
                GLib.idle_add(win._dismiss, False)
                break
            if msg == "auto-close":
                if not win.test_mode:
                    GLib.idle_add(win._dismiss, False)
                    break
                continue
            if msg.startswith("update:") or msg.startswith("ping:"):
                parts = msg.split(":")
                if len(parts) >= 2 and parts[1] in ("high", "low"):
                    mode = parts[1]
                    pct = None
                    if len(parts) >= 3 and parts[2].isdigit():
                        pct = int(parts[2])
                    GLib.idle_add(win.update_state, mode, pct)

    threading.Thread(target=listen_loop, daemon=True).start()


def send_ipc(message):
    if not os.path.exists(SOCKET_PATH):
        return False
    try:
        client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        client.settimeout(0.3)
        client.connect(SOCKET_PATH)
        client.sendall((message + "\n").encode("utf-8"))
        client.close()
        return True
    except OSError:
        try:
            os.unlink(SOCKET_PATH)
        except OSError:
            pass
        return False


def parse_args():
    parser = argparse.ArgumentParser(description="Top-center battery reminder popup")
    parser.add_argument("--mode", choices=("high", "low"), default="high")
    parser.add_argument("--percent", type=int, default=None)
    parser.add_argument("--test", action="store_true", help="Do not auto-dismiss or write reminder state")
    parser.add_argument("--close", action="store_true", help="Close any active reminder popup")
    return parser.parse_args()


def main():
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    args = parse_args()

    if args.close:
        send_ipc("close")
        return

    pct = args.percent
    if pct is None:
        _status, pct, _est, _en, _ef, _cyc = battery_helper.read_battery_summary()

    # If a reminder is already open, update it instead of stacking duplicates.
    if send_ipc(f"update:{args.mode}:{pct if pct is not None else ''}"):
        return

    win = BatteryReminderWindow(mode=args.mode, percent=pct, test_mode=args.test)
    start_ipc_server(win)
    win.show_all()
    Gtk.main()


if __name__ == "__main__":
    main()
