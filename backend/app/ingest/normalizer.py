from __future__ import annotations


def normalize_cctv(payload: dict) -> dict:
    event = payload.get("event", "")
    event_map = {
        "MotionDetected": "MOTION_DETECTED",
        "IntrusionDetected": "INTRUSION_DETECTED",
        "TamperingDetected": "TAMPERING_DETECTED",
        "ObjectLeftBehind": "OBJECT_LEFT_BEHIND",
    }
    event_type = event_map.get(event, "UNKNOWN_EVENT")

    if event in ("IntrusionDetected", "TamperingDetected"):
        severity = "HIGH"
    elif event == "MotionDetected":
        severity = "MEDIUM"
    elif event == "ObjectLeftBehind":
        severity = "LOW"
    else:
        severity = "LOW"

    return {
        "event_type": event_type,
        "severity": severity,
        "location_id": payload["zone"],
        "device_id": payload["camera_id"],
        "timestamp": payload["frame_ts"],
    }


def normalize_sensor(payload: dict) -> dict:
    sensor_type = payload.get("type", "")
    threshold_breached = bool(payload.get("threshold_breached", False))

    if sensor_type == "smoke":
        event_type = "SMOKE_DETECTED"
        severity = "CRITICAL" if threshold_breached else "MEDIUM"
    else:
        event_type = "TEMPERATURE_BREACH"
        severity = "HIGH" if threshold_breached else "LOW"

    return {
        "event_type": event_type,
        "severity": severity,
        "location_id": payload["zone_id"],
        "device_id": payload["device_id"],
        "timestamp": payload["ts"],
    }


def normalize_access(payload: dict) -> dict:
    event = payload.get("event_type", "")
    event_map = {
        "DOOR_FORCED": "FORCED_ENTRY",
        "DURESS": "DURESS_ALERT",
        "ACCESS_DENIED": "ACCESS_DENIED",
        "DOOR_HELD_OPEN": "DOOR_HELD_OPEN",
        "ACCESS_GRANTED": "ACCESS_GRANTED",
    }
    event_type = event_map.get(event, "ACCESS_GRANTED")

    if event in ("DOOR_FORCED", "DURESS"):
        severity = "CRITICAL"
    elif event == "ACCESS_DENIED":
        severity = "MEDIUM"
    elif event == "DOOR_HELD_OPEN":
        severity = "LOW"
    else:
        severity = "LOW"

    return {
        "event_type": event_type,
        "severity": severity,
        "location_id": payload["door_id"],
        "device_id": payload["reader_id"],
        "timestamp": payload["ts"],
    }


def normalize(source_type: str, payload: dict) -> dict:
    source = (source_type or "").strip().upper()
    if source == "CCTV":
        return normalize_cctv(payload)
    if source == "SENSOR":
        return normalize_sensor(payload)
    if source == "ACCESS":
        return normalize_access(payload)
    raise ValueError(f"Unknown source_type: {source_type}")
