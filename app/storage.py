"""Database operations for raw provider responses and retention."""

import json
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.engine import Connection

from app.processing.common import ProcessedMetric


INSERT_RAW_DATA = text(
    """
    INSERT INTO raw_data (
        id, organization_id, team_id, source_id, provider_id,
        collection_run_id, source_record_key, payload,
        collected_at, payload_expires_at
    )
    VALUES (
        :id, :organization_id, :team_id, :source_id, :provider_id,
        :collection_run_id, :source_record_key, CAST(:payload AS jsonb),
        :collected_at, :payload_expires_at
    )
    ON CONFLICT (collection_run_id, source_id, source_record_key) DO NOTHING
    RETURNING id
    """
)

INSERT_PROCESSED_METRIC = text(
    """
    INSERT INTO processed_metrics (
        id, organization_id, team_id, source_id, raw_data_id, metric_name,
        metric_value, metric_unit, observed_at, dimensions
    )
    VALUES (
        :id, :organization_id, :team_id, :source_id, :raw_data_id, :metric_name,
        :metric_value, :metric_unit, :observed_at, CAST(:dimensions AS jsonb)
    )
    ON CONFLICT (source_id, metric_name, observed_at) DO NOTHING
    """
)

EXPIRE_RAW_PAYLOADS = text(
    """
    UPDATE raw_data
    SET payload = NULL, payload_expired_at = :expired_at
    WHERE payload IS NOT NULL AND payload_expires_at <= :expired_at
    """
)


def store_raw_response(
    connection: Connection,
    *,
    organization_id: str,
    team_id: str,
    source_id: str,
    provider_id: str,
    collection_run_id: str,
    source_record_key: str,
    payload: dict[str, Any],
    collected_at: datetime | None = None,
) -> str:
    """Persist one JSON response, returning its row id on insert or retry."""
    recorded_at = collected_at or datetime.now(timezone.utc)
    result = connection.execute(
        INSERT_RAW_DATA,
        {
            "id": str(uuid4()),
            "organization_id": organization_id,
            "team_id": team_id,
            "source_id": source_id,
            "provider_id": provider_id,
            "collection_run_id": collection_run_id,
            "source_record_key": source_record_key,
            "payload": json.dumps(payload),
            "collected_at": recorded_at,
            "payload_expires_at": recorded_at + timedelta(days=30),
        },
    )
    inserted_id = result.scalar_one_or_none()
    if inserted_id is not None:
        return inserted_id

    existing_id = connection.execute(
        text(
            """
            SELECT id FROM raw_data
            WHERE collection_run_id = :collection_run_id
              AND source_id = :source_id
              AND source_record_key = :source_record_key
            """
        ),
        {
            "collection_run_id": collection_run_id,
            "source_id": source_id,
            "source_record_key": source_record_key,
        },
    ).scalar_one()
    return existing_id


def expire_raw_payloads(
    connection: Connection,
    *,
    expired_at: datetime | None = None,
) -> int:
    """Remove JSON payloads past 30 days while keeping traceability metadata."""
    expiry_time = expired_at or datetime.now(timezone.utc)
    result = connection.execute(EXPIRE_RAW_PAYLOADS, {"expired_at": expiry_time})
    return result.rowcount


def store_processed_metrics(
    connection: Connection,
    *,
    organization_id: str,
    team_id: str,
    source_id: str,
    raw_data_id: str,
    metrics: list[ProcessedMetric],
    observed_at: datetime,
) -> int:
    """Insert metrics atomically in the caller's transaction; retries do not update."""
    inserted = 0
    for metric in metrics:
        result = connection.execute(
            INSERT_PROCESSED_METRIC,
            {
                "id": str(uuid4()),
                "organization_id": organization_id,
                "team_id": team_id,
                "source_id": source_id,
                "raw_data_id": raw_data_id,
                "metric_name": metric.metric_name,
                "metric_value": metric.metric_value,
                "metric_unit": metric.metric_unit,
                "observed_at": observed_at,
                "dimensions": json.dumps(metric.dimensions),
            },
        )
        inserted += max(result.rowcount, 0)
    return inserted
