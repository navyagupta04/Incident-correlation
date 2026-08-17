from __future__ import annotations

import json
import logging
import os
from datetime import timedelta
from pathlib import Path

import pika
from dotenv import load_dotenv
from sqlalchemy import select

from app.application.services import (
    CANDIDATE_WINDOW_MINUTES,
    MAX_INCIDENT_TIME_GAP_MINUTES,
    MERGE_THRESHOLD,
    MODEL_THRESHOLD,
    REVIEW_THRESHOLD,
    _ClusterState,
    _SEVERITY_PRIORITY,
    _build_explanation,
    _cluster_to_incident,
    _recent_mapped_alerts_by_incident,
    to_domain_alert_with_reason,
)
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.domain.entities import Alert as DomainAlert
from app.domain.services import compute_score, severity_label
from app.ingest.schemas import CanonicalAlert
from app.infrastructure.database.session import db_session_manager
from app.infrastructure.repositories.alert_repository import AlertRepository
from app.infrastructure.repositories.incident_repository import IncidentRepository
from app.ml.inference import predict_same_incident_probability, use_ml_correlation

dotenv_path = Path(__file__).resolve().parents[3] / ".env"
load_dotenv(dotenv_path)

LOGGER = logging.getLogger(__name__)


def _get_icre_representatives_for_incident(
    alert_repo: AlertRepository,
    incident_repo: IncidentRepository,
    *,
    incident_id: str,
    site_code: str,
    pivot_time,
    limit: int = 10,
) -> list[DomainAlert]:
    from app.infrastructure.models.icre_alert import IcreAlert

    mapped_alert_ids = set(incident_repo.list_alert_ids_for_incident(incident_id))
    if not mapped_alert_ids:
        return []

    lower = pivot_time - timedelta(days=2)
    upper = pivot_time + timedelta(days=1)
    rows = incident_repo._session.scalars(
        select(IcreAlert)
        .where(
            IcreAlert.site_code == site_code,
            IcreAlert.timestamp >= lower,
            IcreAlert.timestamp <= upper,
        )
        .order_by(IcreAlert.timestamp.desc())
    ).all()

    representatives: list[DomainAlert] = []
    for row in rows:
        numeric_id = int(row.numeric_alert_id) if getattr(row, "numeric_alert_id", None) is not None else abs(hash(row.id)) % (10**9)
        if numeric_id not in mapped_alert_ids:
            continue
        converted = alert_repo.to_domain_alert_from_icre(row)
        if converted is not None:
            representatives.append(converted)
        if len(representatives) >= limit:
            break
    return representatives


def run_agent_for_icre_alert(alert_uuid: str) -> dict:
    model_threshold = float(get_settings().model_threshold or MODEL_THRESHOLD)

    with db_session_manager.session_scope() as session:
        alert_repo = AlertRepository(session)
        incident_repo = IncidentRepository(session)

        icre_model = alert_repo.get_icre_alert_by_id(alert_uuid)
        if icre_model is None:
            raise ValueError(f"IcreAlert {alert_uuid} not found")
        numeric_alert_id = int(icre_model.numeric_alert_id) if getattr(icre_model, "numeric_alert_id", None) is not None else abs(hash(alert_uuid)) % (10**9)

        pivot = alert_repo.to_domain_alert_from_icre(icre_model)
        if pivot is None:
            raise ValueError(f"IcreAlert {alert_uuid} could not be converted")

        existing = incident_repo.get_incident_by_alert_id(numeric_alert_id)
        if existing is not None:
            return {
                "alert_id": alert_uuid,
                "incident_id": existing.id,
                "decision": "merge",
                "score": 1.0,
                "threshold": model_threshold,
                "explanation": {},
            }

        candidates = incident_repo.list_active_incidents_for_site(
            site_code=pivot.site_code,
            pivot_time=pivot.occurred_at,
            window_minutes=CANDIDATE_WINDOW_MINUTES,
        )
        mapped_alerts_by_incident = _recent_mapped_alerts_by_incident(
            incident_repo,
            [incident.id for incident in candidates],
        )

        incident_scores: list[tuple[object, float, dict | None]] = []
        for candidate in candidates:
            time_gap = pivot.occurred_at - candidate.end_time
            if time_gap.total_seconds() > (MAX_INCIDENT_TIME_GAP_MINUTES * 60):
                continue

            mapped_alert_models = mapped_alerts_by_incident.get(candidate.id, [])
            mapped_alerts = _get_icre_representatives_for_incident(
                alert_repo,
                incident_repo,
                incident_id=candidate.id,
                site_code=candidate.site_code,
                pivot_time=pivot.occurred_at,
                limit=10,
            )
            if not mapped_alerts and not mapped_alert_models:
                representative = DomainAlert(
                    alert_id=0,
                    site_code=candidate.site_code,
                    occurred_at=candidate.end_time,
                    priority=candidate.severity,
                    level_name=candidate.severity,
                )
                mapped_alerts = [representative]
            elif not mapped_alerts:
                mapped_alerts = []
                for mapped_alert in mapped_alert_models:
                    representative, _rejection_reason = to_domain_alert_with_reason(mapped_alert)
                    if representative is None:
                        continue
                    mapped_alerts.append(representative)

            if not mapped_alerts:
                continue

            incident_score = 0.0
            incident_explanation: dict | None = None
            for representative in mapped_alerts:
                pair_explanation = _build_explanation(pivot, representative)
                if not pair_explanation["same_site"]:
                    continue
                has_zone = bool((representative.zone_name or "").strip())
                if has_zone and not pair_explanation["same_zone"]:
                    continue
                try:
                    if not use_ml_correlation():
                        raise RuntimeError("ML correlation disabled by USE_ML_CORRELATION.")
                    probability = float(predict_same_incident_probability(pivot, representative))
                except Exception:
                    score_card = compute_score(pivot, representative)
                    probability = float(score_card["score"])

                if probability > incident_score:
                    incident_score = probability
                    incident_explanation = pair_explanation
                if probability > 0.95:
                    break

            incident_scores.append((candidate, incident_score, incident_explanation))

        best_explanation: dict | None = None
        if incident_scores:
            best_incident, best_score, best_explanation = min(
                incident_scores,
                key=lambda item: (-item[1], item[0].id),
            )

            if best_score >= MERGE_THRESHOLD:
                merged_start = min(pivot.occurred_at, best_incident.start_time)
                merged_end = max(pivot.occurred_at, best_incident.end_time)
                merged_severity = max(
                    [severity_label(pivot), best_incident.severity],
                    key=lambda label: _SEVERITY_PRIORITY.get(label, 0),
                )
                incident_repo.upsert_incident_with_alerts(
                    incident_id=best_incident.id,
                    site_code=best_incident.site_code,
                    start_time=merged_start,
                    end_time=merged_end,
                    severity=merged_severity,
                    explanation=f"Merged by probabilistic agent using score {best_score:.4f} for alert {alert_uuid}.",
                    alert_ids=[numeric_alert_id],
                )
                return {
                    "alert_id": alert_uuid,
                    "incident_id": best_incident.id,
                    "decision": "merge",
                    "score": round(best_score, 4),
                    "threshold": model_threshold,
                    "explanation": best_explanation or {},
                }
            elif best_score >= REVIEW_THRESHOLD:
                incident_repo.add_to_review_queue(
                    alert_id=alert_uuid,
                    candidate_incident_id=best_incident.id if best_incident else None,
                    score=best_score,
                    explanation=best_explanation,
                )
                return {
                    "alert_id": alert_uuid,
                    "incident_id": best_incident.id if best_incident else "",
                    "decision": "review",
                    "score": round(best_score, 4),
                    "threshold": model_threshold,
                    "explanation": best_explanation or {},
                }

        single_cluster = _ClusterState(
            site_code=pivot.site_code.strip().lower(),
            alerts=[pivot],
            alert_ids=[numeric_alert_id],
            start_time=pivot.occurred_at,
            end_time=pivot.occurred_at,
        )
        incident = _cluster_to_incident(single_cluster)
        incident_repo.upsert_incident_with_alerts(
            incident_id=incident.incident_id,
            site_code=incident.site_code,
            start_time=incident.start_time,
            end_time=incident.end_time,
            severity=incident.severity,
            explanation=f"Created new incident by deterministic agent for alert {alert_uuid}.",
            alert_ids=list(incident.alert_ids),
        )
        return {
            "alert_id": alert_uuid,
            "incident_id": incident.incident_id,
            "decision": "create",
            "score": 0.0,
            "threshold": model_threshold,
            "explanation": (
                dict(best_explanation, reason="best candidate below threshold")
                if best_explanation is not None
                else {}
            ),
        }


def on_message(ch, method, properties, body) -> None:  # noqa: ANN001, ANN201
    try:
        canonical = CanonicalAlert.model_validate_json(body)
        LOGGER.info(
            "Received alert alert_id=%s source_type=%s event_type=%s",
            canonical.alert_id,
            canonical.source_type,
            canonical.event_type,
        )
        decision = run_agent_for_icre_alert(canonical.alert_id)
        result = {
            "alert_id": canonical.alert_id,
            "source_type": canonical.source_type,
            "incident_id": decision["incident_id"],
            "decision": decision["decision"],
            "score": decision["score"],
            "event_type": canonical.event_type,
            "timestamp": canonical.timestamp.isoformat(),
        }
        ch.basic_publish(
            exchange="",
            routing_key="correlated_alerts",
            body=json.dumps(result),
            properties=pika.BasicProperties(delivery_mode=2, content_type="application/json"),
        )
        LOGGER.info(
            "Decision | alert_id=%s decision=%s score=%s incident_id=%s",
            canonical.alert_id,
            decision["decision"],
            decision["score"],
            decision["incident_id"],
        )
        ch.basic_ack(delivery_tag=method.delivery_tag)
    except Exception:
        LOGGER.exception("Correlation consumer failed")
        ch.basic_nack(delivery_tag=method.delivery_tag, requeue=False)


def run_consumer() -> None:
    settings = get_settings()
    rabbitmq_url = getattr(settings, "rabbitmq_url", None) or os.environ.get("RABBITMQ_URL")
    if not rabbitmq_url:
        raise RuntimeError("RABBITMQ_URL is not configured.")

    connection = pika.BlockingConnection(pika.URLParameters(rabbitmq_url))
    channel = connection.channel()
    channel.basic_qos(prefetch_count=1)
    for queue_name in ["raw_alerts", "enriched_alerts", "correlated_alerts", "dead_letter_queue"]:
        channel.queue_declare(queue=queue_name, durable=True)
    channel.basic_consume(queue="enriched_alerts", on_message_callback=on_message)
    print("Correlation consumer started.")
    channel.start_consuming()


if __name__ == "__main__":
    configure_logging()
    run_consumer()
