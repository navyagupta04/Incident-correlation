from __future__ import annotations

import json
import os
import random
import time
from datetime import datetime, timezone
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


def _event_field(payload: dict) -> str:
    return str(payload.get("event_type") or payload.get("event") or payload.get("type") or "UNKNOWN")


def _device_field(payload: dict) -> str:
    return str(payload.get("device_id") or payload.get("camera_id") or payload.get("reader_id") or "UNKNOWN")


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

    try:
        while True:
            source_type = random.choice(["CCTV", "SENSOR", "ACCESS"])
            if source_type == "CCTV":
                payload = generate_cctv_alert(random.choice(cctv_devices))
            elif source_type == "SENSOR":
                payload = generate_sensor_alert(random.choice(sensor_devices))
            else:
                payload = generate_access_alert(random.choice(access_devices))

            body = json.dumps({"source_type": source_type, "payload": payload}, ensure_ascii=True)
            channel.basic_publish(
                exchange="",
                routing_key=RAW_QUEUE,
                body=body,
                properties=pika.BasicProperties(
                    delivery_mode=2,
                    content_type="application/json",
                ),
            )

            print(
                f"{datetime.now(timezone.utc).isoformat(timespec='seconds')} "
                f"source_type={source_type} "
                f"device_id={_device_field(payload)} "
                f"event={_event_field(payload)}"
            )
            time.sleep(random.randint(2, 8))
    except KeyboardInterrupt:
        print("Live stream stopped cleanly by user.")
    finally:
        if connection.is_open:
            connection.close()


if __name__ == "__main__":
    main()
