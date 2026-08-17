from __future__ import annotations

import json
import logging
from pathlib import Path

LOGGER = logging.getLogger(__name__)

CONFIG_DIR = Path(__file__).resolve().parents[3] / "config"
if not CONFIG_DIR.exists():
    CONFIG_DIR = Path(__file__).resolve().parents[2] / "config"

ZONES_FILE = CONFIG_DIR / "zones.json"
DEVICES_FILE = CONFIG_DIR / "devices.json"

_ZONES: dict[str, dict] = {}
_DEVICES: dict[str, dict] = {}


def _read_json(path: Path) -> list[dict]:
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def reload_config() -> None:
    global _ZONES
    global _DEVICES

    zones = _read_json(ZONES_FILE)
    devices = _read_json(DEVICES_FILE)
    _ZONES = {str(zone.get("zone_id")): zone for zone in zones if zone.get("zone_id")}
    _DEVICES = {str(device.get("device_id")): device for device in devices if device.get("device_id")}


reload_config()


def enrich(canonical_dict: dict) -> dict:
    enriched = dict(canonical_dict)
    device_id = str(enriched.get("device_id", ""))
    device = _DEVICES.get(device_id)

    zone_id = None
    if device is not None:
        zone_id = device.get("zone_id")
    if not zone_id:
        zone_id = enriched.get("zone_id") or "UNKNOWN"

    zone = _ZONES.get(str(zone_id))
    if zone is None:
        LOGGER.warning("Zone not found for zone_id=%s", zone_id)
        zone_name = "UNKNOWN"
        site_code = "UNKNOWN"
        geo = {"lat": 0.0, "lng": 0.0}
    else:
        zone_name = str(zone.get("zone_name", "UNKNOWN"))
        site_code = str(zone.get("site_code", "UNKNOWN"))
        zone_geo = zone.get("geo") or {}
        geo = {
            "lat": float(zone_geo.get("lat", 0.0)),
            "lng": float(zone_geo.get("lng", 0.0)),
        }

    enriched["zone_id"] = str(zone_id)
    enriched["zone_name"] = zone_name
    enriched["site_code"] = site_code
    enriched["geo"] = geo
    enriched["geo_lat"] = geo["lat"]
    enriched["geo_lng"] = geo["lng"]
    return enriched
