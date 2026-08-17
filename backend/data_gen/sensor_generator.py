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


def generate_sensor_alert(device: dict[str, Any]) -> dict[str, Any]:
    subtype = device.get("subtype")
    ts = _iso_ts_last_10_minutes()
    battery_level = random.randint(20, 100)
    zone_id = device["zone_id"]
    device_id = device["device_id"]

    if subtype == "smoke":
        value = round(random.uniform(40.0, 120.0), 1)
        return {
            "device_id": device_id,
            "type": "smoke",
            "value": value,
            "unit": "ppm",
            "threshold_breached": value > 80,
            "ts": ts,
            "battery_level": battery_level,
            "zone_id": zone_id,
            "manufacturer": "Honeywell",
            "model": "XLS-140",
        }

    value = round(random.uniform(15.0, 55.0), 1)
    return {
        "device_id": device_id,
        "type": "temperature",
        "value": value,
        "unit": "celsius",
        "threshold_breached": value > 42,
        "ts": ts,
        "battery_level": battery_level,
        "zone_id": zone_id,
        "manufacturer": "Siemens",
        "model": "QAE2164",
    }


def generate_batch(devices: list[dict[str, Any]], n: int) -> list[dict[str, Any]]:
    sensor_devices = [d for d in devices if d.get("type") == "sensor"]
    if not sensor_devices or n <= 0:
        return []
    return [generate_sensor_alert(random.choice(sensor_devices)) for _ in range(n)]
