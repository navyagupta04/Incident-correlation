from __future__ import annotations

import json
import logging
import os
from pathlib import Path

import pika
from dotenv import load_dotenv

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.ingest.enricher import enrich
from app.ingest.normalizer import normalize
from app.ingest.schemas import CanonicalAlert, RawMessage
from app.infrastructure.database.session import db_session_manager
from app.infrastructure.models.icre_alert import IcreAlert

_CANDIDATE_ENV_PATHS = [
    Path(__file__).resolve().parents[2] / ".env",  # backend/.env
    Path(__file__).resolve().parents[3] / ".env",  # project-root .env (fallback)
    Path(__file__).resolve().parents[3] / "backend" / ".env",  # alternate fallback
]
for _env_path in _CANDIDATE_ENV_PATHS:
    if _env_path.exists():
        load_dotenv(_env_path, override=False)
        break

LOGGER = logging.getLogger(__name__)
QUEUES = ["raw_alerts", "enriched_alerts", "correlated_alerts", "dead_letter_queue"]


def declare_queues(channel: pika.adapters.blocking_connection.BlockingChannel) -> None:
    for queue_name in QUEUES:
        channel.queue_declare(queue=queue_name, durable=True)


def on_message(ch, method, properties, body) -> None:  # noqa: ANN001, ANN201
    try:
        raw = RawMessage.model_validate_json(body)
        norm_dict = normalize(raw.source_type, raw.payload)
        canonical_dict = {
            "source_type": raw.source_type,
            "payload": raw.payload,
            "zone_id": raw.payload.get("zone_id") or raw.payload.get("zone") or "",
            **norm_dict,
        }
        enriched_dict = enrich(canonical_dict)

        canonical = CanonicalAlert(**enriched_dict)

        ch.basic_publish(
            exchange="",
            routing_key="enriched_alerts",
            body=canonical.model_dump_json(),
            properties=pika.BasicProperties(
                delivery_mode=2,
                content_type="application/json",
            ),
        )

        with db_session_manager.session_scope() as session:
            row = IcreAlert(
                id=canonical.alert_id,
                source_type=canonical.source_type,
                event_type=canonical.event_type,
                timestamp=canonical.timestamp,
                location_id=canonical.location_id,
                zone_id=canonical.zone_id,
                zone_name=canonical.zone_name,
                severity=canonical.severity,
                device_id=canonical.device_id,
                site_code=canonical.site_code,
                geo_lat=float(enriched_dict.get("geo_lat", canonical.geo.get("lat", 0.0))),
                geo_lng=float(enriched_dict.get("geo_lng", canonical.geo.get("lng", 0.0))),
                payload=json.dumps(canonical.payload),
            )
            session.add(row)

        ch.basic_ack(delivery_tag=method.delivery_tag)
    except Exception:
        LOGGER.exception("Failed to process message")
        ch.basic_nack(delivery_tag=method.delivery_tag, requeue=False)


def run_consumer() -> None:
    settings = get_settings()
    rabbitmq_url = getattr(settings, "rabbitmq_url", None) or os.getenv("RABBITMQ_URL")
    if not rabbitmq_url:
        raise RuntimeError("RABBITMQ_URL is not configured.")

    connection = pika.BlockingConnection(pika.URLParameters(rabbitmq_url))
    channel = connection.channel()
    channel.basic_qos(prefetch_count=1)
    declare_queues(channel)
    channel.basic_consume(queue="raw_alerts", on_message_callback=on_message)
    print("Consumer started. Waiting for messages.")
    channel.start_consuming()


if __name__ == "__main__":
    configure_logging(get_settings().log_level)
    run_consumer()
