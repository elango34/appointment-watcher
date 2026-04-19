#!/usr/bin/env python3
"""One-shot appointment watcher for GitHub Actions.

Reads last state from ./last_state.json (restored by actions/cache),
checks the clinic's slots API, sends a Telegram alert for any target
date that transitioned from unavailable to available, and writes the
new state back to ./last_state.json.
"""

import json
import os
import sys
from pathlib import Path

import requests

BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]
TARGET_URL = os.environ.get(
    "TARGET_URL", "https://skinandhaircarecentre.com/appointment"
)
TARGET_DATES = [d.strip() for d in os.environ["TARGET_DATES"].split(",") if d.strip()]

BASE = TARGET_URL.rsplit("/", 1)[0]
API_URL = f"{BASE}/get-appointment-slot"
STATE_FILE = Path("last_state.json")

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
}


def load_state():
    if not STATE_FILE.exists():
        return {}
    try:
        return json.loads(STATE_FILE.read_text())
    except Exception:
        return {}


def save_state(state):
    STATE_FILE.write_text(json.dumps(state, indent=2))


def check_dates():
    session = requests.Session()
    session.get(TARGET_URL, headers=HEADERS, timeout=30)
    r = session.get(API_URL, headers=HEADERS, timeout=30)
    r.raise_for_status()
    data = r.json()
    slots_map = data.get("slots", {}) or {}

    result = {}
    for date in TARGET_DATES:
        slot_list = slots_map.get(date)
        if not slot_list:
            result[date] = {"status": "unavailable", "count": 0}
        else:
            result[date] = {"status": "available", "count": len(slot_list)}
    return result


def send_telegram(message):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = {"chat_id": CHAT_ID, "text": message, "parse_mode": "HTML"}
    r = requests.post(url, json=payload, timeout=15)
    r.raise_for_status()


def main():
    print(f"Checking dates: {TARGET_DATES}")
    current = check_dates()
    previous = load_state()

    for date, info in current.items():
        prev = previous.get(date, {"status": "unavailable", "count": 0})
        print(
            f"  {date}: was {prev['status']}({prev['count']}) "
            f"-> now {info['status']}({info['count']})"
        )
        if prev["status"] != "available" and info["status"] == "available":
            msg = (
                f"<b>Appointment open</b>\n"
                f"Date: <b>{date}</b>\n"
                f"Slots: {info['count']}\n"
                f"Book: {TARGET_URL}"
            )
            send_telegram(msg)
            print(f"  -> ALERT sent for {date}")

    save_state(current)
    print("Done.")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        try:
            send_telegram(f"Watcher error: {e}")
        except Exception:
            pass
        sys.exit(1)
