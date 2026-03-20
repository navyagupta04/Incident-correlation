"""Historical backfill job to correlate the full alert history into incidents."""

from __future__ import annotations

import logging
import time
from datetime import datetime
from sqlalchemy import text

from app.application.services import run_agent_for_alert
from app.infrastructure.database.session import db_session_manager
from app.infrastructure.repositories.alert_repository import AlertRepository
from app.infrastructure.repositories.incident_repository import IncidentRepository

LOGGER = logging.getLogger(__name__)
DEFAULT_BATCH_SIZE = 1000
MSSQL_COMBINED_TIMESTAMP_EXPR = (
    "TRY_CONVERT(datetime2(0), CONVERT(varchar(10), OCCUREDDATE, 23) + "
    "' ' + COALESCE(OCCUREDTIME,'00:00:00'), 120)"
)


def _load_checkpoint() -> datetime | None:
    with db_session_manager.session_scope() as session:
        incident_repo = IncidentRepository(session)
        checkpoint = incident_repo.get_checkpoint()
        if checkpoint is None:
            return None
        return checkpoint.last_processed_timestamp


def _fetch_next_batch(
    after_timestamp: datetime | None,
    after_alert_id: int,
    batch_size: int,
) -> list[tuple[int, datetime]]:
    LOGGER.info("Fetching alerts after checkpoint timestamp=%s alert_id=%s", after_timestamp, after_alert_id)
    with db_session_manager.session_scope() as session:
        alert_repo = AlertRepository(session)
        bind = session.get_bind()
        dialect = bind.dialect.name if bind is not None else ""

        if dialect == "mssql":
            LOGGER.info(
                "Backfill cursor parameters | last_timestamp=%s after_alert_id=%s batch_size=%s",
                after_timestamp,
                after_alert_id,
                batch_size,
            )
            LOGGER.info(
                "Backfill WHERE condition | (%s > :last_timestamp) OR (%s = :last_timestamp AND INCROWID > :after_alert_id)",
                MSSQL_COMBINED_TIMESTAMP_EXPR,
                MSSQL_COMBINED_TIMESTAMP_EXPR,
            )

            diagnostics_stmt = text(
                f"""
                SELECT
                    COUNT(1) AS total_after_checkpoint,
                    SUM(CASE WHEN INCROWID IS NULL THEN 1 ELSE 0 END) AS null_incrowid_after_checkpoint,
                    SUM(CASE WHEN INCROWID IS NOT NULL THEN 1 ELSE 0 END) AS non_null_incrowid_after_checkpoint
                FROM dbo.OL_INCIDENTS
                WHERE OCCUREDDATE IS NOT NULL
                  AND OCCUREDDATE >= '2000-01-01'
                  AND {MSSQL_COMBINED_TIMESTAMP_EXPR} IS NOT NULL
                  AND (
                    :last_timestamp IS NULL
                    OR {MSSQL_COMBINED_TIMESTAMP_EXPR} > :last_timestamp
                    OR ({MSSQL_COMBINED_TIMESTAMP_EXPR} = :last_timestamp AND ISNULL(INCROWID, 0) > :after_alert_id)
                  )
                """
            )
            diagnostics_row = session.execute(
                diagnostics_stmt,
                {
                    "last_timestamp": after_timestamp,
                    "after_alert_id": after_alert_id,
                },
            ).mappings().first()
            if diagnostics_row is not None:
                LOGGER.info(
                    "Backfill diagnostics | total_after_checkpoint=%s null_incrowid=%s non_null_incrowid=%s",
                    diagnostics_row.get("total_after_checkpoint"),
                    diagnostics_row.get("null_incrowid_after_checkpoint"),
                    diagnostics_row.get("non_null_incrowid_after_checkpoint"),
                )

            direct_probe_stmt = text(
                f"""
                SELECT TOP (5)
                    INCROWID AS incrowid,
                    {MSSQL_COMBINED_TIMESTAMP_EXPR} AS occurred_at
                FROM dbo.OL_INCIDENTS
                WHERE OCCUREDDATE IS NOT NULL
                  AND OCCUREDDATE >= '2000-01-01'
                  AND {MSSQL_COMBINED_TIMESTAMP_EXPR} IS NOT NULL
                  AND (
                    :last_timestamp IS NULL
                    OR {MSSQL_COMBINED_TIMESTAMP_EXPR} > :last_timestamp
                    OR ({MSSQL_COMBINED_TIMESTAMP_EXPR} = :last_timestamp AND ISNULL(INCROWID, 0) > :after_alert_id)
                  )
                ORDER BY
                    {MSSQL_COMBINED_TIMESTAMP_EXPR} ASC,
                    INCROWID ASC
                """
            )
            direct_probe_rows = session.execute(
                direct_probe_stmt,
                {
                    "last_timestamp": after_timestamp,
                    "after_alert_id": after_alert_id,
                },
            ).all()
            LOGGER.info("Direct SQL probe rows (pre INCROWID filter): %s", len(direct_probe_rows))
            for probe_row in direct_probe_rows:
                probe_map = probe_row._mapping
                LOGGER.info(
                    "Direct probe row | id=%s occurred_at=%s keys=%s",
                    probe_map.get("incrowid"),
                    probe_map.get("occurred_at"),
                    list(probe_map.keys()),
                )

            stmt = text(
                f"""
                SELECT TOP (:batch_size)
                    INCROWID AS incrowid,
                    {MSSQL_COMBINED_TIMESTAMP_EXPR} AS occurred_at
                FROM dbo.OL_INCIDENTS
                WHERE OCCUREDDATE IS NOT NULL
                  AND OCCUREDDATE >= '2000-01-01'
                  AND INCROWID IS NOT NULL
                  AND {MSSQL_COMBINED_TIMESTAMP_EXPR} IS NOT NULL
                  AND (
                    :last_timestamp IS NULL
                    OR {MSSQL_COMBINED_TIMESTAMP_EXPR} > :last_timestamp
                    OR ({MSSQL_COMBINED_TIMESTAMP_EXPR} = :last_timestamp AND INCROWID > :after_alert_id)
                  )
                ORDER BY
                    {MSSQL_COMBINED_TIMESTAMP_EXPR} ASC,
                    INCROWID ASC
                """
            )
            alert_models = session.execute(
                stmt,
                {
                    "batch_size": batch_size,
                    "last_timestamp": after_timestamp,
                    "after_alert_id": after_alert_id,
                },
            ).all()

            if len(alert_models) == 0 and after_timestamp is not None:
                newer_exists_stmt = text(
                    f"""
                    SELECT TOP (1) 1
                    FROM dbo.OL_INCIDENTS
                    WHERE OCCUREDDATE IS NOT NULL
                      AND OCCUREDDATE >= '2000-01-01'
                      AND INCROWID IS NOT NULL
                      AND {MSSQL_COMBINED_TIMESTAMP_EXPR} IS NOT NULL
                      AND (
                        {MSSQL_COMBINED_TIMESTAMP_EXPR} > :last_timestamp
                        OR ({MSSQL_COMBINED_TIMESTAMP_EXPR} = :last_timestamp AND INCROWID > :after_alert_id)
                      )
                    """
                )
                newer_exists = session.execute(
                    newer_exists_stmt,
                    {"last_timestamp": after_timestamp, "after_alert_id": after_alert_id},
                ).first()
                if newer_exists is not None:
                    LOGGER.warning("No alerts fetched but table contains newer timestamps")
                else:
                    malformed_exists_stmt = text(
                        f"""
                        SELECT TOP (1) 1
                        FROM dbo.OL_INCIDENTS
                        WHERE OCCUREDDATE IS NOT NULL
                          AND OCCUREDDATE >= '2000-01-01'
                          AND {MSSQL_COMBINED_TIMESTAMP_EXPR} IS NOT NULL
                          AND (
                            {MSSQL_COMBINED_TIMESTAMP_EXPR} > :last_timestamp
                            OR ({MSSQL_COMBINED_TIMESTAMP_EXPR} = :last_timestamp AND ISNULL(INCROWID, 0) > :after_alert_id)
                          )
                          AND INCROWID IS NULL
                        """
                    )
                    malformed_exists = session.execute(
                        malformed_exists_stmt,
                        {"last_timestamp": after_timestamp, "after_alert_id": after_alert_id},
                    ).first()
                    if malformed_exists is not None:
                        LOGGER.warning(
                            "No processable alerts fetched: only malformed rows (null INCROWID) exist after checkpoint"
                        )
        else:
            alert_models = alert_repo.fetch_alerts_after_timestamp(
                after_timestamp,
                after_alert_id=after_alert_id,
                batch_size=batch_size,
            )

        rows: list[tuple[int, datetime]] = []
        skipped_missing_model = 0
        skipped_invalid_id = 0
        skipped_invalid_timestamp = 0

        for model in alert_models:
            if model is None:
                skipped_missing_model += 1
                continue

            if hasattr(model, "_mapping"):
                row_mapping = model._mapping
                raw_alert_id = row_mapping.get("incrowid")
                raw_occurred_at = row_mapping.get("occurred_at")
                LOGGER.info(
                    "Raw row fetched: id=%s occurred_at=%s type=%s keys=%s",
                    raw_alert_id,
                    raw_occurred_at,
                    type(raw_alert_id),
                    list(row_mapping.keys()),
                )
            else:
                row_mapping = None
                raw_alert_id = getattr(model, "incrowid", None)
                raw_occurred_at = None
                LOGGER.info(
                    "Raw row fetched: id=%s occurred_at=%s type=%s keys=%s",
                    raw_alert_id,
                    raw_occurred_at,
                    type(raw_alert_id),
                    None,
                )

            if raw_alert_id is None:
                skipped_invalid_id += 1
                continue

            try:
                if row_mapping is not None:
                    alert_id = int(row_mapping["incrowid"])
                else:
                    alert_id = int(raw_alert_id)
            except Exception:
                skipped_invalid_id += 1
                continue

            if row_mapping is not None:
                occurred_at = raw_occurred_at
                if isinstance(occurred_at, str):
                    try:
                        occurred_at = datetime.fromisoformat(occurred_at)
                    except ValueError:
                        occurred_at = None
            else:
                occurred_at = alert_repo._combine_occurred_timestamp(model)
            if occurred_at is None:
                skipped_invalid_timestamp += 1
                continue

            rows.append((alert_id, occurred_at))

        if skipped_missing_model or skipped_invalid_id or skipped_invalid_timestamp:
            LOGGER.warning(
                "Skipped malformed batch rows | missing_model=%s invalid_id=%s invalid_timestamp=%s",
                skipped_missing_model,
                skipped_invalid_id,
                skipped_invalid_timestamp,
            )
        if alert_models and not rows:
            LOGGER.warning("Fetched %s rows but none were usable after validation", len(alert_models))
        return rows


def _update_checkpoint(processed_timestamp: datetime) -> None:
    with db_session_manager.session_scope() as session:
        incident_repo = IncidentRepository(session)
        incident_repo.update_checkpoint(processed_timestamp)


def _emit_batch_progress(
    *,
    total_processed: int,
    total_created: int,
    total_merged: int,
    started_at: float,
) -> None:
    elapsed = max(time.perf_counter() - started_at, 1e-9)
    processing_rate = total_processed / elapsed
    reduction_rate = 1.0 - (total_created / total_processed) if total_processed > 0 else 0.0

    LOGGER.info("--------------------------------------")
    LOGGER.info("Batch processed")
    LOGGER.info("Alerts processed: %s", total_processed)
    LOGGER.info("Incidents created: %s", total_created)
    LOGGER.info("Alerts merged: %s", total_merged)
    LOGGER.info("Processing rate: %s alerts/sec", int(round(processing_rate)))
    LOGGER.info("Reduction rate: %s%%", int(round(reduction_rate * 100)))
    LOGGER.info("--------------------------------------")


def run_historical_backfill(
    batch_size: int = DEFAULT_BATCH_SIZE,
    *,
    dry_run: bool = False,
    from_start: bool = False,
) -> dict[str, int | str | bool | None]:
    """Backfill incidents from historical alerts in chronological order."""
    if batch_size <= 0:
        raise ValueError("batch_size must be a positive integer.")

    checkpoint = None if from_start else _load_checkpoint()
    mode = "full_rebuild" if from_start else "resume"
    LOGGER.info("Historical backfill started")
    LOGGER.info("mode=%s", mode)
    LOGGER.info("checkpoint_ignored=%s", from_start)
    LOGGER.info("checkpoint=%s batch_size=%s", checkpoint, batch_size)

    total_seen = 0
    total_processed = 0
    total_failed = 0
    total_created = 0
    total_merged = 0
    batches = 0
    last_processed_ts = checkpoint
    last_processed_alert_id = 0
    started_at = time.perf_counter()

    while True:
        batch = _fetch_next_batch(last_processed_ts, last_processed_alert_id, batch_size)
        if not batch:
            break

        batches += 1
        total_seen += len(batch)
        LOGGER.info(
            "Processing batch %s | rows=%s start_after=%s",
            batches,
            len(batch),
            f"{last_processed_ts}|{last_processed_alert_id}",
        )

        for alert_id, occurred_at in batch:
            if dry_run:
                total_processed += 1
                LOGGER.info("Backfill dry-run | alert_id=%s occurred_at=%s", alert_id, occurred_at)
                last_processed_ts = occurred_at
                last_processed_alert_id = alert_id
                continue

            try:
                decision = run_agent_for_alert(alert_id)
                total_processed += 1
                if decision.get("decision") == "create":
                    total_created += 1
                elif decision.get("decision") == "merge":
                    total_merged += 1
                LOGGER.info(
                    "Backfill decision | alert_id=%s incident_id=%s decision=%s score=%.4f threshold=%.4f",
                    alert_id,
                    decision.get("incident_id"),
                    decision.get("decision"),
                    float(decision.get("score", 0.0)),
                    float(decision.get("threshold", 0.0)),
                )
            except Exception as exc:
                total_failed += 1
                LOGGER.exception("Backfill processing failed | alert_id=%s error=%s", alert_id, str(exc))
            finally:
                # Move checkpoint forward after every seen alert so the job can resume safely.
                _update_checkpoint(occurred_at)
                last_processed_ts = occurred_at
                last_processed_alert_id = alert_id

        if dry_run:
            LOGGER.info("--------------------------------------")
            LOGGER.info("Batch scanned (dry-run)")
            LOGGER.info("Alerts scanned: %s", total_seen)
            LOGGER.info("--------------------------------------")
        else:
            _emit_batch_progress(
                total_processed=total_processed,
                total_created=total_created,
                total_merged=total_merged,
                started_at=started_at,
            )

    total_elapsed = max(time.perf_counter() - started_at, 1e-9)
    processing_rate = (total_processed / total_elapsed) if total_processed > 0 else 0.0
    reduction_rate = 1.0 - (total_created / total_processed) if total_processed > 0 else 0.0

    LOGGER.info(
        "Historical backfill completed | dry_run=%s batches=%s seen=%s processed=%s created=%s merged=%s failed=%s processing_rate=%.2f reduction_rate=%.4f final_checkpoint=%s",
        dry_run,
        batches,
        total_seen,
        total_processed,
        total_created,
        total_merged,
        total_failed,
        processing_rate,
        reduction_rate,
        last_processed_ts,
    )
    return {
        "status": "ok",
        "dry_run": dry_run,
        "mode": mode,
        "checkpoint_ignored": from_start,
        "batches": batches,
        "alerts_seen": total_seen,
        "alerts_processed": total_processed,
        "incidents_created": total_created,
        "alerts_merged": total_merged,
        "alerts_failed": total_failed,
        "processing_rate": round(processing_rate, 4),
        "reduction_rate": round(reduction_rate, 4),
        "checkpoint": last_processed_ts.isoformat(timespec="seconds") if last_processed_ts else None,
    }


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    result = run_historical_backfill()
    print(result)
