"""Training data extraction and pair generation for alert correlation ML."""

from __future__ import annotations

import logging
import random
from collections import defaultdict
from datetime import datetime, timedelta
from difflib import SequenceMatcher
from itertools import combinations
from typing import TypedDict

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.infrastructure.models.alert import Alert
from app.infrastructure.models.incident import IncidentAlertMap
from app.infrastructure.repositories.alert_repository import AlertRepository

LOGGER = logging.getLogger(__name__)


class AlertRecord(TypedDict):
    incrowid: int
    sicode: str | None
    zname: str | None
    lname: str | None
    levelname: str | None
    priority: str | None
    incidenttypename: str | None
    incidentcatname: str | None
    occurreddate: object | None
    occuredtime: str | None
    occurred_at: datetime


def _to_alert_record(alert: Alert) -> AlertRecord | None:
    occurred_at = AlertRepository._combine_occurred_timestamp(alert)
    if occurred_at is None:
        return None
    if not (alert.sicode or "").strip():
        return None

    return {
        "incrowid": alert.incrowid,
        "sicode": alert.sicode,
        "zname": alert.zname,
        "lname": alert.lname,
        "levelname": alert.levelname,
        "priority": alert.priority,
        "incidenttypename": alert.incidenttypename,
        "incidentcatname": alert.incidentcatname,
        "occurreddate": alert.occurreddate,
        "occuredtime": alert.occuredtime,
        "occurred_at": occurred_at,
    }


def load_alerts(session: Session) -> dict[int, AlertRecord]:
    """Load alerts with valid site and timestamp from immutable source table."""

    rows = session.scalars(
        select(Alert).where(
            Alert.sicode.is_not(None),
            Alert.occurreddate.is_not(None),
        )
    ).all()

    alert_by_id: dict[int, AlertRecord] = {}
    for alert in rows:
        record = _to_alert_record(alert)
        if record is None:
            continue
        alert_by_id[record["incrowid"]] = record
    return alert_by_id


def load_incident_mappings(session: Session) -> dict[str, list[int]]:
    """Load incident->alert ids mapping from derived label table."""

    rows = session.execute(
        select(IncidentAlertMap.incident_id, IncidentAlertMap.alert_id)
    ).all()

    by_incident: dict[str, list[int]] = defaultdict(list)
    for incident_id, alert_id in rows:
        by_incident[incident_id].append(alert_id)
    return dict(by_incident)


def generate_positive_pairs(
    alert_by_id: dict[int, AlertRecord],
    incident_to_alert_ids: dict[str, list[int]],
    *,
    max_pairs_per_incident: int = 200,
    sample_seed: int = 42,
) -> list[tuple[AlertRecord, AlertRecord]]:
    """Generate positive pairs: alerts mapped to the same incident."""

    rng = random.Random(sample_seed)
    positive_pairs: list[tuple[AlertRecord, AlertRecord]] = []

    for alert_ids in incident_to_alert_ids.values():
        usable = sorted({aid for aid in alert_ids if aid in alert_by_id})
        if len(usable) < 2:
            continue

        combos = list(combinations(usable, 2))
        if len(combos) > max_pairs_per_incident:
            combos = rng.sample(combos, max_pairs_per_incident)

        for left_id, right_id in combos:
            positive_pairs.append((alert_by_id[left_id], alert_by_id[right_id]))

    return positive_pairs


def generate_negative_pairs(
    alert_by_id: dict[int, AlertRecord],
    incident_to_alert_ids: dict[str, list[int]],
    *,
    target_count: int | None = None,
    max_time_diff_minutes: int = 15,
    max_pairs: int = 200_000,
    sample_seed: int = 42,
) -> list[tuple[AlertRecord, AlertRecord]]:
    """Generate negative pairs with hard-negative emphasis."""

    rng = random.Random(sample_seed)
    hard_negative_ratio = 0.35

    def _norm(value: str | None) -> str:
        return (value or "").strip().lower()

    incident_by_alert: dict[int, str] = {}
    for incident_id, alert_ids in incident_to_alert_ids.items():
        for alert_id in alert_ids:
            incident_by_alert[alert_id] = incident_id

    by_site: dict[str, list[tuple[datetime, AlertRecord]]] = defaultdict(list)
    for alert in alert_by_id.values():
        incident_id = incident_by_alert.get(alert["incrowid"])
        if incident_id is None:
            continue
        ts = alert["occurred_at"]
        by_site[(alert.get("sicode") or "").strip().lower()].append((ts, alert))

    window = timedelta(minutes=max_time_diff_minutes)
    candidates: list[tuple[AlertRecord, AlertRecord]] = []
    hard_negative_candidates: list[tuple[AlertRecord, AlertRecord]] = []
    seen: set[tuple[int, int]] = set()

    for site_alerts in by_site.values():
        site_alerts.sort(key=lambda item: item[0])

        for idx, (left_ts, left_alert) in enumerate(site_alerts):
            left_incident = incident_by_alert.get(left_alert["incrowid"])
            if left_incident is None:
                continue

            j = idx + 1
            while j < len(site_alerts):
                right_ts, right_alert = site_alerts[j]
                if right_ts - left_ts > window:
                    break

                right_incident = incident_by_alert.get(right_alert["incrowid"])
                if right_incident is not None and right_incident != left_incident:
                    key = tuple(sorted((left_alert["incrowid"], right_alert["incrowid"])))
                    if key not in seen:
                        seen.add(key)
                        candidates.append((left_alert, right_alert))
                        time_diff_seconds = abs((right_ts - left_ts).total_seconds())
                        zones_differ = _norm(left_alert.get("zname")) != _norm(right_alert.get("zname"))
                        locations_differ = _norm(left_alert.get("lname")) != _norm(right_alert.get("lname"))
                        if time_diff_seconds <= 120 and (zones_differ or locations_differ):
                            hard_negative_candidates.append((left_alert, right_alert))
                j += 1

    if not candidates:
        return []

    final_target = target_count if target_count is not None else len(candidates)
    final_target = min(final_target, max_pairs, len(candidates))
    if final_target <= 0:
        return []

    hard_target = int(final_target * hard_negative_ratio)
    hard_target = min(hard_target, len(hard_negative_candidates))

    rng.shuffle(hard_negative_candidates)
    selected_hard = hard_negative_candidates[:hard_target]

    selected_hard_keys = {
        tuple(sorted((left["incrowid"], right["incrowid"])))
        for left, right in selected_hard
    }
    remaining_pool = [
        pair
        for pair in candidates
        if tuple(sorted((pair[0]["incrowid"], pair[1]["incrowid"]))) not in selected_hard_keys
    ]
    rng.shuffle(remaining_pool)

    needed_remaining = final_target - len(selected_hard)
    selected_remaining = remaining_pool[:needed_remaining]

    combined = selected_hard + selected_remaining
    rng.shuffle(combined)
    return combined


def generate_pairs_from_alert_rules(
    alert_by_id: dict[int, AlertRecord],
    *,
    max_positive_pairs: int = 10_000,
    max_negative_pairs: int = 10_000,
) -> tuple[list[tuple[AlertRecord, AlertRecord]], list[tuple[AlertRecord, AlertRecord]]]:
    """Generate pseudo-labeled pairs from synthetic incident clustering rules."""

    def _norm(value: str | None) -> str:
        return (value or "").strip().lower()

    def _location_similarity(left: str | None, right: str | None) -> float:
        if not left or not right:
            return 0.0
        return SequenceMatcher(None, _norm(left), _norm(right)).ratio()

    by_site: dict[str, list[AlertRecord]] = defaultdict(list)
    for alert in alert_by_id.values():
        site_key = _norm(alert.get("sicode"))
        if not site_key:
            continue
        by_site[site_key].append(alert)

    # Build synthetic incident clusters: same site + same zone + chained <=180s.
    cluster_window = timedelta(seconds=180)
    clusters: list[list[AlertRecord]] = []

    for site_alerts in by_site.values():
        by_zone: dict[str, list[AlertRecord]] = defaultdict(list)
        for alert in site_alerts:
            by_zone[_norm(alert.get("zname"))].append(alert)

        for zone_alerts in by_zone.values():
            zone_alerts.sort(key=lambda item: item["occurred_at"])
            current: list[AlertRecord] = []
            for alert in zone_alerts:
                if not current:
                    current = [alert]
                    continue
                if alert["occurred_at"] - current[-1]["occurred_at"] <= cluster_window:
                    current.append(alert)
                else:
                    if len(current) >= 2:
                        clusters.append(current)
                    current = [alert]
            if len(current) >= 2:
                clusters.append(current)

    positive_pairs: list[tuple[AlertRecord, AlertRecord]] = []
    for cluster in clusters:
        for left, right in combinations(cluster, 2):
            positive_pairs.append((left, right))

    # Harder negatives: same site + <=180s, but different zone or low location similarity.
    negative_pairs: list[tuple[AlertRecord, AlertRecord]] = []
    seen_negative: set[tuple[int, int]] = set()
    for site_alerts in by_site.values():
        site_alerts.sort(key=lambda item: item["occurred_at"])
        count = len(site_alerts)
        for i in range(count):
            left = site_alerts[i]
            left_ts = left["occurred_at"]
            left_zone = _norm(left.get("zname"))
            for j in range(i + 1, count):
                right = site_alerts[j]
                dt = right["occurred_at"] - left_ts
                if dt > cluster_window:
                    break
                right_zone = _norm(right.get("zname"))
                location_sim = _location_similarity(left.get("lname"), right.get("lname"))
                if left_zone != right_zone or location_sim < 0.4:
                    key = tuple(sorted((left["incrowid"], right["incrowid"])))
                    if key not in seen_negative:
                        seen_negative.add(key)
                        negative_pairs.append((left, right))

    # Cap and balance (positives ≈ negatives).
    positive_pairs = positive_pairs[:max_positive_pairs]
    negative_pairs = negative_pairs[:max_negative_pairs]
    balanced_target = min(len(positive_pairs), len(negative_pairs))
    positive_pairs = positive_pairs[:balanced_target]
    negative_pairs = negative_pairs[:balanced_target]

    LOGGER.info("clusters_created=%s", len(clusters))
    LOGGER.info("positive_pairs=%s", len(positive_pairs))
    LOGGER.info("negative_pairs=%s", len(negative_pairs))

    return positive_pairs, negative_pairs
