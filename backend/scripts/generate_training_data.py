from __future__ import annotations

import argparse
import itertools
import json
import math
import random
import statistics
import sys
import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from sqlalchemy import (
    BOOLEAN,
    FLOAT,
    INTEGER,
    TIMESTAMP,
    VARCHAR,
    Column,
    MetaData,
    Table,
    create_engine,
    func,
    insert,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Session


RNG = random.Random(42)
POSITIVE_CLUSTERS = 300
NEGATIVE_CLUSTERS = 200
HARD_NEGATIVE_CLUSTERS = 100
TARGET_ALERTS = 6000
BATCH_SIZE = 500

SOURCES = ("CCTV", "SENSOR", "ACCESS")
SOURCE_ORDER = {"CCTV": 0, "SENSOR": 1, "ACCESS": 2}
CCTV_TYPES = ("MOTION_DETECTED", "PERSON_DETECTED", "LOITERING", "CROWD_DETECTED", "CAMERA_TAMPER", "PERIMETER_BREACH")
SENSOR_TYPES = ("SMOKE_DETECTED", "FIRE_ALARM", "TEMPERATURE_HIGH", "DOOR_OPEN", "VIBRATION_DETECTED", "GAS_LEAK")
ACCESS_TYPES = ("ACCESS_DENIED", "ACCESS_GRANTED", "DOOR_FORCED", "TAILGATING", "BADGE_FAIL", "UNKNOWN_BADGE")
SEVERITY_NUM = {"LOW": 0, "MEDIUM": 1, "HIGH": 2, "CRITICAL": 3}

ALERT_TYPE_SOURCE: dict[str, str] = {}
for _t in CCTV_TYPES:
    ALERT_TYPE_SOURCE[_t] = "CCTV"
for _t in SENSOR_TYPES:
    ALERT_TYPE_SOURCE[_t] = "SENSOR"
for _t in ACCESS_TYPES:
    ALERT_TYPE_SOURCE[_t] = "ACCESS"


def _pair_key(left: str, right: str) -> tuple[str, str]:
    return tuple(sorted((left, right)))


SEMANTIC_SIMILARITY: dict[tuple[str, str], float] = {
    _pair_key("MOTION_DETECTED", "PERSON_DETECTED"): 0.90,
    _pair_key("MOTION_DETECTED", "LOITERING"): 0.85,
    _pair_key("PERSON_DETECTED", "LOITERING"): 0.88,
    _pair_key("PERSON_DETECTED", "PERIMETER_BREACH"): 0.80,
    _pair_key("CROWD_DETECTED", "LOITERING"): 0.82,
    _pair_key("CROWD_DETECTED", "PERIMETER_BREACH"): 0.75,
    _pair_key("CAMERA_TAMPER", "PERIMETER_BREACH"): 0.70,
    _pair_key("SMOKE_DETECTED", "FIRE_ALARM"): 0.95,
    _pair_key("FIRE_ALARM", "TEMPERATURE_HIGH"): 0.85,
    _pair_key("SMOKE_DETECTED", "TEMPERATURE_HIGH"): 0.80,
    _pair_key("GAS_LEAK", "FIRE_ALARM"): 0.78,
    _pair_key("GAS_LEAK", "SMOKE_DETECTED"): 0.75,
    _pair_key("DOOR_OPEN", "VIBRATION_DETECTED"): 0.65,
    _pair_key("ACCESS_DENIED", "BADGE_FAIL"): 0.90,
    _pair_key("ACCESS_DENIED", "DOOR_FORCED"): 0.88,
    _pair_key("ACCESS_DENIED", "UNKNOWN_BADGE"): 0.85,
    _pair_key("DOOR_FORCED", "TAILGATING"): 0.80,
    _pair_key("BADGE_FAIL", "UNKNOWN_BADGE"): 0.82,
    _pair_key("TAILGATING", "ACCESS_GRANTED"): 0.60,
    _pair_key("PERIMETER_BREACH", "ACCESS_DENIED"): 0.85,
    _pair_key("PERIMETER_BREACH", "DOOR_FORCED"): 0.88,
    _pair_key("MOTION_DETECTED", "DOOR_OPEN"): 0.75,
    _pair_key("PERSON_DETECTED", "ACCESS_DENIED"): 0.80,
    _pair_key("PERSON_DETECTED", "TAILGATING"): 0.82,
    _pair_key("LOITERING", "ACCESS_DENIED"): 0.78,
    _pair_key("CROWD_DETECTED", "DOOR_FORCED"): 0.76,
    _pair_key("FIRE_ALARM", "CAMERA_TAMPER"): 0.72,
    _pair_key("SMOKE_DETECTED", "PERIMETER_BREACH"): 0.70,
    _pair_key("VIBRATION_DETECTED", "DOOR_FORCED"): 0.85,
    _pair_key("VIBRATION_DETECTED", "PERIMETER_BREACH"): 0.78,
    _pair_key("TEMPERATURE_HIGH", "FIRE_ALARM"): 0.85,
    _pair_key("GAS_LEAK", "CAMERA_TAMPER"): 0.68,
}

CROSS_SOURCE_MERGEABLE = {
    _pair_key("PERIMETER_BREACH", "ACCESS_DENIED"),
    _pair_key("PERIMETER_BREACH", "DOOR_FORCED"),
    _pair_key("MOTION_DETECTED", "DOOR_OPEN"),
    _pair_key("PERSON_DETECTED", "ACCESS_DENIED"),
    _pair_key("PERSON_DETECTED", "TAILGATING"),
    _pair_key("LOITERING", "ACCESS_DENIED"),
    _pair_key("CROWD_DETECTED", "DOOR_FORCED"),
    _pair_key("FIRE_ALARM", "CAMERA_TAMPER"),
    _pair_key("SMOKE_DETECTED", "PERIMETER_BREACH"),
    _pair_key("VIBRATION_DETECTED", "DOOR_FORCED"),
    _pair_key("VIBRATION_DETECTED", "PERIMETER_BREACH"),
    _pair_key("TEMPERATURE_HIGH", "FIRE_ALARM"),
    _pair_key("GAS_LEAK", "CAMERA_TAMPER"),
}

ARCHETYPES: dict[str, dict[str, Any]] = {
    "INTRUSION_ATTEMPT": {"triggers": ["PERIMETER_BREACH", "ACCESS_DENIED", "DOOR_FORCED", "MOTION_DETECTED"], "spread": 20, "adjacent": False},
    "FIRE_EMERGENCY": {"triggers": ["SMOKE_DETECTED", "FIRE_ALARM", "TEMPERATURE_HIGH", "CAMERA_TAMPER"], "spread": 10, "adjacent": False},
    "TAILGATING_EVENT": {"triggers": ["TAILGATING", "PERSON_DETECTED", "ACCESS_GRANTED", "LOITERING"], "spread": 15, "adjacent": False},
    "PERIMETER_LOITERING": {"triggers": ["LOITERING", "MOTION_DETECTED", "VIBRATION_DETECTED"], "spread": 30, "adjacent": True},
    "ACCESS_ATTACK": {"triggers": ["BADGE_FAIL", "ACCESS_DENIED", "UNKNOWN_BADGE", "DOOR_FORCED"], "spread": 25, "adjacent": False},
    "CROWD_INCIDENT": {"triggers": ["CROWD_DETECTED", "LOITERING", "PERIMETER_BREACH", "ACCESS_DENIED"], "spread": 35, "adjacent": True},
    "EQUIPMENT_TAMPER": {"triggers": ["CAMERA_TAMPER", "VIBRATION_DETECTED", "DOOR_FORCED"], "spread": 20, "adjacent": False},
    "GAS_HAZARD": {"triggers": ["GAS_LEAK", "TEMPERATURE_HIGH", "FIRE_ALARM"], "spread": 15, "adjacent": False},
    "UNAUTHORIZED_ACCESS": {"triggers": ["ACCESS_DENIED", "MOTION_DETECTED", "DOOR_OPEN"], "spread": 20, "adjacent": False},
    "VANDALISM": {"triggers": ["VIBRATION_DETECTED", "CAMERA_TAMPER", "PERIMETER_BREACH"], "spread": 25, "adjacent": False},
    "SUSPICIOUS_PERSON": {"triggers": ["PERSON_DETECTED", "LOITERING", "BADGE_FAIL"], "spread": 40, "adjacent": True},
    "FALSE_ALARM_CLUSTER": {"triggers": ["MOTION_DETECTED", "DOOR_OPEN", "ACCESS_GRANTED"], "spread": 10, "adjacent": False},
}


@dataclass
class AlertRow:
    id: uuid.UUID
    incident_archetype: str
    cluster_id: int
    source_type: str
    device_id: str
    site_code: str
    zone_id: str
    alert_type: str
    severity: str
    certainty: float
    latitude: float
    longitude: float
    timestamp: datetime
    is_noise: bool


def _load_json(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def _haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * (math.sin(dl / 2.0) ** 2)
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def _time_window_score(delta_min: float) -> float:
    if delta_min <= 10:
        return 1.0
    if delta_min <= 20:
        return 0.85
    if delta_min <= 30:
        return 0.65
    if delta_min <= 45:
        return 0.45
    if delta_min <= 60:
        return 0.25
    if delta_min <= 90:
        return 0.10
    return 0.0


def _semantic_similarity(type_a: str, type_b: str) -> float:
    if type_a == type_b:
        return 1.0
    if ALERT_TYPE_SOURCE[type_a] != ALERT_TYPE_SOURCE[type_b]:
        return SEMANTIC_SIMILARITY.get(_pair_key(type_a, type_b), 0.10)
    return SEMANTIC_SIMILARITY.get(_pair_key(type_a, type_b), 0.20)


def _source_combo(src_a: str, src_b: str) -> str:
    left, right = sorted((src_a, src_b), key=lambda s: SOURCE_ORDER[s])
    return f"{left}+{right}"


def _pearson(values: list[float], labels: list[int]) -> float:
    if len(values) != len(labels) or len(values) < 2:
        return 0.0
    mean_x = statistics.fmean(values)
    mean_y = statistics.fmean(labels)
    num = sum((x - mean_x) * (y - mean_y) for x, y in zip(values, labels))
    den_x = math.sqrt(sum((x - mean_x) ** 2 for x in values))
    den_y = math.sqrt(sum((y - mean_y) ** 2 for y in labels))
    if den_x == 0.0 or den_y == 0.0:
        return 0.0
    return num / (den_x * den_y)


def _chunk(items: list[dict[str, Any]], size: int) -> list[list[dict[str, Any]]]:
    return [items[idx : idx + size] for idx in range(0, len(items), size)]


def _table_definitions(metadata: MetaData) -> tuple[Table, Table, Table]:
    synthetic_alerts = Table(
        "synthetic_alerts",
        metadata,
        Column("id", PG_UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")),
        Column("incident_archetype", VARCHAR(50), nullable=False),
        Column("cluster_id", INTEGER, nullable=False, index=True),
        Column("source_type", VARCHAR(20), nullable=False),
        Column("device_id", VARCHAR(50), nullable=False),
        Column("site_code", VARCHAR(20), nullable=False),
        Column("zone_id", VARCHAR(50), nullable=False),
        Column("alert_type", VARCHAR(50), nullable=False),
        Column("severity", VARCHAR(20), nullable=False),
        Column("certainty", FLOAT, nullable=False),
        Column("latitude", FLOAT, nullable=False),
        Column("longitude", FLOAT, nullable=False),
        Column("timestamp", TIMESTAMP(timezone=False), nullable=False),
        Column("is_noise", BOOLEAN, nullable=False, server_default=text("false")),
        schema="icre",
    )
    training_pairs = Table(
        "training_pairs",
        metadata,
        Column("id", INTEGER, primary_key=True, autoincrement=True),
        Column("alert_id_1", PG_UUID(as_uuid=True), nullable=False),
        Column("alert_id_2", PG_UUID(as_uuid=True), nullable=False),
        Column("source_1", VARCHAR(20), nullable=False),
        Column("source_2", VARCHAR(20), nullable=False),
        Column("source_combination", VARCHAR(50), nullable=False),
        Column("label", INTEGER, nullable=False),
        Column("merge_reason", VARCHAR(100), nullable=False),
        Column("incident_archetype", VARCHAR(50), nullable=False),
        Column("created_at", TIMESTAMP(timezone=False), nullable=False, server_default=func.now()),
        schema="icre",
    )
    training_features = Table(
        "training_features",
        metadata,
        Column("id", INTEGER, primary_key=True, autoincrement=True),
        Column("pair_id", INTEGER, nullable=False, index=True),
        Column("alert_id_1", PG_UUID(as_uuid=True), nullable=False),
        Column("alert_id_2", PG_UUID(as_uuid=True), nullable=False),
        Column("label", INTEGER, nullable=False),
        Column("source_combination", VARCHAR(50), nullable=False),
        Column("f_time_delta_minutes", FLOAT, nullable=False),
        Column("f_same_site", INTEGER, nullable=False),
        Column("f_same_zone", INTEGER, nullable=False),
        Column("f_zone_adjacent", INTEGER, nullable=False),
        Column("f_source_match", INTEGER, nullable=False),
        Column("f_source_complement", INTEGER, nullable=False),
        Column("f_severity_delta", FLOAT, nullable=False),
        Column("f_alert_type_match", INTEGER, nullable=False),
        Column("f_alert_type_semantic_sim", FLOAT, nullable=False),
        Column("f_distance_meters", FLOAT, nullable=False),
        Column("f_time_window_score", FLOAT, nullable=False),
        Column("f_severity_score", FLOAT, nullable=False),
        Column("f_certainty_delta", FLOAT, nullable=False),
        schema="icre",
    )
    return synthetic_alerts, training_pairs, training_features


def _build_adjacency(zones: list[dict[str, Any]]) -> dict[str, set[str]]:
    adjacency: dict[str, set[str]] = defaultdict(set)
    ids = [str(zone["zone_id"]) for zone in zones]
    by_building: dict[str, list[str]] = defaultdict(list)
    for zone in zones:
        by_building[str(zone.get("building") or "UNKNOWN")].append(str(zone["zone_id"]))
    for idx, zone_id in enumerate(ids):
        if idx > 0:
            adjacency[zone_id].add(ids[idx - 1])
        if idx + 1 < len(ids):
            adjacency[zone_id].add(ids[idx + 1])
    for zone_ids in by_building.values():
        for left, right in itertools.combinations(zone_ids, 2):
            adjacency[left].add(right)
            adjacency[right].add(left)
    return adjacency


def _pick_zone(zone_id: str, adjacency: dict[str, set[str]], allow_adjacent: bool) -> str:
    if not allow_adjacent or RNG.random() < 0.60:
        return zone_id
    adjacent = sorted(adjacency.get(zone_id, set()))
    return RNG.choice(adjacent) if adjacent else zone_id


def _choose_device(
    source: str,
    zone_id: str,
    devices_by_source_zone: dict[tuple[str, str], list[str]],
    synthetic_counters: dict[str, int],
) -> str:
    zone_options = devices_by_source_zone.get((source, zone_id), [])
    if zone_options:
        return RNG.choice(zone_options)
    source_options = [dev for (src, _z), ids in devices_by_source_zone.items() if src == source for dev in ids]
    if source_options:
        return RNG.choice(source_options)
    synthetic_counters[source] += 1
    return f"DEV_{source}_{synthetic_counters[source]:04d}"


def _certainty_for_alert(source: str, alert_type: str) -> float:
    if source == "SENSOR" and alert_type in {"FIRE_ALARM", "SMOKE_DETECTED", "GAS_LEAK"}:
        return round(RNG.uniform(0.82, 0.99), 4)
    if source == "ACCESS":
        return round(RNG.uniform(0.75, 0.99), 4)
    if source == "CCTV" and alert_type in {"MOTION_DETECTED", "LOITERING"}:
        return round(RNG.uniform(0.65, 0.90), 4)
    return round(RNG.uniform(0.70, 0.97), 4)


def _severity_for_position(index: int, total: int, archetype: str, alert_type: str) -> str:
    progression = index / max(1, total - 1)
    if archetype in {"FIRE_EMERGENCY", "GAS_HAZARD"}:
        if progression >= 0.7:
            return "CRITICAL"
        if progression >= 0.35:
            return "HIGH"
        return "MEDIUM"
    if alert_type in {"DOOR_FORCED", "PERIMETER_BREACH", "FIRE_ALARM"}:
        return "HIGH" if progression >= 0.25 else "MEDIUM"
    if progression >= 0.75:
        return "HIGH"
    if progression >= 0.35:
        return "MEDIUM"
    return "LOW"


def _feature_row(
    pair_id: int,
    a1: AlertRow,
    a2: AlertRow,
    label: int,
    zone_adjacent: int,
    adjacency: dict[str, set[str]],
) -> dict[str, Any]:
    delta_min = abs((a1.timestamp - a2.timestamp).total_seconds()) / 60.0
    same_site = int(a1.site_code == a2.site_code)
    same_zone = int(a1.zone_id == a2.zone_id)
    source_match = int(a1.source_type == a2.source_type)
    source_combination = _source_combo(a1.source_type, a2.source_type)
    source_complement = int(_pair_key(a1.alert_type, a2.alert_type) in CROSS_SOURCE_MERGEABLE)
    sev_delta = abs(SEVERITY_NUM[a1.severity] - SEVERITY_NUM[a2.severity]) / 3.0
    alert_type_match = int(a1.alert_type == a2.alert_type)
    semantic_sim = _semantic_similarity(a1.alert_type, a2.alert_type)
    severity_score = (SEVERITY_NUM[a1.severity] + SEVERITY_NUM[a2.severity]) / 6.0
    certainty_delta = abs(a1.certainty - a2.certainty)

    if same_zone:
        model_distance = RNG.uniform(10, 150)
    elif a2.zone_id in adjacency.get(a1.zone_id, set()) and same_site:
        model_distance = RNG.uniform(150, 400)
    elif same_site:
        model_distance = RNG.uniform(400, 900)
    else:
        model_distance = RNG.uniform(1500, 8000)

    return {
        "pair_id": pair_id,
        "alert_id_1": a1.id,
        "alert_id_2": a2.id,
        "label": label,
        "source_combination": source_combination,
        "f_time_delta_minutes": round(delta_min, 4),
        "f_same_site": same_site,
        "f_same_zone": same_zone,
        "f_zone_adjacent": zone_adjacent,
        "f_source_match": source_match,
        "f_source_complement": source_complement,
        "f_severity_delta": round(sev_delta, 4),
        "f_alert_type_match": alert_type_match,
        "f_alert_type_semantic_sim": round(semantic_sim, 4),
        "f_distance_meters": round(model_distance, 4),
        "f_time_window_score": round(_time_window_score(delta_min), 4),
        "f_severity_score": round(severity_score, 4),
        "f_certainty_delta": round(certainty_delta, 4),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate synthetic multi-source training data.")
    parser.add_argument("--dry-run", action="store_true", help="Generate data and print stats without inserting.")
    parser.add_argument("--reset", action="store_true", help="Truncate synthetic tables before inserting.")
    args = parser.parse_args()

    backend_root = Path(__file__).resolve().parents[1]
    if str(backend_root) not in sys.path:
        sys.path.insert(0, str(backend_root))
    load_dotenv(backend_root / ".env")

    from app.core.config import get_settings

    settings = get_settings()
    engine = create_engine(settings.database_url, future=True, pool_pre_ping=True, echo=False)

    zones = _load_json(backend_root / "config" / "zones.json")
    devices = _load_json(backend_root / "config" / "devices.json")
    zone_by_id = {str(z["zone_id"]): z for z in zones}
    zone_ids = sorted(zone_by_id.keys())
    adjacency = _build_adjacency(zones)

    devices_by_source_zone: dict[tuple[str, str], list[str]] = defaultdict(list)
    for dev in devices:
        src = str(dev.get("type", "")).strip().upper()
        if src in SOURCES and dev.get("zone_id"):
            devices_by_source_zone[(src, str(dev["zone_id"]))].append(str(dev["device_id"]))

    metadata = MetaData()
    synthetic_alerts_table, training_pairs_table, training_features_table = _table_definitions(metadata)
    with engine.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS pgcrypto"))
        conn.execute(text("CREATE SCHEMA IF NOT EXISTS icre"))
    metadata.create_all(engine, checkfirst=True)

    if args.reset and not args.dry_run:
        with engine.begin() as conn:
            conn.execute(text("TRUNCATE TABLE icre.training_features RESTART IDENTITY"))
            conn.execute(text("TRUNCATE TABLE icre.training_pairs RESTART IDENTITY"))
            conn.execute(text("TRUNCATE TABLE icre.synthetic_alerts"))

    alerts: list[AlertRow] = []
    cluster_alert_ids: dict[int, list[uuid.UUID]] = defaultdict(list)
    cluster_label: dict[int, int] = {}
    cluster_reason: dict[int, str] = {}
    cluster_archetype: dict[int, str] = {}
    cluster_kind: dict[int, str] = {}
    synthetic_counters: dict[str, int] = defaultdict(int)
    now = datetime.now().replace(microsecond=0)
    cluster_id = 1

    def append_alert(archetype: str, cid: int, site_code: str, zone_id: str, alert_type: str, ts: datetime, noise: bool = False) -> None:
        source_type = ALERT_TYPE_SOURCE[alert_type]
        device_id = _choose_device(source_type, zone_id, devices_by_source_zone, synthetic_counters)
        z = zone_by_id.get(zone_id, {})
        geo = z.get("geo") or {}
        base_lat = float(geo.get("lat", 28.6139))
        base_lng = float(geo.get("lng", 77.2090))
        lat = round(base_lat + RNG.uniform(-0.0018, 0.0018), 6)
        lng = round(base_lng + RNG.uniform(-0.0018, 0.0018), 6)
        severity = _severity_for_position(len(cluster_alert_ids[cid]), max(1, len(cluster_alert_ids[cid]) + 1), archetype, alert_type)
        row = AlertRow(
            id=uuid.uuid4(),
            incident_archetype=archetype,
            cluster_id=cid,
            source_type=source_type,
            device_id=device_id,
            site_code=site_code,
            zone_id=zone_id,
            alert_type=alert_type,
            severity=severity,
            certainty=_certainty_for_alert(source_type, alert_type),
            latitude=lat,
            longitude=lng,
            timestamp=ts,
            is_noise=noise,
        )
        alerts.append(row)
        if not noise:
            cluster_alert_ids[cid].append(row.id)

    # Positive clusters
    for _ in range(POSITIVE_CLUSTERS):
        archetype = RNG.choice(sorted(ARCHETYPES.keys()))
        tpl = ARCHETYPES[archetype]
        anchor_zone = RNG.choice(zone_ids)
        site_code = str(zone_by_id[anchor_zone].get("site_code") or "SITE-DELHI-01")
        count = RNG.randint(4, 10)
        base_ts = now - timedelta(hours=RNG.randint(0, 72), minutes=RNG.randint(0, 59))
        cluster_label[cluster_id] = 1
        cluster_reason[cluster_id] = "same physical incident"
        cluster_archetype[cluster_id] = archetype
        cluster_kind[cluster_id] = "positive"
        for _idx in range(count):
            alert_type = RNG.choice(tpl["triggers"])
            zid = _pick_zone(anchor_zone, adjacency, bool(tpl["adjacent"]))
            ts = base_ts + timedelta(minutes=RNG.uniform(0, float(tpl["spread"])))
            append_alert(archetype, cluster_id, site_code, zid, alert_type, ts, False)
        cluster_id += 1

    zone_pairs_non_adj = [(z1, z2) for z1, z2 in itertools.permutations(zone_ids, 2) if z2 not in adjacency.get(z1, set()) and z1 != z2]
    neg_modes = ("STALE_TIME", "DIFF_NON_ADJ_ZONE", "DIFF_SITE", "UNRELATED_TYPE")

    # Negative clusters
    for _ in range(NEGATIVE_CLUSTERS):
        mode = RNG.choice(neg_modes)
        z1 = RNG.choice(zone_ids)
        site1 = str(zone_by_id[z1].get("site_code") or "SITE-DELHI-01")
        ts1 = now - timedelta(hours=RNG.randint(0, 72), minutes=RNG.randint(0, 59))
        cluster_size = RNG.randint(2, 4)
        if mode == "STALE_TIME":
            t1 = RNG.choice(tuple(ALERT_TYPE_SOURCE.keys()))
            t2, z2, site2, ts2 = t1, z1, site1, ts1 + timedelta(minutes=RNG.randint(121, 360))
        elif mode == "DIFF_NON_ADJ_ZONE":
            t1, t2 = RNG.choice(tuple(ALERT_TYPE_SOURCE.keys())), RNG.choice(tuple(ALERT_TYPE_SOURCE.keys()))
            z2 = RNG.choice([pair[1] for pair in zone_pairs_non_adj if pair[0] == z1] or zone_ids)
            site2, ts2 = site1, ts1 + timedelta(minutes=RNG.uniform(0, 30))
        elif mode == "DIFF_SITE":
            t1, t2, z2 = RNG.choice(tuple(ALERT_TYPE_SOURCE.keys())), RNG.choice(tuple(ALERT_TYPE_SOURCE.keys())), z1
            site2, ts2 = "SITE-DELHI-02", ts1 + timedelta(minutes=RNG.uniform(0, 20))
        else:
            t1, t2, z2 = RNG.choice(CCTV_TYPES), RNG.choice(SENSOR_TYPES), z1
            while _semantic_similarity(t1, t2) >= 0.20:
                t1, t2 = RNG.choice(CCTV_TYPES), RNG.choice(SENSOR_TYPES)
            site2, ts2 = site1, ts1 + timedelta(minutes=RNG.uniform(0, 30))
        cluster_label[cluster_id] = 0
        cluster_reason[cluster_id] = mode
        cluster_archetype[cluster_id] = "NEGATIVE_CLUSTER"
        cluster_kind[cluster_id] = "negative"
        append_alert("NEGATIVE_CLUSTER", cluster_id, site1, z1, t1, ts1, False)
        append_alert("NEGATIVE_CLUSTER", cluster_id, site2, z2, t2, ts2, False)
        for _extra in range(max(0, cluster_size - 2)):
            etype = RNG.choice(tuple(ALERT_TYPE_SOURCE.keys()))
            ezone = RNG.choice(zone_ids)
            if mode == "DIFF_SITE":
                esite = RNG.choice([site1, site2, "SITE-DELHI-03"])
            else:
                esite = RNG.choice([site1, "SITE-DELHI-02", "SITE-DELHI-03"])
            ets = ts1 + timedelta(minutes=RNG.uniform(0, 45))
            append_alert("NEGATIVE_CLUSTER", cluster_id, esite, ezone, etype, ets, False)
        cluster_id += 1

    # Hard negatives
    for _ in range(HARD_NEGATIVE_CLUSTERS):
        z1 = RNG.choice(zone_ids)
        site = str(zone_by_id[z1].get("site_code") or "SITE-DELHI-01")
        z2 = z1 if RNG.random() < 0.85 else _pick_zone(z1, adjacency, True)
        cluster_size = RNG.randint(2, 4)
        t1, t2 = RNG.choice(tuple(ALERT_TYPE_SOURCE.keys())), RNG.choice(tuple(ALERT_TYPE_SOURCE.keys()))
        while _semantic_similarity(t1, t2) >= 0.20:
            t1, t2 = RNG.choice(tuple(ALERT_TYPE_SOURCE.keys())), RNG.choice(tuple(ALERT_TYPE_SOURCE.keys()))
        ts1 = now - timedelta(hours=RNG.randint(0, 72), minutes=RNG.randint(0, 59))
        ts2 = ts1 + timedelta(minutes=RNG.uniform(60, 85))
        cluster_label[cluster_id] = 0
        cluster_reason[cluster_id] = "HARD_NEGATIVE_BORDERLINE"
        cluster_archetype[cluster_id] = "HARD_NEGATIVE_CLUSTER"
        cluster_kind[cluster_id] = "hard_negative"
        append_alert("HARD_NEGATIVE_CLUSTER", cluster_id, site, z1, t1, ts1, False)
        append_alert("HARD_NEGATIVE_CLUSTER", cluster_id, site, z2, t2, ts2, False)
        for _extra in range(max(0, cluster_size - 2)):
            etype = RNG.choice(tuple(ALERT_TYPE_SOURCE.keys()))
            ezone = z1 if RNG.random() < 0.9 else _pick_zone(z1, adjacency, True)
            ets = ts1 + timedelta(minutes=RNG.uniform(60, 88))
            append_alert("HARD_NEGATIVE_CLUSTER", cluster_id, site, ezone, etype, ets, False)
        cluster_id += 1

    # Noise padding to 6000 alerts
    while len(alerts) < TARGET_ALERTS:
        zid = RNG.choice(zone_ids)
        site = str(zone_by_id[zid].get("site_code") or "SITE-DELHI-01")
        at = RNG.choice(tuple(ALERT_TYPE_SOURCE.keys()))
        ts = now - timedelta(hours=RNG.randint(0, 96), minutes=RNG.randint(0, 59))
        append_alert("NOISE", 0, site, zid, at, ts, True)

    alert_by_id = {a.id: a for a in alerts}
    by_cluster_alerts: dict[int, list[AlertRow]] = {
        cid: [alert_by_id[aid] for aid in ids]
        for cid, ids in cluster_alert_ids.items()
    }
    non_noise_alerts = [a for a in alerts if not a.is_noise]

    def _neg_quality_condition(feat: dict[str, Any]) -> bool:
        return bool(
            feat["f_same_site"] == 0
            or feat["f_time_delta_minutes"] > 90.0
            or (feat["f_alert_type_semantic_sim"] < 0.25 and feat["f_same_zone"] == 0)
            or feat["f_distance_meters"] > 800.0
        )

    def _hard_neg_condition(feat: dict[str, Any]) -> bool:
        spatial_close = feat["f_same_zone"] == 1 or feat["f_zone_adjacent"] == 1
        semantic_low = feat["f_alert_type_semantic_sim"] < 0.20
        temporal_border = 60.0 <= feat["f_time_delta_minutes"] <= 90.0
        return bool(spatial_close and (temporal_border or (semantic_low and feat["f_time_delta_minutes"] <= 90.0)))

    pair_records: list[tuple[int, AlertRow, AlertRow, int, str, str, str, str]] = []

    for cid, cluster_alerts in sorted(by_cluster_alerts.items()):
        kind = cluster_kind.get(cid, "positive")
        if len(cluster_alerts) < 2:
            continue

        if kind == "positive":
            combos = list(itertools.combinations(cluster_alerts, 2))
            n_alerts = len(cluster_alerts)
            if n_alerts <= 5:
                cap = 6
            elif n_alerts <= 8:
                cap = 10
            else:
                cap = 14
            selected = RNG.sample(combos, min(cap, len(combos)))
            for a1, a2 in selected:
                pair_records.append((cid, a1, a2, 1, cluster_reason[cid], cluster_archetype[cid], kind, "positive"))
            continue

        # Negative and hard-negative clusters: mix cluster alerts with external context alerts.
        if kind == "negative":
            extra_count = RNG.randint(3, 5)
            target_pairs = RNG.randint(8, 12)
            extra_pool = [
                a
                for a in non_noise_alerts
                if a.cluster_id != cid and (a.site_code != cluster_alerts[0].site_code or a.zone_id != cluster_alerts[0].zone_id)
            ]
        else:
            extra_count = RNG.randint(2, 4)
            target_pairs = RNG.randint(6, 10)
            anchor = cluster_alerts[0]
            extra_pool = [
                a
                for a in non_noise_alerts
                if a.cluster_id != cid
                and a.site_code == anchor.site_code
                and (a.zone_id == anchor.zone_id or a.zone_id in adjacency.get(anchor.zone_id, set()))
            ]
            if len(extra_pool) < extra_count:
                extra_pool = [a for a in non_noise_alerts if a.cluster_id != cid]

        if not extra_pool:
            continue
        extras = RNG.sample(extra_pool, min(extra_count, len(extra_pool)))
        working_set = cluster_alerts + extras
        candidate_pairs = list(itertools.combinations(working_set, 2))
        RNG.shuffle(candidate_pairs)
        accepted: list[tuple[AlertRow, AlertRow]] = []
        accepted_same_site0: list[tuple[AlertRow, AlertRow]] = []
        hard_bucket_a: list[tuple[AlertRow, AlertRow]] = []  # same_zone + time_window>0
        hard_bucket_b: list[tuple[AlertRow, AlertRow]] = []  # time_window>0
        hard_bucket_c: list[tuple[AlertRow, AlertRow]] = []  # same_zone
        hard_bucket_d: list[tuple[AlertRow, AlertRow]] = []  # others
        for a1, a2 in candidate_pairs:
            zone_adj = int(a2.zone_id in adjacency.get(a1.zone_id, set()) and a1.zone_id != a2.zone_id)
            feat = _feature_row(0, a1, a2, 0, zone_adj, adjacency)
            if kind == "negative":
                if not _neg_quality_condition(feat):
                    continue
            else:
                if not _hard_neg_condition(feat):
                    continue
            if kind == "negative" and int(feat["f_same_site"]) == 0:
                accepted_same_site0.append((a1, a2))
            elif kind == "hard_negative":
                same_zone = int(feat["f_same_zone"]) == 1
                time_pos = float(feat["f_time_window_score"]) > 0.0
                if same_zone and time_pos:
                    hard_bucket_a.append((a1, a2))
                elif time_pos:
                    hard_bucket_b.append((a1, a2))
                elif same_zone:
                    hard_bucket_c.append((a1, a2))
                else:
                    hard_bucket_d.append((a1, a2))
            else:
                accepted.append((a1, a2))
        if kind == "negative":
            RNG.shuffle(accepted_same_site0)
            RNG.shuffle(accepted)
            min_site0 = int(math.ceil(target_pairs * 0.45))
            selected = accepted_same_site0[:min_site0]
            remaining = target_pairs - len(selected)
            selected.extend((accepted_same_site0[min_site0:] + accepted)[:remaining])
            accepted = selected
        elif kind == "hard_negative":
            for bucket in (hard_bucket_a, hard_bucket_b, hard_bucket_c, hard_bucket_d):
                RNG.shuffle(bucket)
            selected: list[tuple[AlertRow, AlertRow]] = []
            selected_set: set[tuple[uuid.UUID, uuid.UUID]] = set()

            def _add_pairs(candidates: list[tuple[AlertRow, AlertRow]], limit: int | None = None) -> None:
                added = 0
                for p1, p2 in candidates:
                    key = tuple(sorted((p1.id, p2.id), key=str))
                    if key in selected_set:
                        continue
                    selected_set.add(key)
                    selected.append((p1, p2))
                    added += 1
                    if limit is not None and added >= limit:
                        break

            min_time_pos = int(math.ceil(target_pairs * 0.80))
            min_same_zone = int(math.ceil(target_pairs * 0.65))

            _add_pairs(hard_bucket_a, limit=min_time_pos)
            time_pos_current = len(selected)
            if time_pos_current < min_time_pos:
                _add_pairs(hard_bucket_b, limit=min_time_pos - time_pos_current)

            same_zone_current = sum(1 for p1, p2 in selected if p1.zone_id == p2.zone_id)
            if same_zone_current < min_same_zone:
                _add_pairs(hard_bucket_c, limit=min_same_zone - same_zone_current)

            _add_pairs(hard_bucket_a + hard_bucket_b + hard_bucket_c + hard_bucket_d)
            accepted = selected[:target_pairs]
        if not accepted:
            continue
        for a1, a2 in accepted:
            pair_records.append((cid, a1, a2, 0, cluster_reason[cid], cluster_archetype[cid], kind, kind))

    # Enforce class balance
    positives = [pr for pr in pair_records if pr[3] == 1]
    negatives = [pr for pr in pair_records if pr[3] == 0]
    total_before = len(pair_records)
    if total_before > 0 and len(positives) > 0.60 * total_before and len(negatives) > 0:
        target_positive = int(round((len(negatives) * 57) / 43))
        target_positive = max(1, min(target_positive, len(positives)))
        positives = RNG.sample(positives, target_positive)
        pair_records = positives + negatives
        RNG.shuffle(pair_records)
    elif total_before > 0 and len(positives) < 0.55 * total_before and len(negatives) > 0:
        target_negative = int(round((len(positives) * 43) / 57))
        target_negative = max(1, min(target_negative, len(negatives)))
        negatives = RNG.sample(negatives, target_negative)
        pair_records = positives + negatives
        RNG.shuffle(pair_records)
    else:
        pair_records = positives + negatives

    pair_rows: list[dict[str, Any]] = []
    feat_rows: list[dict[str, Any]] = []
    pair_kind_by_id: dict[int, str] = {}
    pair_id = 1
    for cid, a1, a2, label, reason, archetype, _kind, pair_kind in pair_records:
        combo = _source_combo(a1.source_type, a2.source_type)
        pair_rows.append(
            {
                "id": pair_id,
                "alert_id_1": a1.id,
                "alert_id_2": a2.id,
                "source_1": a1.source_type,
                "source_2": a2.source_type,
                "source_combination": combo,
                "label": label,
                "merge_reason": reason,
                "incident_archetype": archetype,
            }
        )
        zone_adj = int(a2.zone_id in adjacency.get(a1.zone_id, set()) and a1.zone_id != a2.zone_id)
        feat_rows.append(_feature_row(pair_id, a1, a2, label, zone_adj, adjacency))
        pair_kind_by_id[pair_id] = pair_kind
        pair_id += 1

    synthetic_rows = [
        {
            "id": a.id,
            "incident_archetype": a.incident_archetype,
            "cluster_id": a.cluster_id,
            "source_type": a.source_type,
            "device_id": a.device_id,
            "site_code": a.site_code,
            "zone_id": a.zone_id,
            "alert_type": a.alert_type,
            "severity": a.severity,
            "certainty": a.certainty,
            "latitude": a.latitude,
            "longitude": a.longitude,
            "timestamp": a.timestamp,
            "is_noise": a.is_noise,
        }
        for a in alerts
    ]

    if not args.dry_run:
        with Session(engine) as session:
            for part in _chunk(synthetic_rows, BATCH_SIZE):
                session.execute(insert(synthetic_alerts_table), part)
                session.commit()
            for part in _chunk(pair_rows, BATCH_SIZE):
                session.execute(insert(training_pairs_table), part)
                session.commit()
            for part in _chunk(feat_rows, BATCH_SIZE):
                session.execute(insert(training_features_table), part)
                session.commit()

    total_pairs = len(pair_rows)
    l1 = sum(1 for p in pair_rows if p["label"] == 1)
    l0 = total_pairs - l1
    label1_pct = (l1 / max(1, total_pairs)) * 100
    label0_pct = (l0 / max(1, total_pairs)) * 100
    labels = [int(f["label"]) for f in feat_rows]
    by_feat: dict[str, list[float]] = defaultdict(list)
    for row in feat_rows:
        for k, v in row.items():
            if k.startswith("f_"):
                by_feat[k].append(float(v))
    cors = sorted(((k, _pearson(v, labels)) for k, v in by_feat.items()), key=lambda x: abs(x[1]), reverse=True)

    by_combo: dict[str, list[int]] = defaultdict(list)
    for p in pair_rows:
        by_combo[p["source_combination"]].append(int(p["label"]))

    def m(feat: str, lbl: int) -> float:
        vals = [float(r[feat]) for r in feat_rows if int(r["label"]) == lbl]
        return round(statistics.fmean(vals), 4) if vals else 0.0

    if label0_pct < 35.0:
        print("WARNING: label=0 is below 35%. Increase negative/hard-negative target pair counts.")

    neg_rows = [r for r in feat_rows if int(r["label"]) == 0]
    hard_neg_rows = [r for r in feat_rows if pair_kind_by_id.get(int(r["pair_id"])) == "hard_negative"]
    neg_same_site0_pct = (sum(1 for r in neg_rows if int(r["f_same_site"]) == 0) / max(1, len(neg_rows))) * 100
    neg_time0_pct = (sum(1 for r in neg_rows if float(r["f_time_window_score"]) == 0.0) / max(1, len(neg_rows))) * 100
    neg_sem_low_pct = (sum(1 for r in neg_rows if float(r["f_alert_type_semantic_sim"]) < 0.25) / max(1, len(neg_rows))) * 100

    hard_same_zone_pct = (sum(1 for r in hard_neg_rows if int(r["f_same_zone"]) == 1) / max(1, len(hard_neg_rows))) * 100
    hard_time_pos_pct = (sum(1 for r in hard_neg_rows if float(r["f_time_window_score"]) > 0.0) / max(1, len(hard_neg_rows))) * 100

    class_pass = 55.0 <= label1_pct <= 60.0 and 40.0 <= label0_pct <= 45.0
    neg_pass = neg_same_site0_pct > 40.0 and neg_time0_pct > 30.0 and neg_sem_low_pct > 50.0
    hard_pass = hard_same_zone_pct > 50.0 and hard_time_pos_pct > 60.0

    tw_merge = m("f_time_window_score", 1)
    tw_new = m("f_time_window_score", 0)
    sz_merge = m("f_same_zone", 1)
    sz_new = m("f_same_zone", 0)
    sem_merge = m("f_alert_type_semantic_sim", 1)
    sem_new = m("f_alert_type_semantic_sim", 0)
    dist_merge = m("f_distance_meters", 1)
    dist_new = m("f_distance_meters", 0)
    comp_merge = m("f_source_complement", 1)
    comp_new = m("f_source_complement", 0)

    print("\n=== TRAINING DATA SUMMARY ===")
    print(f"Total synthetic alerts: {len(synthetic_rows)}")
    print(f"Total incident clusters: {POSITIVE_CLUSTERS + NEGATIVE_CLUSTERS + HARD_NEGATIVE_CLUSTERS}")
    print(f"  Positive (merge): {POSITIVE_CLUSTERS}")
    print(f"  Negative (new incident): {NEGATIVE_CLUSTERS}")
    print(f"  Hard negative: {HARD_NEGATIVE_CLUSTERS}")
    print("")
    print(f"Total pairs generated: {total_pairs}")
    print(f"  Label=1 (merge): {l1} ({label1_pct:.2f}%)")
    print(f"  Label=0 (new incident): {l0} ({label0_pct:.2f}%)")
    print("")
    print("Source combination breakdown:")
    for combo in ["CCTV+CCTV", "SENSOR+SENSOR", "ACCESS+ACCESS", "CCTV+SENSOR", "CCTV+ACCESS", "SENSOR+ACCESS"]:
        vals = by_combo.get(combo, [])
        mpct = (sum(vals) / len(vals) * 100) if vals else 0.0
        print(f"  {combo}: {len(vals)} pairs ({mpct:.2f}% merge)")
    print("")
    print("Top 5 features by correlation with label:")
    for i, (name, corr) in enumerate(cors[:5], start=1):
        print(f"  {i}. {name}: r={corr:.4f}")
    print("")
    print("Feature means (label=1 vs label=0):")
    print(f"  f_time_window_score:  merge={tw_merge:.4f}  new={tw_new:.4f}")
    print(f"  f_same_zone:          merge={sz_merge:.4f}  new={sz_new:.4f}")
    print(f"  f_alert_type_semantic_sim: merge={sem_merge:.4f}  new={sem_new:.4f}")
    print(f"  f_distance_meters:    merge={dist_merge:.4f}  new={dist_new:.4f}")
    print(f"  f_source_complement:  merge={comp_merge:.4f}  new={comp_new:.4f}")

    print("")
    print("Class balance check:")
    print(f"  label=1: {l1} (target: 55-60%)")
    print(f"  label=0: {l0} (target: 40-45%)")
    print(f"  Status: {'PASS' if class_pass else 'FAIL'}")

    print("")
    print("Negative pair quality check:")
    print(f"  label=0 pairs with f_same_site=0: {neg_same_site0_pct:.2f}% (target: >40%)")
    print(f"  label=0 pairs with f_time_window_score=0: {neg_time0_pct:.2f}% (target: >30%)")
    print(f"  label=0 pairs with f_semantic_sim<0.25: {neg_sem_low_pct:.2f}% (target: >50%)")
    print(f"  Status: {'PASS' if neg_pass else 'FAIL'}")

    print("")
    print("Hard negative quality check:")
    print(f"  hard_neg pairs with f_same_zone=1: {hard_same_zone_pct:.2f}% (target: >50%)")
    print(f"  hard_neg pairs with f_time_window_score>0: {hard_time_pos_pct:.2f}% (target: >60%)")
    print(f"  Status: {'PASS' if hard_pass else 'FAIL'}")

    print("")
    print("Feature separability (label=1 mean vs label=0 mean, bigger gap = better signal):")
    print(f"  f_time_window_score:       merge={tw_merge:.2f}  new={tw_new:.2f}  gap={(tw_merge - tw_new):.2f} (target gap >0.40)")
    print(f"  f_same_zone:               merge={sz_merge:.2f}  new={sz_new:.2f}  gap={(sz_merge - sz_new):.2f} (target gap >0.30)")
    print(f"  f_alert_type_semantic_sim: merge={sem_merge:.2f}  new={sem_new:.2f}  gap={(sem_merge - sem_new):.2f} (target gap >0.35)")
    print(f"  f_distance_meters:         merge={dist_merge:.2f}  new={dist_new:.2f}  gap={(dist_new - dist_merge):.2f} (target gap >300m)")
    print(f"  f_source_complement:       merge={comp_merge:.2f}  new={comp_new:.2f}  gap={(comp_merge - comp_new):.2f}")


if __name__ == "__main__":
    main()
