#!/usr/bin/env python3
"""
Waybar Calendar Popup (inspired by tmn73/omarchy-calendar).
Built with GTK3 & GtkLayerShell to match the Waybar popup suite.

Features:
  - Two-column dark card anchored below the top bar clock
  - Month grid with ISO week numbers, event dots, and quick navigation
  - Quick-add input with natural-language date/time/type/URL parsing
  - Happening Now / Next Up meeting card with one-click Join button
  - All-Day (deadlines + checkable tasks) and Scheduled agenda sections
  - Optional .ics calendar feed sync (pure stdlib + dateutil.rrule)
  - Collapsible keyboard shortcuts legend and settings view
  - Closes immediately with Esc, clicking outside, or clicking clock again
"""

import argparse
import calendar
import datetime
import json
import math
import os
import re
import signal
import socket
import subprocess
import sys
import threading
import urllib.request
import uuid

import cairo
from dateutil import rrule as dateutil_rrule
from dateutil import tz as dateutil_tz
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GtkLayerShell", "0.1")
from gi.repository import Gdk, GLib, Gtk, GtkLayerShell, Pango

SOCKET_PATH = f"/tmp/waybar_calendar_menu_{os.getuid()}.sock"
STATE_DIR = os.environ.get("XDG_STATE_HOME", os.path.expanduser("~/.local/state"))
DATA_FILE = os.path.join(STATE_DIR, "waybar-calendar.json")

CARD_BG = (17 / 255.0, 21 / 255.0, 31 / 255.0, 0.97)
CARD_BORDER = (59 / 255.0, 71 / 255.0, 94 / 255.0, 0.95)
CARD_RADIUS = 16.0

CSS_STYLE = """
* {
    all: unset;
    font-family: 'JetBrainsMono Nerd Font', 'JetBrains Mono', 'Inter', -apple-system, sans-serif;
}

window {
    background-color: transparent;
    background: transparent;
}

.backdrop {
    background-color: transparent;
    background: transparent;
}

.cal-card {
    background-color: transparent;
    padding: 0px;
    color: #e2e8f0;
}

.left-pane {
    padding: 20px 20px 14px 20px;
    border-right: 1px solid #263042;
}

.right-pane {
    padding: 18px 20px 14px 20px;
}

/* Header */
.hero-icon {
    font-size: 26px;
    color: #f6cfa0;
    margin-right: 10px;
}

.hero-date {
    font-size: 23px;
    font-weight: 700;
    color: #f6cfa0;
    letter-spacing: -0.2px;
}

.hero-subtitle {
    font-size: 10.5px;
    font-weight: 500;
    color: #828ea3;
    letter-spacing: 0.4px;
}

.icon-btn {
    color: #828ea3;
    font-size: 15px;
    padding: 5px 8px;
    border-radius: 8px;
    border: 1px solid transparent;
    transition: all 120ms ease;
}

.icon-btn:hover {
    color: #f8fafc;
    background-color: #202838;
    border-color: #334155;
}

.icon-btn.active {
    color: #f6cfa0;
    background-color: #242c3c;
    border-color: #3b4963;
}

/* Weekday row */
.weekday-lbl {
    font-size: 9.5px;
    font-weight: 700;
    color: #6b7689;
    letter-spacing: 0.8px;
    padding: 4px 0px 6px 0px;
}

.weeknum-header {
    font-size: 9px;
    font-weight: 700;
    color: #566175;
    padding: 4px 4px 6px 0px;
}

.weeknum-lbl {
    font-size: 9.5px;
    font-weight: 500;
    color: #566175;
    min-width: 24px;
}

/* Day cells */
.day-btn {
    min-width: 38px;
    min-height: 36px;
    border-radius: 8px;
    border: 1px solid transparent;
    padding: 3px 2px 2px 2px;
    transition: background-color 100ms ease, border-color 100ms ease;
}

.day-btn:hover {
    background-color: #1e2636;
}

.day-btn.other-month .day-num {
    color: #465063;
}

.day-btn.weekend .day-num {
    color: #cbd5e1;
}

.day-btn.other-month.weekend .day-num {
    color: #3f4859;
}

.day-btn.selected {
    background-color: #212838;
    border-color: #475569;
}

.day-btn.today {
    background-color: #262938;
    border-color: #6b5e4c;
}

.day-btn.today .day-num {
    color: #f6cfa0;
    font-weight: 700;
}

.day-btn.today.selected {
    border-color: #f6cfa0;
}

.day-num {
    font-size: 12px;
    font-weight: 600;
    color: #e2e8f0;
}

.dot-row {
    min-height: 5px;
}

.dot-meeting {
    color: #7aa2f7;
    font-size: 6px;
}

.dot-deadline {
    color: #ff5c5c;
    font-size: 6px;
}

.dot-task {
    color: #f5b971;
    font-size: 6px;
}

.dot-done {
    color: #55e6a5;
    font-size: 6px;
}

.dot-spacer {
    color: transparent;
    font-size: 6px;
}

/* Month nav */
.month-nav-row {
    margin-top: 8px;
    padding-top: 8px;
    border-top: 1px solid #222b3b;
}

.nav-arrow {
    color: #828ea3;
    font-size: 14px;
    font-weight: 700;
    padding: 4px 10px;
    border-radius: 7px;
}

.nav-arrow:hover {
    color: #f8fafc;
    background-color: #202838;
}

.month-label {
    color: #cbd5e1;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 1.8px;
    padding: 4px 10px;
    border-radius: 7px;
}

.month-label:hover {
    color: #f6cfa0;
    background-color: #1e2636;
}

/* Shortcuts */
.shortcuts-toggle {
    margin-top: 8px;
    padding: 4px 6px;
    border-radius: 6px;
    color: #748096;
    font-size: 9.5px;
    font-weight: 700;
    letter-spacing: 1.2px;
}

.shortcuts-toggle:hover {
    color: #cbd5e1;
    background-color: #1c2433;
}

.shortcuts-box {
    margin-top: 6px;
    padding: 8px 10px;
    background-color: #171d29;
    border: 1px solid #273145;
    border-radius: 9px;
}

.shortcut-desc {
    font-size: 9.5px;
    color: #94a3b8;
}

.keycap {
    font-size: 9px;
    font-weight: 700;
    color: #cbd5e1;
    background-color: #202838;
    border: 1px solid #354156;
    border-radius: 5px;
    padding: 1px 5px;
}

/* Quick add */
.quick-add-box {
    background-color: #161c28;
    border: 1px solid #334057;
    border-radius: 10px;
    padding: 7px 10px;
}

.quick-add-box.focused {
    border-color: #7aa2f7;
}

.quick-add-plus {
    color: #748096;
    font-size: 13px;
    margin-right: 8px;
}

.quick-add-entry {
    color: #f1f5f9;
    font-size: 11.5px;
    caret-color: #f6cfa0;
}

.quick-add-hint {
    font-size: 9.5px;
    color: #7aa2f7;
    margin-top: 4px;
    margin-left: 4px;
}

/* Next Up / Happening Now card */
.nextup-card {
    background-color: #23283b;
    border: 1px solid #363e5c;
    border-radius: 11px;
    padding: 12px 14px;
    margin-top: 12px;
}

.nextup-card.live {
    background-color: #282438;
    border-color: #5b4c7a;
}

.nextup-eyebrow {
    font-size: 9px;
    font-weight: 700;
    letter-spacing: 1.4px;
    color: #94a3b8;
}

.nextup-eyebrow.live {
    color: #f6cfa0;
}

.nextup-title {
    font-size: 14px;
    font-weight: 700;
    color: #ffffff;
    margin-top: 2px;
}

.nextup-meta {
    font-size: 10px;
    color: #9aa5b8;
    margin-top: 2px;
}

.join-btn {
    background-color: #7c7ae6;
    color: #0f1320;
    font-size: 11px;
    font-weight: 700;
    border-radius: 8px;
    padding: 7px 13px;
    margin-left: 10px;
}

.join-btn:hover {
    background-color: #9492f0;
}

.join-btn-sm {
    background-color: rgba(124, 122, 230, 0.2);
    border: 1px solid #6b68d6;
    color: #c4c2ff;
    font-size: 9.5px;
    font-weight: 700;
    border-radius: 6px;
    padding: 3px 8px;
    margin-left: 6px;
}

.join-btn-sm:hover {
    background-color: #7c7ae6;
    color: #0f1320;
}

/* Agenda headers */
.day-summary-header {
    font-size: 9.5px;
    font-weight: 700;
    color: #f6cfa0;
    letter-spacing: 1.1px;
    margin-top: 14px;
}

.day-summary-counts {
    font-size: 10px;
    color: #828ea3;
    margin-top: 2px;
    margin-bottom: 6px;
}

.section-header {
    font-size: 9.5px;
    font-weight: 700;
    color: #6b7689;
    letter-spacing: 1.3px;
    margin-top: 10px;
    margin-bottom: 6px;
}

/* Agenda items */
.agenda-row {
    padding: 6px 8px;
    border-radius: 8px;
    margin-bottom: 3px;
    border: 1px solid transparent;
}

.agenda-row:hover {
    background-color: #1b2230;
    border-color: #293347;
}

.deadline-pill {
    font-size: 8px;
    font-weight: 700;
    color: #ff6b6b;
    border: 1px solid #7f323b;
    background-color: rgba(255, 92, 92, 0.12);
    border-radius: 4px;
    padding: 2px 5px;
    margin-right: 8px;
}

.task-check-btn {
    font-size: 14px;
    color: #f5b971;
    margin-right: 8px;
    min-width: 18px;
}

.task-check-btn.done {
    color: #55e6a5;
}

.item-title {
    font-size: 12px;
    font-weight: 600;
    color: #e2e8f0;
}

.item-title.done {
    color: #64748b;
}

.item-sub {
    font-size: 9.5px;
    color: #748096;
}

.time-col {
    font-size: 10px;
    font-weight: 600;
    color: #94a3b8;
    min-width: 48px;
    margin-right: 8px;
}

.event-accent-bar {
    min-width: 3px;
    border-radius: 2px;
    margin-right: 8px;
    background-color: #7aa2f7;
}

.event-accent-bar.deadline {
    background-color: #ff5c5c;
}

.event-accent-bar.task {
    background-color: #f5b971;
}

.event-accent-bar.done {
    background-color: #55e6a5;
}

.del-btn {
    color: #4f5b70;
    font-size: 11px;
    padding: 2px 5px;
    border-radius: 5px;
    margin-left: 6px;
}

.del-btn:hover {
    color: #ff6b6b;
    background-color: rgba(255, 92, 92, 0.12);
}

.empty-state {
    font-size: 11px;
    color: #566175;
    padding: 16px 6px;
}

/* Settings pane */
.settings-title {
    font-size: 14px;
    font-weight: 700;
    color: #f8fafc;
}

.settings-label {
    font-size: 11.5px;
    font-weight: 600;
    color: #cbd5e1;
}

.settings-caption {
    font-size: 9.5px;
    color: #6b7689;
}

.settings-entry {
    background-color: #161c28;
    border: 1px solid #334057;
    border-radius: 8px;
    padding: 7px 10px;
    font-size: 11px;
    color: #f1f5f9;
}

.settings-btn {
    background-color: #202838;
    border: 1px solid #354156;
    border-radius: 8px;
    padding: 6px 12px;
    font-size: 10.5px;
    font-weight: 700;
    color: #e2e8f0;
}

.settings-btn:hover {
    background-color: #2b364c;
    border-color: #7aa2f7;
}

.settings-btn.primary {
    background-color: #7c7ae6;
    border-color: #7c7ae6;
    color: #0f1320;
}

.settings-btn.primary:hover {
    background-color: #9492f0;
}

.feed-row {
    background-color: #171d29;
    border: 1px solid #273145;
    border-radius: 8px;
    padding: 7px 10px;
}

.sync-status {
    font-size: 9.5px;
    color: #55e6a5;
}

.sync-status.error {
    color: #ff6b6b;
}

scrollbar slider {
    background-color: #2c374b;
    border-radius: 4px;
    min-width: 5px;
    min-height: 5px;
}

scrollbar slider:hover {
    background-color: #42506b;
}
"""

DEFAULT_SETTINGS = {
    "week_starts_sunday": False,
    "show_week_numbers": True,
    "use_24h": True,
}

WEEKDAY_MAP = {
    "mon": 0, "monday": 0,
    "tue": 1, "tues": 1, "tuesday": 1,
    "wed": 2, "wednesday": 2,
    "thu": 3, "thur": 3, "thurs": 3, "thursday": 3,
    "fri": 4, "friday": 4,
    "sat": 5, "saturday": 5,
    "sun": 6, "sunday": 6,
}

MONTH_MAP = {
    "jan": 1, "january": 1, "feb": 2, "february": 2,
    "mar": 3, "march": 3, "apr": 4, "april": 4,
    "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10, "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}


def load_store():
    try:
        with open(DATA_FILE, "r") as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    return {
        "events": data.get("events", []),
        "feeds": data.get("feeds", []),
        "settings": {**DEFAULT_SETTINGS, **data.get("settings", {})},
    }


def save_store(store):
    try:
        os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)
        tmp = f"{DATA_FILE}.tmp.{os.getpid()}"
        with open(tmp, "w") as f:
            json.dump(store, f, indent=2)
        os.replace(tmp, DATA_FILE)
    except OSError:
        pass


def build_demo_store(today):
    """In-memory sample events matching the preview design without altering saved data."""
    t_str = today.isoformat()
    now = datetime.datetime.now()
    s1 = now - datetime.timedelta(minutes=10)
    e1 = now + datetime.timedelta(minutes=35)
    s2 = (now + datetime.timedelta(hours=2)).replace(minute=0, second=0, microsecond=0)
    e2 = s2 + datetime.timedelta(minutes=45)
    plus1 = (today + datetime.timedelta(days=1)).isoformat()
    plus3 = (today + datetime.timedelta(days=3)).isoformat()
    minus2 = (today - datetime.timedelta(days=2)).isoformat()

    return {
        "events": [
            {
                "id": "demo-now",
                "title": "Planning with Sam",
                "date": t_str,
                "start": s1.strftime("%H:%M"),
                "end": e1.strftime("%H:%M"),
                "type": "meeting",
                "category": "Google Meet",
                "url": "https://meet.google.com",
                "done": False,
                "source": "local",
            },
            {
                "id": "demo-later",
                "title": "Design review",
                "date": t_str,
                "start": s2.strftime("%H:%M"),
                "end": e2.strftime("%H:%M"),
                "type": "meeting",
                "category": "Work",
                "url": "https://meet.google.com",
                "done": False,
                "source": "local",
            },
            {
                "id": "demo-dl",
                "title": "Quarterly report",
                "date": t_str,
                "start": None,
                "end": None,
                "type": "deadline",
                "category": "Work",
                "url": "",
                "done": False,
                "source": "local",
            },
            {
                "id": "demo-t1",
                "title": "Renew passport",
                "date": t_str,
                "start": None,
                "end": None,
                "type": "task",
                "category": "Tasks",
                "url": "",
                "done": False,
                "source": "local",
            },
            {
                "id": "demo-t2",
                "title": "Book flights",
                "date": t_str,
                "start": None,
                "end": None,
                "type": "task",
                "category": "Tasks",
                "url": "",
                "done": True,
                "source": "local",
            },
            {
                "id": "demo-d1",
                "title": "Team sync",
                "date": plus1,
                "start": "10:00",
                "end": "10:30",
                "type": "meeting",
                "category": "Work",
                "url": "https://meet.google.com",
                "done": False,
                "source": "local",
            },
            {
                "id": "demo-d2",
                "title": "Submit expenses",
                "date": plus3,
                "start": None,
                "end": None,
                "type": "deadline",
                "category": "Finance",
                "url": "",
                "done": False,
                "source": "local",
            },
            {
                "id": "demo-d3",
                "title": "Sprint retro",
                "date": minus2,
                "start": "16:00",
                "end": "17:00",
                "type": "meeting",
                "category": "Work",
                "url": "",
                "done": False,
                "source": "local",
            },
        ],
        "feeds": [],
        "settings": dict(DEFAULT_SETTINGS),
    }


def _to_24h(hour, minute, ampm):
    if ampm:
        ampm = ampm.lower()
        if ampm == "pm" and hour != 12:
            hour += 12
        elif ampm == "am" and hour == 12:
            hour = 0
    if 0 <= hour <= 23 and 0 <= minute <= 59:
        return f"{hour:02d}:{minute:02d}"
    return None


def parse_quick_add(text, default_date):
    """Parse natural-language input into an event dict, or None if empty."""
    raw = text.strip()
    if not raw:
        return None

    working = raw
    target_date = default_date
    start_time = None
    end_time = None
    url = ""
    ev_type = None
    category = ""

    # 1. Extract URL
    m_url = re.search(r"https?://\S+", working)
    if m_url:
        url = m_url.group(0).rstrip(".,;)")
        working = (working[:m_url.start()] + " " + working[m_url.end():]).strip()
        if "meet.google.com" in url:
            category = "Google Meet"
        elif "zoom.us" in url:
            category = "Zoom"
        elif "teams.microsoft" in url:
            category = "Teams"

    # 2. Extract explicit type keywords
    if re.search(r"\b(deadline|due)\b", working, re.I):
        ev_type = "deadline"
        working = re.sub(r"^\s*(deadline|due)[:\s]+", "", working, flags=re.I)
    elif re.search(r"^\s*(task|todo)[:\s]+", working, re.I):
        ev_type = "task"
        working = re.sub(r"^\s*(task|todo)[:\s]+", "", working, flags=re.I)
    elif re.search(r"\b(call|meeting|meet|sync|standup|interview|demo)\b", working, re.I):
        ev_type = "meeting"

    # 3. Extract ISO date YYYY-MM-DD
    m_iso = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", working)
    if m_iso:
        try:
            target_date = datetime.date(int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3)))
            working = (working[:m_iso.start()] + " " + working[m_iso.end():]).strip()
        except ValueError:
            pass
    elif re.search(r"\btomorrow\b|\btmrw?\b", working, re.I):
        target_date = datetime.date.today() + datetime.timedelta(days=1)
        working = re.sub(r"\b(on\s+)?(tomorrow|tmrw?)\b", " ", working, flags=re.I)
    elif re.search(r"\btoday\b", working, re.I):
        target_date = datetime.date.today()
        working = re.sub(r"\b(on\s+)?today\b", " ", working, flags=re.I)
    else:
        m_in = re.search(r"\bin\s+(\d+)\s+days?\b", working, re.I)
        if m_in:
            target_date = datetime.date.today() + datetime.timedelta(days=int(m_in.group(1)))
            working = (working[:m_in.start()] + " " + working[m_in.end():]).strip()
        else:
            # Month day (e.g. "oct 12" or "12 oct")
            month_pat = "|".join(MONTH_MAP.keys())
            m_md = re.search(rf"\b(?:on\s+)?({month_pat})\s+(\d{{1,2}})\b", working, re.I)
            m_dm = re.search(rf"\b(?:on\s+)?(\d{{1,2}})\s+({month_pat})\b", working, re.I)
            if m_md:
                month = MONTH_MAP[m_md.group(1).lower()]
                day = int(m_md.group(2))
                try:
                    cand = datetime.date(default_date.year, month, day)
                    if cand < datetime.date.today() - datetime.timedelta(days=30):
                        cand = datetime.date(default_date.year + 1, month, day)
                    target_date = cand
                    working = (working[:m_md.start()] + " " + working[m_md.end():]).strip()
                except ValueError:
                    pass
            elif m_dm:
                day = int(m_dm.group(1))
                month = MONTH_MAP[m_dm.group(2).lower()]
                try:
                    cand = datetime.date(default_date.year, month, day)
                    if cand < datetime.date.today() - datetime.timedelta(days=30):
                        cand = datetime.date(default_date.year + 1, month, day)
                    target_date = cand
                    working = (working[:m_dm.start()] + " " + working[m_dm.end():]).strip()
                except ValueError:
                    pass
            else:
                # Weekday (e.g. "next friday" or "monday")
                wd_pat = "|".join(WEEKDAY_MAP.keys())
                m_wd = re.search(rf"\b(?:on\s+)?(next\s+)?({wd_pat})\b", working, re.I)
                if m_wd:
                    target_wd = WEEKDAY_MAP[m_wd.group(2).lower()]
                    base = datetime.date.today()
                    delta = (target_wd - base.weekday()) % 7
                    if delta == 0 or m_wd.group(1):
                        delta = delta + 7 if delta == 0 or m_wd.group(1) else delta
                    target_date = base + datetime.timedelta(days=delta)
                    working = (working[:m_wd.start()] + " " + working[m_wd.end():]).strip()

    # 4. Extract time range (e.g. 9:30-10:30, 3pm-4pm, 14:00 - 15:00)
    m_range = re.search(
        r"\b(?:from\s+|at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\s*(?:[-–]|\bto\b)\s*(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b",
        working,
        re.I,
    )
    if m_range and (m_range.group(2) or m_range.group(3) or m_range.group(5) or m_range.group(6)):
        h1, min1, ap1 = int(m_range.group(1)), int(m_range.group(2) or 0), m_range.group(3)
        h2, min2, ap2 = int(m_range.group(4)), int(m_range.group(5) or 0), m_range.group(6)
        if not ap1 and ap2 and h1 <= 12:
            ap1 = ap2
        s = _to_24h(h1, min1, ap1)
        e = _to_24h(h2, min2, ap2)
        if s and e:
            start_time, end_time = s, e
            working = (working[:m_range.start()] + " " + working[m_range.end():]).strip()
    else:
        # Single time (e.g. 3pm, 14:30, at 9:15am)
        m_time = re.search(r"\b(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", working, re.I)
        if not m_time:
            m_time = re.search(r"\b(?:at\s+)?([01]?\d|2[0-3]):([0-5]\d)()\b", working, re.I)
        if m_time:
            h1, min1, ap1 = int(m_time.group(1)), int(m_time.group(2) or 0), m_time.group(3)
            s = _to_24h(h1, min1, ap1)
            if s:
                start_time = s
                sh, sm = map(int, s.split(":"))
                eh, em = divmod((sh * 60 + sm + 45) % 1440, 60)
                end_time = f"{eh:02d}:{em:02d}"
                working = (working[:m_time.start()] + " " + working[m_time.end():]).strip()

    # Clean up leftover whitespace / trailing prepositions
    title = re.sub(r"\s+", " ", working).strip()
    title = re.sub(r"\s+(at|on|by|from)$", "", title, flags=re.I).strip(" -–,")
    if not title:
        title = raw

    if ev_type is None:
        ev_type = "meeting" if (start_time or url) else "task"

    if not category:
        category = "Tasks" if ev_type == "task" else ("Deadline" if ev_type == "deadline" else "Calendar")

    return {
        "id": uuid.uuid4().hex[:10],
        "title": title,
        "date": target_date.isoformat(),
        "start": start_time,
        "end": end_time,
        "type": ev_type,
        "category": category,
        "url": url,
        "done": False,
        "source": "local",
    }


def _unfold_ics(raw_text):
    lines = raw_text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    unfolded = []
    for line in lines:
        if line.startswith((" ", "\t")) and unfolded:
            unfolded[-1] += line[1:]
        else:
            unfolded.append(line)
    return unfolded


def _parse_ics_dt(val, params):
    val = val.strip()
    local_tz = dateutil_tz.tzlocal()
    tzid = params.get("TZID")
    src_tz = dateutil_tz.gettz(tzid) if tzid else local_tz

    if re.fullmatch(r"\d{8}", val):
        return datetime.date(int(val[0:4]), int(val[4:6]), int(val[6:8])), True
    m = re.fullmatch(r"(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})(Z)?", val)
    if m:
        dt = datetime.datetime(
            int(m.group(1)), int(m.group(2)), int(m.group(3)),
            int(m.group(4)), int(m.group(5)), int(m.group(6)),
        )
        if m.group(7) == "Z":
            dt = dt.replace(tzinfo=datetime.timezone.utc).astimezone(local_tz)
        else:
            dt = dt.replace(tzinfo=src_tz).astimezone(local_tz)
        return dt, False
    return None, False


def _unescape_ics(text):
    return (
        text.replace("\\n", "\n")
        .replace("\\N", "\n")
        .replace("\\,", ",")
        .replace("\\;", ";")
        .replace("\\\\", "\\")
    )


def fetch_and_parse_ics(feed_name, url_or_path):
    """Fetch and parse a local or HTTP(S) .ics feed for a 6-month window."""
    src = url_or_path.strip()
    if src.startswith("webcal://"):
        src = "https://" + src[len("webcal://"):]

    if src.startswith(("http://", "https://")):
        req = urllib.request.Request(src, headers={"User-Agent": "waybar-calendar/1.0"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    else:
        path = os.path.expanduser(src.removeprefix("file://"))
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            raw = f.read()

    today = datetime.date.today()
    win_start = today - datetime.timedelta(days=60)
    win_end = today + datetime.timedelta(days=150)

    events = []
    cur = None
    for line in _unfold_ics(raw):
        if line == "BEGIN:VEVENT":
            cur = {}
            continue
        if line == "END:VEVENT" and cur is not None:
            dt_info = cur.get("DTSTART")
            if dt_info:
                start_obj, is_all_day = dt_info
                end_info = cur.get("DTEND")
                end_obj = end_info[0] if end_info else None
                title = _unescape_ics(cur.get("SUMMARY", ("Untitled", {}))[0]).strip()
                desc = _unescape_ics(cur.get("DESCRIPTION", ("", {}))[0])
                loc = _unescape_ics(cur.get("LOCATION", ("", {}))[0])
                ev_url = cur.get("URL", ("", {}))[0].strip()
                if not ev_url:
                    m_url = re.search(
                        r"https?://(?:meet\.google\.com|[\w.-]*zoom\.us|teams\.microsoft\.com|cal\.com)/\S+",
                        f"{loc} {desc}",
                    )
                    if m_url:
                        ev_url = m_url.group(0).rstrip(".,;)>")

                uid = cur.get("UID", (uuid.uuid4().hex, {}))[0]
                rrule_str = cur.get("RRULE", (None, {}))[0]
                occurrences = []
                if rrule_str:
                    try:
                        base_dt = (
                            datetime.datetime.combine(start_obj, datetime.time.min)
                            if is_all_day
                            else start_obj.replace(tzinfo=None)
                        )
                        rule = dateutil_rrule.rrulestr(rrule_str, dtstart=base_dt, ignoretz=True)
                        rs = datetime.datetime.combine(win_start, datetime.time.min)
                        re_ = datetime.datetime.combine(win_end, datetime.time.max)
                        occurrences = list(rule.between(rs, re_, inc=True))[:60]
                    except Exception:
                        occurrences = []
                if not occurrences:
                    ev_date = start_obj if is_all_day else start_obj.date()
                    if win_start <= ev_date <= win_end:
                        occurrences = [
                            datetime.datetime.combine(ev_date, datetime.time.min)
                            if is_all_day
                            else start_obj.replace(tzinfo=None)
                        ]

                duration = None
                if not is_all_day and end_obj is not None:
                    duration = end_obj - start_obj

                for occ in occurrences:
                    s_str = None if is_all_day else occ.strftime("%H:%M")
                    e_str = None
                    if not is_all_day and duration is not None:
                        e_dt = occ + duration
                        e_str = e_dt.strftime("%H:%M")
                    events.append({
                        "id": f"ics-{feed_name}-{uid}-{occ.date().isoformat()}",
                        "title": title,
                        "date": occ.date().isoformat(),
                        "start": s_str,
                        "end": e_str,
                        "type": "meeting" if not is_all_day else "task",
                        "category": feed_name or "Calendar",
                        "url": ev_url,
                        "done": False,
                        "source": f"feed:{feed_name}",
                    })
            cur = None
            continue
        if cur is not None and ":" in line:
            key_part, val = line.split(":", 1)
            segs = key_part.split(";")
            key = segs[0].upper()
            params = {}
            for seg in segs[1:]:
                if "=" in seg:
                    pk, pv = seg.split("=", 1)
                    params[pk.upper()] = pv
            if key in ("DTSTART", "DTEND"):
                parsed = _parse_ics_dt(val, params)
                if parsed[0] is not None:
                    cur[key] = parsed
            elif key in ("SUMMARY", "DESCRIPTION", "LOCATION", "URL", "UID", "RRULE"):
                cur[key] = (val, params)
    return events


def format_time(hhmm, use_24h=True):
    if not hhmm:
        return ""
    if use_24h:
        return hhmm
    try:
        h, m = map(int, hhmm.split(":"))
        suffix = "AM" if h < 12 else "PM"
        h12 = h % 12 or 12
        return f"{h12}:{m:02d} {suffix}"
    except Exception:
        return hhmm


def _open_url(url):
    if not url:
        return
    try:
        subprocess.Popen(
            ["xdg-open", url],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError:
        pass


class CalendarPopup(Gtk.Window):
    """Omarchy-inspired two-column Waybar calendar popup."""

    def __init__(self, demo_mode=False):
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self.demo_mode = demo_mode
        self.today = datetime.date.today()
        self.selected_date = self.today
        self.view_year = self.today.year
        self.view_month = self.today.month
        self.show_shortcuts = False
        self.show_settings = False
        self.sync_msg = ""
        self.sync_error = False

        if demo_mode:
            self.store = build_demo_store(self.today)
        else:
            self.store = load_store()

        GtkLayerShell.init_for_window(self)
        GtkLayerShell.set_namespace(self, "waybar-calendar-menu")
        GtkLayerShell.set_layer(self, GtkLayerShell.Layer.TOP)
        GtkLayerShell.set_keyboard_mode(self, GtkLayerShell.KeyboardMode.ON_DEMAND)
        GtkLayerShell.set_anchor(self, GtkLayerShell.Edge.TOP, True)
        GtkLayerShell.set_anchor(self, GtkLayerShell.Edge.BOTTOM, True)
        GtkLayerShell.set_anchor(self, GtkLayerShell.Edge.LEFT, True)
        GtkLayerShell.set_anchor(self, GtkLayerShell.Edge.RIGHT, True)
        GtkLayerShell.set_exclusive_zone(self, -1)

        screen = self.get_screen()
        visual = screen.get_rgba_visual()
        if visual:
            self.set_visual(visual)
        self.set_app_paintable(True)

        self.connect("draw", self.on_window_draw)
        self.connect("key-press-event", self.on_key_press)
        self.connect("destroy", self._on_destroy)
        self.server_sock = None

        self._apply_css()
        self._build_ui()
        self._refresh_all()

        # Keep the clock subtitle and Happening Now state fresh
        GLib.timeout_add(15000, self._on_clock_tick)

        # Auto-sync configured feeds in the background on open
        if not self.demo_mode and self.store.get("feeds"):
            self._sync_feeds_async()

    def _on_destroy(self, _widget):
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
        Gtk.main_quit()

    def _apply_css(self):
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS_STYLE.encode("utf-8"))
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(),
            provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )

    def on_window_draw(self, _widget, cr):
        cr.set_source_rgba(0, 0, 0, 0)
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.paint()

        if hasattr(self, "card"):
            alloc = self.card.get_allocation()
            if alloc.width > 1 and alloc.height > 1:
                cr.set_operator(cairo.OPERATOR_OVER)
                r = CARD_RADIUS
                inset = 0.75
                x = float(alloc.x) + inset
                y = float(alloc.y) + inset
                w = float(alloc.width) - 2 * inset
                h = float(alloc.height) - 2 * inset

                cr.new_sub_path()
                cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
                cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
                cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
                cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
                cr.close_path()

                cr.set_source_rgba(*CARD_BG)
                cr.fill_preserve()
                cr.set_source_rgba(*CARD_BORDER)
                cr.set_line_width(1.25)
                cr.stroke()

        return False

    def on_backdrop_clicked(self, _widget, event):
        alloc = self.card.get_allocation()
        if (
            alloc.x <= event.x <= alloc.x + alloc.width
            and alloc.y <= event.y <= alloc.y + alloc.height
        ):
            return False
        self.close()
        return True

    def on_key_press(self, _widget, event):
        key = event.keyval
        if key == Gdk.KEY_Escape:
            self.close()
            return True

        entry_focused = self.quick_entry.has_focus() or (
            hasattr(self, "feed_url_entry") and self.feed_url_entry.has_focus()
        ) or (
            hasattr(self, "feed_name_entry") and self.feed_name_entry.has_focus()
        )
        if entry_focused:
            return False

        if key == Gdk.KEY_n:
            if self.show_settings:
                self._toggle_settings()
            self.quick_entry.grab_focus()
            return True
        if key == Gdk.KEY_t:
            self._jump_today()
            return True
        if key == Gdk.KEY_question:
            self._toggle_shortcuts()
            return True
        if key in (Gdk.KEY_bracketleft, Gdk.KEY_Page_Up):
            self._shift_month(-1)
            return True
        if key in (Gdk.KEY_bracketright, Gdk.KEY_Page_Down):
            self._shift_month(1)
            return True
        if key in (Gdk.KEY_Left, Gdk.KEY_h):
            self._shift_selected_day(-1)
            return True
        if key in (Gdk.KEY_Right, Gdk.KEY_l):
            self._shift_selected_day(1)
            return True
        if key in (Gdk.KEY_Up, Gdk.KEY_k):
            self._shift_selected_day(-7)
            return True
        if key in (Gdk.KEY_Down, Gdk.KEY_j):
            self._shift_selected_day(7)
            return True
        return False

    def _build_ui(self):
        self.backdrop = Gtk.EventBox()
        self.backdrop.get_style_context().add_class("backdrop")
        self.backdrop.connect("button-press-event", self.on_backdrop_clicked)
        self.add(self.backdrop)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.backdrop.add(outer)

        self.card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.card.get_style_context().add_class("cal-card")
        self.card.set_halign(Gtk.Align.CENTER)
        self.card.set_valign(Gtk.Align.START)
        self.card.set_margin_top(40)
        self.card.set_size_request(760, 440)
        outer.pack_start(self.card, False, False, 0)

        # ---- Left Column ----
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        left.get_style_context().add_class("left-pane")
        left.set_size_request(362, -1)
        self.card.pack_start(left, False, False, 0)

        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        hero_icon = Gtk.Label(label="󰃭")
        hero_icon.get_style_context().add_class("hero-icon")
        hero_icon.set_valign(Gtk.Align.CENTER)
        header.pack_start(hero_icon, False, False, 0)

        hero_text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        hero_text.set_valign(Gtk.Align.CENTER)
        self.lbl_hero_date = Gtk.Label(label="", xalign=0)
        self.lbl_hero_date.get_style_context().add_class("hero-date")
        self.lbl_hero_sub = Gtk.Label(label="", xalign=0)
        self.lbl_hero_sub.get_style_context().add_class("hero-subtitle")
        hero_text.pack_start(self.lbl_hero_date, False, False, 0)
        hero_text.pack_start(self.lbl_hero_sub, False, False, 0)
        header.pack_start(hero_text, True, True, 0)

        self.btn_settings = Gtk.Button(label="󰒓")
        self.btn_settings.get_style_context().add_class("icon-btn")
        self.btn_settings.set_valign(Gtk.Align.CENTER)
        self.btn_settings.set_tooltip_text("Calendar settings & .ics feeds")
        self.btn_settings.set_can_focus(False)
        self.btn_settings.connect("clicked", lambda _b: self._toggle_settings())
        header.pack_start(self.btn_settings, False, False, 0)
        left.pack_start(header, False, False, 0)

        self.grid_container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.grid_container.set_margin_top(14)
        left.pack_start(self.grid_container, True, True, 0)

        nav_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        nav_row.get_style_context().add_class("month-nav-row")
        prev_btn = Gtk.Button(label="‹")
        prev_btn.get_style_context().add_class("nav-arrow")
        prev_btn.set_can_focus(False)
        prev_btn.connect("clicked", lambda _b: self._shift_month(-1))
        nav_row.pack_start(prev_btn, False, False, 0)

        self.btn_month_label = Gtk.Button(label="")
        self.btn_month_label.get_style_context().add_class("month-label")
        self.btn_month_label.set_tooltip_text("Click to jump to today (t)")
        self.btn_month_label.set_can_focus(False)
        self.btn_month_label.connect("clicked", lambda _b: self._jump_today())
        nav_row.pack_start(self.btn_month_label, True, True, 0)

        next_btn = Gtk.Button(label="›")
        next_btn.get_style_context().add_class("nav-arrow")
        next_btn.set_can_focus(False)
        next_btn.connect("clicked", lambda _b: self._shift_month(1))
        nav_row.pack_start(next_btn, False, False, 0)
        left.pack_start(nav_row, False, False, 0)

        self.btn_shortcuts = Gtk.Button()
        self.btn_shortcuts.get_style_context().add_class("shortcuts-toggle")
        self.btn_shortcuts.set_halign(Gtk.Align.START)
        self.btn_shortcuts.set_can_focus(False)
        self.btn_shortcuts.connect("clicked", lambda _b: self._toggle_shortcuts())
        left.pack_start(self.btn_shortcuts, False, False, 0)

        self.shortcuts_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.shortcuts_box.get_style_context().add_class("shortcuts-box")
        for keycap, desc in (
            ("Esc", "Close calendar"),
            ("n", "Quick-add event or task"),
            ("t", "Jump to today"),
            ("← → ↑ ↓", "Move selected day"),
            ("[ / ]", "Previous / next month"),
            ("?", "Toggle shortcuts"),
        ):
            r = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            k = Gtk.Label(label=keycap)
            k.get_style_context().add_class("keycap")
            k.set_halign(Gtk.Align.START)
            d = Gtk.Label(label=desc, xalign=0)
            d.get_style_context().add_class("shortcut-desc")
            r.pack_start(k, False, False, 0)
            r.pack_start(d, True, True, 0)
            self.shortcuts_box.pack_start(r, False, False, 0)
        left.pack_start(self.shortcuts_box, False, False, 0)

        # ---- Right Column (Stack: agenda / settings) ----
        self.right_stack = Gtk.Stack()
        self.right_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.right_stack.set_transition_duration(120)
        self.card.pack_start(self.right_stack, True, True, 0)

        # Agenda view
        agenda_pane = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        agenda_pane.get_style_context().add_class("right-pane")
        agenda_pane.set_size_request(398, -1)

        self.qa_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self.qa_box.get_style_context().add_class("quick-add-box")
        plus_lbl = Gtk.Label(label="+")
        plus_lbl.get_style_context().add_class("quick-add-plus")
        self.qa_box.pack_start(plus_lbl, False, False, 0)

        self.quick_entry = Gtk.Entry()
        self.quick_entry.get_style_context().add_class("quick-add-entry")
        self.quick_entry.set_placeholder_text("New… e.g. call with Ana tomorrow 3pm")
        self.quick_entry.connect("activate", self._on_quick_add_submit)
        self.quick_entry.connect("changed", self._on_quick_add_changed)
        self.quick_entry.connect("focus-in-event", lambda _w, _e: self.qa_box.get_style_context().add_class("focused") or False)
        self.quick_entry.connect("focus-out-event", lambda _w, _e: self.qa_box.get_style_context().remove_class("focused") or False)
        self.qa_box.pack_start(self.quick_entry, True, True, 0)

        q_key = Gtk.Label(label="?")
        q_key.get_style_context().add_class("keycap")
        n_key = Gtk.Label(label="n")
        n_key.get_style_context().add_class("keycap")
        self.qa_box.pack_start(q_key, False, False, 0)
        self.qa_box.pack_start(n_key, False, False, 0)
        agenda_pane.pack_start(self.qa_box, False, False, 0)

        self.lbl_qa_hint = Gtk.Label(label="", xalign=0)
        self.lbl_qa_hint.get_style_context().add_class("quick-add-hint")
        agenda_pane.pack_start(self.lbl_qa_hint, False, False, 0)

        self.nextup_holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        agenda_pane.pack_start(self.nextup_holder, False, False, 0)

        self.lbl_day_header = Gtk.Label(label="", xalign=0)
        self.lbl_day_header.get_style_context().add_class("day-summary-header")
        agenda_pane.pack_start(self.lbl_day_header, False, False, 0)

        self.lbl_day_counts = Gtk.Label(label="", xalign=0)
        self.lbl_day_counts.get_style_context().add_class("day-summary-counts")
        agenda_pane.pack_start(self.lbl_day_counts, False, False, 0)

        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_min_content_height(210)
        self.agenda_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        scroller.add(self.agenda_list)
        agenda_pane.pack_start(scroller, True, True, 0)

        self.right_stack.add_named(agenda_pane, "agenda")

        # Settings view
        settings_pane = self._build_settings_pane()
        self.right_stack.add_named(settings_pane, "settings")

    def _build_settings_pane(self):
        pane = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        pane.get_style_context().add_class("right-pane")
        pane.set_size_request(398, -1)

        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        title = Gtk.Label(label="Settings & Calendars", xalign=0)
        title.get_style_context().add_class("settings-title")
        top.pack_start(title, True, True, 0)
        back = Gtk.Button(label="Done")
        back.get_style_context().add_class("settings-btn")
        back.set_can_focus(False)
        back.connect("clicked", lambda _b: self._toggle_settings())
        top.pack_start(back, False, False, 0)
        pane.pack_start(top, False, False, 0)

        self.sw_sun = self._add_toggle_row(pane, "Start week on Sunday", "Show Sun–Sat instead of Mon–Sun", "week_starts_sunday")
        self.sw_wk = self._add_toggle_row(pane, "Show week numbers", "Display ISO week numbers column", "show_week_numbers")
        self.sw_24h = self._add_toggle_row(pane, "24-hour time", "Format times as 14:30 instead of 2:30 PM", "use_24h")

        lbl_feed = Gtk.Label(label="ICS CALENDAR FEEDS (GOOGLE / ICLOUD / FILE)", xalign=0)
        lbl_feed.get_style_context().add_class("section-header")
        pane.pack_start(lbl_feed, False, False, 0)

        self.feed_name_entry = Gtk.Entry()
        self.feed_name_entry.get_style_context().add_class("settings-entry")
        self.feed_name_entry.set_placeholder_text("Name (e.g. Google Work)")
        pane.pack_start(self.feed_name_entry, False, False, 0)

        url_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.feed_url_entry = Gtk.Entry()
        self.feed_url_entry.get_style_context().add_class("settings-entry")
        self.feed_url_entry.set_placeholder_text("https://... .ics or ~/path/cal.ics")
        url_row.pack_start(self.feed_url_entry, True, True, 0)
        add_btn = Gtk.Button(label="Add")
        add_btn.get_style_context().add_class("settings-btn")
        add_btn.get_style_context().add_class("primary")
        add_btn.set_can_focus(False)
        add_btn.connect("clicked", self._on_add_feed)
        url_row.pack_start(add_btn, False, False, 0)
        pane.pack_start(url_row, False, False, 0)

        self.feeds_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        pane.pack_start(self.feeds_box, True, True, 0)

        bottom = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.lbl_sync_status = Gtk.Label(label="", xalign=0)
        self.lbl_sync_status.get_style_context().add_class("sync-status")
        self.lbl_sync_status.set_ellipsize(Pango.EllipsizeMode.END)
        bottom.pack_start(self.lbl_sync_status, True, True, 0)
        sync_btn = Gtk.Button(label="Sync now")
        sync_btn.get_style_context().add_class("settings-btn")
        sync_btn.set_can_focus(False)
        sync_btn.connect("clicked", lambda _b: self._sync_feeds_async())
        bottom.pack_start(sync_btn, False, False, 0)
        pane.pack_start(bottom, False, False, 0)
        return pane

    def _add_toggle_row(self, parent, label, caption, key):
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        txt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        l1 = Gtk.Label(label=label, xalign=0)
        l1.get_style_context().add_class("settings-label")
        l2 = Gtk.Label(label=caption, xalign=0)
        l2.get_style_context().add_class("settings-caption")
        txt.pack_start(l1, False, False, 0)
        txt.pack_start(l2, False, False, 0)
        row.pack_start(txt, True, True, 0)

        btn = Gtk.Button(label="ON" if self.store["settings"].get(key) else "OFF")
        btn.get_style_context().add_class("settings-btn")
        if self.store["settings"].get(key):
            btn.get_style_context().add_class("primary")
        btn.set_can_focus(False)
        btn.connect("clicked", lambda b, k=key: self._toggle_setting(k, b))
        row.pack_start(btn, False, False, 0)
        parent.pack_start(row, False, False, 0)
        return btn

    def _toggle_setting(self, key, btn):
        val = not bool(self.store["settings"].get(key, False))
        self.store["settings"][key] = val
        btn.set_label("ON" if val else "OFF")
        ctx = btn.get_style_context()
        if val:
            ctx.add_class("primary")
        else:
            ctx.remove_class("primary")
        if not self.demo_mode:
            save_store(self.store)
        self._refresh_all()

    def _toggle_settings(self):
        self.show_settings = not self.show_settings
        ctx = self.btn_settings.get_style_context()
        if self.show_settings:
            ctx.add_class("active")
            self.right_stack.set_visible_child_name("settings")
            self._rebuild_feeds_list()
        else:
            ctx.remove_class("active")
            self.right_stack.set_visible_child_name("agenda")

    def _toggle_shortcuts(self):
        self.show_shortcuts = not self.show_shortcuts
        self._refresh_shortcuts_visibility()

    def _refresh_shortcuts_visibility(self):
        arrow = "▾" if self.show_shortcuts else "▸"
        self.btn_shortcuts.set_label(f"{arrow} SHORTCUTS")
        self.shortcuts_box.set_visible(self.show_shortcuts)

    def _on_add_feed(self, _btn):
        name = self.feed_name_entry.get_text().strip() or "Calendar"
        url = self.feed_url_entry.get_text().strip()
        if not url:
            return
        self.store.setdefault("feeds", []).append({"name": name, "url": url})
        self.feed_name_entry.set_text("")
        self.feed_url_entry.set_text("")
        if not self.demo_mode:
            save_store(self.store)
        self._rebuild_feeds_list()
        self._sync_feeds_async()

    def _remove_feed(self, idx):
        feeds = self.store.get("feeds", [])
        if 0 <= idx < len(feeds):
            removed = feeds.pop(idx)
            src_tag = f"feed:{removed['name']}"
            self.store["events"] = [e for e in self.store["events"] if e.get("source") != src_tag]
            if not self.demo_mode:
                save_store(self.store)
            self._rebuild_feeds_list()
            self._refresh_all()

    def _rebuild_feeds_list(self):
        for child in self.feeds_box.get_children():
            self.feeds_box.remove(child)
        feeds = self.store.get("feeds", [])
        if not feeds:
            empty = Gtk.Label(label="No external feeds added yet.", xalign=0)
            empty.get_style_context().add_class("settings-caption")
            self.feeds_box.pack_start(empty, False, False, 0)
        else:
            for idx, feed in enumerate(feeds):
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                row.get_style_context().add_class("feed-row")
                info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
                n_lbl = Gtk.Label(label=feed["name"], xalign=0)
                n_lbl.get_style_context().add_class("settings-label")
                u_lbl = Gtk.Label(label=feed["url"], xalign=0)
                u_lbl.get_style_context().add_class("settings-caption")
                u_lbl.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
                info.pack_start(n_lbl, False, False, 0)
                info.pack_start(u_lbl, False, False, 0)
                row.pack_start(info, True, True, 0)
                rm = Gtk.Button(label="󰅖")
                rm.get_style_context().add_class("del-btn")
                rm.set_can_focus(False)
                rm.connect("clicked", lambda _b, i=idx: self._remove_feed(i))
                row.pack_start(rm, False, False, 0)
                self.feeds_box.pack_start(row, False, False, 0)
        self.lbl_sync_status.set_label(self.sync_msg)
        s_ctx = self.lbl_sync_status.get_style_context()
        if self.sync_error:
            s_ctx.add_class("error")
        else:
            s_ctx.remove_class("error")
        self.feeds_box.show_all()

    def _sync_feeds_async(self):
        feeds = list(self.store.get("feeds", []))
        if not feeds:
            return
        self.sync_msg = "Syncing…"
        self.sync_error = False
        if hasattr(self, "lbl_sync_status"):
            self.lbl_sync_status.set_label(self.sync_msg)

        def worker():
            imported = []
            errors = []
            for feed in feeds:
                try:
                    imported.extend(fetch_and_parse_ics(feed["name"], feed["url"]))
                except Exception as exc:
                    errors.append(f"{feed['name']}: {exc}")

            def apply():
                locals_only = [e for e in self.store["events"] if e.get("source", "local") == "local"]
                self.store["events"] = locals_only + imported
                if not self.demo_mode:
                    save_store(self.store)
                if errors:
                    self.sync_msg = f"Error: {errors[0]}"
                    self.sync_error = True
                else:
                    self.sync_msg = f"Synced {len(imported)} events from {len(feeds)} feed(s)"
                    self.sync_error = False
                self._rebuild_feeds_list()
                self._refresh_all()
                return False

            GLib.idle_add(apply)

        threading.Thread(target=worker, daemon=True).start()

    def _on_quick_add_changed(self, entry):
        text = entry.get_text().strip()
        if not text:
            self.lbl_qa_hint.set_label("")
            self.lbl_qa_hint.set_visible(False)
            return
        parsed = parse_quick_add(text, self.selected_date)
        if not parsed:
            self.lbl_qa_hint.set_visible(False)
            return
        d = datetime.date.fromisoformat(parsed["date"])
        parts = [d.strftime("%b %d")]
        if parsed["start"]:
            parts.append(format_time(parsed["start"], self.store["settings"].get("use_24h", True)))
        parts.append(parsed["type"].capitalize())
        self.lbl_qa_hint.set_label("↳ " + " · ".join(parts) + "   (Enter to add)")
        self.lbl_qa_hint.set_visible(True)

    def _on_quick_add_submit(self, entry):
        parsed = parse_quick_add(entry.get_text(), self.selected_date)
        if not parsed:
            return
        self.store["events"].append(parsed)
        if not self.demo_mode:
            save_store(self.store)
        entry.set_text("")
        self.lbl_qa_hint.set_visible(False)
        d = datetime.date.fromisoformat(parsed["date"])
        self.selected_date = d
        self.view_year, self.view_month = d.year, d.month
        self._refresh_all()

    def _toggle_task_done(self, ev_id):
        for ev in self.store["events"]:
            if ev["id"] == ev_id:
                ev["done"] = not ev.get("done", False)
                break
        if not self.demo_mode:
            save_store(self.store)
        self._refresh_all()

    def _delete_event(self, ev_id):
        self.store["events"] = [e for e in self.store["events"] if e["id"] != ev_id]
        if not self.demo_mode:
            save_store(self.store)
        self._refresh_all()

    def _select_date(self, d):
        self.selected_date = d
        self.view_year, self.view_month = d.year, d.month
        self._refresh_all()

    def _shift_selected_day(self, delta_days):
        self._select_date(self.selected_date + datetime.timedelta(days=delta_days))

    def _shift_month(self, delta):
        month = self.view_month + delta
        year = self.view_year
        while month < 1:
            month += 12
            year -= 1
        while month > 12:
            month -= 12
            year += 1
        self.view_year = year
        self.view_month = month
        self._refresh_all()

    def _jump_today(self):
        self.today = datetime.date.today()
        self._select_date(self.today)

    def _on_clock_tick(self):
        self.today = datetime.date.today()
        self._refresh_hero()
        self._refresh_nextup()
        return True

    def _events_by_date(self):
        by_date = {}
        for ev in self.store.get("events", []):
            by_date.setdefault(ev["date"], []).append(ev)
        return by_date

    def _refresh_all(self):
        self._refresh_hero()
        self._refresh_month_grid()
        self._refresh_shortcuts_visibility()
        self._refresh_nextup()
        self._refresh_agenda()
        self.show_all()
        if not self.show_shortcuts:
            self.shortcuts_box.set_visible(False)
        if not self.lbl_qa_hint.get_text():
            self.lbl_qa_hint.set_visible(False)

    def _refresh_hero(self):
        use_24h = self.store["settings"].get("use_24h", True)
        now = datetime.datetime.now()
        time_str = now.strftime("%H:%M") if use_24h else now.strftime("%I:%M %p").lstrip("0")
        week_num = self.selected_date.isocalendar()[1]
        self.lbl_hero_date.set_label(self.selected_date.strftime("%B %-d"))
        self.lbl_hero_sub.set_label(f"{self.selected_date.strftime('%A')} · {time_str} · week {week_num}")
        self.btn_month_label.set_label(datetime.date(self.view_year, self.view_month, 1).strftime("%B %Y").upper())

    def _refresh_month_grid(self):
        for child in self.grid_container.get_children():
            self.grid_container.remove(child)

        week_sun = self.store["settings"].get("week_starts_sunday", False)
        show_wk = self.store["settings"].get("show_week_numbers", True)
        first_wd = 6 if week_sun else 0
        cal = calendar.Calendar(firstweekday=first_wd)
        weeks = cal.monthdatescalendar(self.view_year, self.view_month)
        while len(weeks) < 6:
            last_day = weeks[-1][-1]
            weeks.append([last_day + datetime.timedelta(days=i + 1) for i in range(7)])

        grid = Gtk.Grid()
        grid.set_column_spacing(3)
        grid.set_row_spacing(3)

        col_offset = 1 if show_wk else 0
        if show_wk:
            w_hdr = Gtk.Label(label="W")
            w_hdr.get_style_context().add_class("weeknum-header")
            grid.attach(w_hdr, 0, 0, 1, 1)

        day_names = ["SUN", "MON", "TUE", "WED", "THU", "FRI", "SAT"] if week_sun else ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]
        for c, name in enumerate(day_names):
            lbl = Gtk.Label(label=name)
            lbl.get_style_context().add_class("weekday-lbl")
            grid.attach(lbl, c + col_offset, 0, 1, 1)

        by_date = self._events_by_date()
        for r, week in enumerate(weeks, start=1):
            if show_wk:
                wk_lbl = Gtk.Label(label=str(week[3].isocalendar()[1]))
                wk_lbl.get_style_context().add_class("weeknum-lbl")
                wk_lbl.set_valign(Gtk.Align.CENTER)
                grid.attach(wk_lbl, 0, r, 1, 1)

            for c, d in enumerate(week):
                btn = Gtk.Button()
                btn.get_style_context().add_class("day-btn")
                btn.set_can_focus(False)
                ctx = btn.get_style_context()
                if d.month != self.view_month:
                    ctx.add_class("other-month")
                if d.weekday() >= 5:
                    ctx.add_class("weekend")
                if d == self.today:
                    ctx.add_class("today")
                if d == self.selected_date:
                    ctx.add_class("selected")

                box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
                box.set_halign(Gtk.Align.CENTER)
                box.set_valign(Gtk.Align.CENTER)
                num_lbl = Gtk.Label(label=str(d.day))
                num_lbl.get_style_context().add_class("day-num")
                box.pack_start(num_lbl, False, False, 0)

                dot_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
                dot_row.get_style_context().add_class("dot-row")
                dot_row.set_halign(Gtk.Align.CENTER)
                day_evs = by_date.get(d.isoformat(), [])
                if day_evs:
                    for ev in day_evs[:4]:
                        dot = Gtk.Label(label="●")
                        if ev.get("done"):
                            dot.get_style_context().add_class("dot-done")
                        elif ev.get("type") == "deadline":
                            dot.get_style_context().add_class("dot-deadline")
                        elif ev.get("type") == "task":
                            dot.get_style_context().add_class("dot-task")
                        else:
                            dot.get_style_context().add_class("dot-meeting")
                        dot_row.pack_start(dot, False, False, 0)
                else:
                    sp = Gtk.Label(label="●")
                    sp.get_style_context().add_class("dot-spacer")
                    dot_row.pack_start(sp, False, False, 0)

                box.pack_start(dot_row, False, False, 0)
                btn.add(box)
                btn.connect("clicked", lambda _b, day=d: self._select_date(day))
                grid.attach(btn, c + col_offset, r, 1, 1)

        self.grid_container.pack_start(grid, False, False, 0)

    def _find_next_meeting(self):
        today_str = self.today.isoformat()
        now_min = datetime.datetime.now().hour * 60 + datetime.datetime.now().minute
        candidates = []
        for ev in self.store.get("events", []):
            if ev["date"] != today_str or not ev.get("start"):
                continue
            try:
                sh, sm = map(int, ev["start"].split(":"))
                s_min = sh * 60 + sm
                if ev.get("end"):
                    eh, em = map(int, ev["end"].split(":"))
                    e_min = eh * 60 + em
                else:
                    e_min = s_min + 45
                if e_min >= now_min:
                    is_live = s_min <= now_min <= e_min
                    candidates.append((0 if is_live else 1, s_min, is_live, ev))
            except Exception:
                continue
        if not candidates:
            return None, False
        candidates.sort(key=lambda x: (x[0], x[1]))
        return candidates[0][3], candidates[0][2]

    def _refresh_nextup(self):
        for child in self.nextup_holder.get_children():
            self.nextup_holder.remove(child)

        ev, is_live = self._find_next_meeting()
        if not ev:
            return

        use_24h = self.store["settings"].get("use_24h", True)
        card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        card.get_style_context().add_class("nextup-card")
        if is_live:
            card.get_style_context().add_class("live")

        info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        info.set_valign(Gtk.Align.CENTER)
        eye = Gtk.Label(label="HAPPENING NOW" if is_live else "UP NEXT", xalign=0)
        eye.get_style_context().add_class("nextup-eyebrow")
        if is_live:
            eye.get_style_context().add_class("live")
        t_lbl = Gtk.Label(label=ev["title"], xalign=0)
        t_lbl.get_style_context().add_class("nextup-title")
        t_lbl.set_ellipsize(Pango.EllipsizeMode.END)

        start_fmt = format_time(ev["start"], use_24h)
        end_fmt = format_time(ev.get("end"), use_24h)
        span = f"{start_fmt}–{end_fmt}" if end_fmt else start_fmt
        cat = ev.get("category") or ""
        meta_lbl = Gtk.Label(label=f"{span} · {cat}" if cat else span, xalign=0)
        meta_lbl.get_style_context().add_class("nextup-meta")
        info.pack_start(eye, False, False, 0)
        info.pack_start(t_lbl, False, False, 0)
        info.pack_start(meta_lbl, False, False, 0)
        card.pack_start(info, True, True, 0)

        if ev.get("url"):
            join_btn = Gtk.Button(label="󰕧 Join")
            join_btn.get_style_context().add_class("join-btn")
            join_btn.set_valign(Gtk.Align.CENTER)
            join_btn.set_can_focus(False)
            join_btn.connect("clicked", lambda _b, u=ev["url"]: _open_url(u))
            card.pack_start(join_btn, False, False, 0)

        self.nextup_holder.pack_start(card, False, False, 0)
        self.nextup_holder.show_all()

    def _refresh_agenda(self):
        for child in self.agenda_list.get_children():
            self.agenda_list.remove(child)

        day_evs = [e for e in self.store.get("events", []) if e["date"] == self.selected_date.isoformat()]
        all_day = [e for e in day_evs if not e.get("start")]
        scheduled = sorted([e for e in day_evs if e.get("start")], key=lambda e: e["start"])

        prefix = "TODAY" if self.selected_date == self.today else (
            "TOMORROW" if self.selected_date == self.today + datetime.timedelta(days=1) else "SELECTED"
        )
        self.lbl_day_header.set_label(f"{prefix} · {self.selected_date.strftime('%A, %B %-d').upper()}")

        meetings = len(scheduled)
        deadlines = sum(1 for e in all_day if e.get("type") == "deadline")
        tasks = sum(1 for e in all_day if e.get("type") == "task" and not e.get("done"))
        done = sum(1 for e in all_day if e.get("done"))
        counts = []
        if meetings:
            counts.append(f"{meetings} meeting{'s' if meetings != 1 else ''}")
        if deadlines:
            counts.append(f"{deadlines} deadline{'s' if deadlines != 1 else ''}")
        if tasks:
            counts.append(f"{tasks} task{'s' if tasks != 1 else ''}")
        if done:
            counts.append(f"{done} done")
        self.lbl_day_counts.set_label(" · ".join(counts) if counts else "No events scheduled")

        if all_day:
            sec = Gtk.Label(label=f"ALL DAY · {len(all_day)}", xalign=0)
            sec.get_style_context().add_class("section-header")
            self.agenda_list.pack_start(sec, False, False, 0)
            for ev in sorted(all_day, key=lambda e: (e.get("done", False), 0 if e.get("type") == "deadline" else 1)):
                self.agenda_list.pack_start(self._build_all_day_row(ev), False, False, 0)

        sec_s = Gtk.Label(label=f"SCHEDULED · {len(scheduled)}", xalign=0)
        sec_s.get_style_context().add_class("section-header")
        self.agenda_list.pack_start(sec_s, False, False, 0)

        if scheduled:
            for ev in scheduled:
                self.agenda_list.pack_start(self._build_scheduled_row(ev), False, False, 0)
        else:
            empty = Gtk.Label(label="Nothing scheduled — press n to add one", xalign=0)
            empty.get_style_context().add_class("empty-state")
            self.agenda_list.pack_start(empty, False, False, 0)

    def _build_all_day_row(self, ev):
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        row.get_style_context().add_class("agenda-row")
        is_done = bool(ev.get("done"))

        if ev.get("type") == "deadline":
            pill = Gtk.Label(label="DEADLINE")
            pill.get_style_context().add_class("deadline-pill")
            pill.set_valign(Gtk.Align.START)
            pill.set_margin_top(2)
            row.pack_start(pill, False, False, 0)
        else:
            chk = Gtk.Button(label="󰄳" if is_done else "󰝦")
            chk.get_style_context().add_class("task-check-btn")
            if is_done:
                chk.get_style_context().add_class("done")
            chk.set_valign(Gtk.Align.START)
            chk.set_can_focus(False)
            chk.connect("clicked", lambda _b, eid=ev["id"]: self._toggle_task_done(eid))
            row.pack_start(chk, False, False, 0)

        txt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        t_lbl = Gtk.Label(xalign=0)
        t_lbl.get_style_context().add_class("item-title")
        if is_done:
            t_lbl.get_style_context().add_class("done")
            t_lbl.set_markup(f"<s>{GLib.markup_escape_text(ev['title'])}</s>")
        else:
            t_lbl.set_label(ev["title"])
        t_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        txt.pack_start(t_lbl, False, False, 0)
        if ev.get("category"):
            c_lbl = Gtk.Label(label=ev["category"], xalign=0)
            c_lbl.get_style_context().add_class("item-sub")
            txt.pack_start(c_lbl, False, False, 0)
        row.pack_start(txt, True, True, 0)

        if ev.get("source", "local") == "local":
            del_btn = Gtk.Button(label="󰅖")
            del_btn.get_style_context().add_class("del-btn")
            del_btn.set_valign(Gtk.Align.CENTER)
            del_btn.set_can_focus(False)
            del_btn.connect("clicked", lambda _b, eid=ev["id"]: self._delete_event(eid))
            row.pack_start(del_btn, False, False, 0)
        return row

    def _build_scheduled_row(self, ev):
        use_24h = self.store["settings"].get("use_24h", True)
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        row.get_style_context().add_class("agenda-row")

        bar = Gtk.Box()
        bar.get_style_context().add_class("event-accent-bar")
        if ev.get("done"):
            bar.get_style_context().add_class("done")
        elif ev.get("type") == "deadline":
            bar.get_style_context().add_class("deadline")
        row.pack_start(bar, False, False, 0)

        t_col = Gtk.Label(label=format_time(ev["start"], use_24h), xalign=0)
        t_col.get_style_context().add_class("time-col")
        t_col.set_valign(Gtk.Align.CENTER)
        row.pack_start(t_col, False, False, 0)

        txt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        t_lbl = Gtk.Label(label=ev["title"], xalign=0)
        t_lbl.get_style_context().add_class("item-title")
        t_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        txt.pack_start(t_lbl, False, False, 0)
        sub_parts = []
        if ev.get("end"):
            sub_parts.append(f"{format_time(ev['start'], use_24h)}–{format_time(ev['end'], use_24h)}")
        if ev.get("category"):
            sub_parts.append(ev["category"])
        if sub_parts:
            c_lbl = Gtk.Label(label=" · ".join(sub_parts), xalign=0)
            c_lbl.get_style_context().add_class("item-sub")
            txt.pack_start(c_lbl, False, False, 0)
        row.pack_start(txt, True, True, 0)

        if ev.get("url"):
            join = Gtk.Button(label="Join")
            join.get_style_context().add_class("join-btn-sm")
            join.set_valign(Gtk.Align.CENTER)
            join.set_can_focus(False)
            join.connect("clicked", lambda _b, u=ev["url"]: _open_url(u))
            row.pack_start(join, False, False, 0)

        if ev.get("source", "local") == "local":
            del_btn = Gtk.Button(label="󰅖")
            del_btn.get_style_context().add_class("del-btn")
            del_btn.set_valign(Gtk.Align.CENTER)
            del_btn.set_can_focus(False)
            del_btn.connect("clicked", lambda _b, eid=ev["id"]: self._delete_event(eid))
            row.pack_start(del_btn, False, False, 0)
        return row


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
                if msg in ("toggle", "close", "quit"):
                    GLib.idle_add(win.close)
                    break
            except OSError:
                break

    threading.Thread(target=listen_loop, daemon=True).start()


def try_toggle_existing():
    if os.path.exists(SOCKET_PATH):
        try:
            client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            client.settimeout(0.3)
            client.connect(SOCKET_PATH)
            client.sendall(b"toggle\n")
            client.close()
            return True
        except OSError:
            try:
                os.unlink(SOCKET_PATH)
            except OSError:
                pass
    return False


def main():
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    parser = argparse.ArgumentParser(description="Waybar Calendar Popup")
    parser.add_argument("--demo", action="store_true", help="Open with sample events in memory (no writes)")
    parser.add_argument("--close", action="store_true", help="Close active calendar popup")
    args = parser.parse_args()

    if args.close:
        try_toggle_existing()
        return

    if try_toggle_existing():
        return

    win = CalendarPopup(demo_mode=args.demo)
    start_ipc_server(win)
    win.show_all()
    if not win.show_shortcuts:
        win.shortcuts_box.set_visible(False)
    if not win.lbl_qa_hint.get_text():
        win.lbl_qa_hint.set_visible(False)
    Gtk.main()


if __name__ == "__main__":
    main()
