from __future__ import annotations

import json
import os
import random
from pathlib import Path

import pika
from dotenv import load_dotenv

from access_generator import generate_access_alert
from cctv_generator import generate_cctv_alert
from sensor_generator import generate_sensor_alert

BASE_DIR = Path(__file__).resolve().parents[1]
CONFIG_DIR = BASE_DIR / "config"
DEVICES_FILE = CONFIG_DIR / "devices.json"
ZONES_FILE = CONFIG_DIR / "zones.json"
ENV_FILE = BASE_DIR / ".env"

RAW_QUEUE = "raw_alerts"
ENRICHED_QUEUE = "enriched_alerts"
CORRELATED_QUEUE = "correlated_alerts"
DLQ_QUEUE = "dead_letter_queue"


def _load_json(path: Path) -> list[dict]:
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def _publish_source_batch(
    channel: pika.adapters.blocking_connection.BlockingChannel,
    *,
    source_type: str,
    devices: list[dict],
    count: int,
) -> int:
    published = 0
    for idx in range(1, count + 1):
        device = random.choice(devices)
        if source_type == "CCTV":
            payload = generate_cctv_alert(device)
        elif source_type == "SENSOR":
            payload = generate_sensor_alert(device)
        else:
            payload = generate_access_alert(device)

        body = json.dumps(
            {"source_type": source_type, "payload": payload},
            ensure_ascii=True,
        )
        channel.basic_publish(
            exchange="",
            routing_key=RAW_QUEUE,
            body=body,
            properties=pika.BasicProperties(
                delivery_mode=2,
                content_type="application/json",
            ),
        )
        published += 1
        if idx % 20 == 0:
            print(f"[SEED] Published {idx} messages for source_type={source_type}")
    return published


def main() -> None:
    load_dotenv(ENV_FILE)
    rabbitmq_url = os.environ.get("RABBITMQ_URL")
    if not rabbitmq_url:
        raise RuntimeError("RABBITMQ_URL not found in environment.")

    devices = _load_json(DEVICES_FILE)
    _ = _load_json(ZONES_FILE)

    cctv_devices = [d for d in devices if d.get("type") == "cctv"]
    sensor_devices = [d for d in devices if d.get("type") == "sensor"]
    access_devices = [d for d in devices if d.get("type") == "access"]

    connection = pika.BlockingConnection(pika.URLParameters(rabbitmq_url))
    channel = connection.channel()

    channel.queue_declare(queue=RAW_QUEUE, durable=True)
    channel.queue_declare(queue=ENRICHED_QUEUE, durable=True)
    channel.queue_declare(queue=CORRELATED_QUEUE, durable=True)
    channel.queue_declare(queue=DLQ_QUEUE, durable=True)

    counts = {"CCTV": 0, "SENSOR": 0, "ACCESS": 0}
    counts["CCTV"] = _publish_source_batch(channel, source_type="CCTV", devices=cctv_devices, count=60)
    counts["SENSOR"] = _publish_source_batch(channel, source_type="SENSOR", devices=sensor_devices, count=60)
    counts["ACCESS"] = _publish_source_batch(channel, source_type="ACCESS", devices=access_devices, count=60)

    total = counts["CCTV"] + counts["SENSOR"] + counts["ACCESS"]
    print(
        "Seed publishing complete | "
        f"total={total} CCTV={counts['CCTV']} SENSOR={counts['SENSOR']} ACCESS={counts['ACCESS']}"
    )

    connection.close()


if __name__ == "__main__":
    main()
