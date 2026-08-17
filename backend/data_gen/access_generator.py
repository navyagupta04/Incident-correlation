from __future__ import annotations

import json
import random
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from faker import Faker

DATA_GEN_DIR = Path(__file__).resolve().parent
CONFIG_DIR = DATA_GEN_DIR.parent / "config"
DEVICES_FILE = CONFIG_DIR / "devices.json"
ZONES_FILE = CONFIG_DIR / "zones.json"

_faker = Faker()


def load_devices() -> list[dict[str, Any]]:
    with DEVICES_FILE.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def load_zones() -> list[dict[str, Any]]:
    with ZONES_FILE.open("r", encoding="utf-8") as fh:
        return json.load(fh)


_zones = load_zones()
_zone_floor_by_id = {zone["zone_id"]: zone["floor"] for zone in _zones}


def _iso_ts_last_10_minutes() -> str:
    now = datetime.now(timezone.utc)
    start = now - timedelta(minutes=10)
    ts = _faker.date_time_between_dates(datetime_start=start, datetime_end=now, tzinfo=timezone.utc)
    return ts.isoformat(timespec="seconds")


def _weighted_event_type() -> str:
    return random.choices(
        population=[
            "ACCESS_GRANTED",
            "ACCESS_DENIED",
            "DOOR_FORCED",
            "DOOR_HELD_OPEN",
            "DURESS",
        ],
        weights=[50, 20, 15, 10, 5],
        k=1,
    )[0]


def _panel_id_from_device(device_id: str) -> str:
    match = re.search(r"\d", device_id or "")
    first_digit = match.group(0) if match else "0"
    return f"PANEL-{first_digit}"


def generate_access_alert(device: dict[str, Any]) -> dict[str, Any]:
    device_id = device["device_id"]
    zone_id = device["zone_id"]
    return {
        "reader_id": device_id,
        "badge_id": f"{random.randint(0, 999999):06d}",
        "event_type": _weighted_event_type(),
        "door_id": device["door_id"],
        "door_name": device["location_description"],
        "floor": _zone_floor_by_id.get(zone_id, "UNKNOWN"),
        "ts": _iso_ts_last_10_minutes(),
        "credential_type": "CARD",
        "panel_id": _panel_id_from_device(device_id),
        "site_id": "SITE-DELHI-01",
    }


def generate_batch(devices: list[dict[str, Any]], n: int) -> list[dict[str, Any]]:
    access_devices = [d for d in devices if d.get("type") == "access"]
    if not access_devices or n <= 0:
        return []
    return [generate_access_alert(random.choice(access_devices)) for _ in range(n)]
