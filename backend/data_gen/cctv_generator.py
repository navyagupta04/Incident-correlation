from __future__ import annotations

import json
import random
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


def _iso_ts_last_10_minutes() -> str:
    now = datetime.now(timezone.utc)
    start = now - timedelta(minutes=10)
    ts = _faker.date_time_between_dates(datetime_start=start, datetime_end=now, tzinfo=timezone.utc)
    return ts.isoformat(timespec="seconds")


def generate_cctv_alert(device: dict[str, Any]) -> dict[str, Any]:
    return {
        "camera_id": device["device_id"],
        "event": random.choice(
            [
                "MotionDetected",
                "IntrusionDetected",
                "TamperingDetected",
                "ObjectLeftBehind",
            ]
        ),
        "zone": device["zone_id"],
        "confidence": round(random.uniform(0.60, 1.00), 2),
        "frame_ts": _iso_ts_last_10_minutes(),
        "resolution": "1920x1080",
        "camera_type": "IP_CAMERA",
        "manufacturer": random.choice(["Hikvision", "Dahua", "Axis"]),
        "location_description": device["location_description"],
    }


def generate_batch(devices: list[dict[str, Any]], n: int) -> list[dict[str, Any]]:
    cctv_devices = [d for d in devices if d.get("type") == "cctv"]
    if not cctv_devices or n <= 0:
        return []
    return [generate_cctv_alert(random.choice(cctv_devices)) for _ in range(n)]
