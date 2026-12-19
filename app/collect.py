"""Executable six-hour collection and metric-processing pipeline."""

import json
import logging
import math
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Callable
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from app.collectors import github, hacker_news, pypi
from app.collectors.http import (
    ProviderConnectionError,
    ProviderHTTPError,
    ProviderResponseError,
    ProviderTimeoutError,
)
from app.db import create_database_engine
from app.processing.common import ProcessedMetric
from app.processing.github import process_repository
from app.processing.hacker_news import process_story_search
from app.processing.pypi import process_recent_downloads
from app.storage import store_processed_metrics, store_raw_response


LOGGER = logging.getLogger("team_data_hub.collection")
MAX_ATTEMPTS = 3
MAX_RETRY_WAIT_SECONDS = 60
RETRYABLE_STATUS_CODES = {408, 429, 500, 502, 503, 504}
ENABLED_SOURCES = text(
    """
    SELECT source.id AS source_id, source.organization_id, source.team_id,
           source.provider_id, source.external_id, provider.provider_key
    FROM tracked_sources AS source
    JOIN providers AS provider ON provider.id = source.provider_id
    WHERE source.is_active IS TRUE
    ORDER BY source.id
    """
)


class RetryDeferredError(RuntimeError):
    """Retry was deferred because the provider's backoff exceeds this run budget."""


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _six_hour_slot(now: datetime) -> datetime:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("scheduled_at must be timezone-aware.")
    utc_now = now.astimezone(timezone.utc)
    return utc_now.replace(
        hour=(utc_now.hour // 6) * 6, minute=0, second=0, microsecond=0
    )


def _retry_delay(error: ProviderHTTPError, attempt: int) -> float:
    retry_after = error.retry_after
    if retry_after:
        try:
            delay = float(retry_after)
            if math.isfinite(delay):
                return max(delay, 0.0)
        except ValueError:
            try:
                retry_time = parsedate_to_datetime(retry_after)
                if retry_time.tzinfo is None:
                    retry_time = retry_time.replace(tzinfo=timezone.utc)
                return max((retry_time - _utc_now()).total_seconds(), 0.0)
            except (TypeError, ValueError, OverflowError):
                pass
    if error.rate_limit_reset:
        try:
            reset_time = float(error.rate_limit_reset)
            if math.isfinite(reset_time):
                return max(reset_time - _utc_now().timestamp(), 0.0)
        except ValueError:
            pass
    return float(attempt)


def retry_call(
    operation: Callable[[], Any],
    *,
    sleep: Callable[[float], None] = time.sleep,
    max_attempts: int = MAX_ATTEMPTS,
) -> Any:
    """Retry only transient transport/server errors and bounded rate limits."""
    if max_attempts < 1:
        raise ValueError("max_attempts must be at least one.")
    total_waited = 0.0
    for attempt in range(1, max_attempts + 1):
        try:
            return operation()
        except ProviderConnectionError:
            if attempt == max_attempts:
                raise
            delay = float(attempt)
            if delay > MAX_RETRY_WAIT_SECONDS - total_waited:
                raise RetryDeferredError(
                    "Provider retry delay exceeds this run's wait budget."
                )
            sleep(delay)
            total_waited += delay
        except ProviderHTTPError as error:
            if error.status_code not in RETRYABLE_STATUS_CODES or attempt == max_attempts:
                raise
            delay = _retry_delay(error, attempt)
            if delay > MAX_RETRY_WAIT_SECONDS - total_waited:
                raise RetryDeferredError(
                    "Provider retry delay exceeds this run's wait budget."
                ) from error
            sleep(delay)
            total_waited += delay
    raise RuntimeError("Retry loop ended without a result.")


def _fetch_payloads(source: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    provider = source["provider_key"]
    external_id = source["external_id"]
    if provider == "github":
        return [("repository", retry_call(lambda: github.fetch_repository(external_id)))]
    if provider == "pypi":
        return [
            ("recent", retry_call(lambda: pypi.fetch_recent_downloads(external_id)))
        ]
    if provider == "hacker-news":
        return [
            (
                "story_search",
                retry_call(lambda: hacker_news.search_stories(external_id)),
            )
        ]
    raise ValueError(f"Unsupported provider key: {provider}")


def _process(
    source: dict[str, Any],
    payload: dict[str, Any],
    observed_at: datetime,
) -> list[ProcessedMetric]:
    provider = source["provider_key"]
    if provider == "github":
        return process_repository(payload, observed_at=observed_at)
    if provider == "pypi":
        return process_recent_downloads(
            payload,
            expected_package=source["external_id"],
            observed_at=observed_at,
        )
    if provider == "hacker-news":
        return process_story_search(payload, observed_at=observed_at)
    raise ValueError(f"Unsupported provider key: {provider}")


def _error_category(error: Exception) -> str:
    if isinstance(error, ProviderHTTPError):
        return f"http_{error.status_code}"
    if isinstance(error, RetryDeferredError):
        return "retry_deferred"
    if isinstance(error, ProviderTimeoutError):
        return "provider_timeout"
    if isinstance(error, ProviderConnectionError):
        return "provider_connection"
    if isinstance(error, ProviderResponseError):
        return "invalid_provider_response"
    if isinstance(error, (ValueError, TypeError)):
        return "validation"
    if isinstance(error, SQLAlchemyError):
        return "database"
    return "unexpected"


def _log_event(
    *,
    provider: str,
    source_id: str,
    run_id: str | None,
    duration_ms: int,
    outcome: str,
    error_category: str | None = None,
) -> None:
    event = {
        "provider": provider,
        "source_id": source_id,
        "run_id": run_id,
        "duration_ms": duration_ms,
        "outcome": outcome,
        "error_category": error_category,
    }
    LOGGER.info("%s", json.dumps(event, sort_keys=True))


def _start_run(
    engine: Engine,
    source: dict[str, Any],
    slot_at: datetime,
    started_at: datetime,
) -> str:
    run_id = str(uuid4())
    idempotency_key = f"{source['source_id']}:{slot_at.isoformat()}"
    with engine.begin() as connection:
        attempt = connection.execute(
            text(
                """
                SELECT COALESCE(MAX(attempt_number), 0) + 1
                FROM collection_runs
                WHERE team_id = :team_id AND provider_id = :provider_id
                  AND idempotency_key = :idempotency_key
                """
            ),
            {
                "team_id": source["team_id"],
                "provider_id": source["provider_id"],
                "idempotency_key": idempotency_key,
            },
        ).scalar_one()
        connection.execute(
            text(
                """
                INSERT INTO collection_runs (
                    id, organization_id, team_id, provider_id, idempotency_key,
                    attempt_number, status, started_at
                )
                VALUES (
                    :id, :organization_id, :team_id, :provider_id, :idempotency_key,
                    :attempt_number, 'running', :started_at
                )
                """
            ),
            {
                "id": run_id,
                "organization_id": source["organization_id"],
                "team_id": source["team_id"],
                "provider_id": source["provider_id"],
                "idempotency_key": idempotency_key,
                "attempt_number": attempt,
                "started_at": started_at,
            },
        )
    return run_id


def _finish_run(
    engine: Engine,
    *,
    run_id: str,
    status: str,
    finished_at: datetime,
    records_collected: int,
    error_category: str | None,
) -> None:
    with engine.begin() as connection:
        connection.execute(
            text(
                """
                UPDATE collection_runs
                SET status = :status, finished_at = :finished_at,
                    records_collected = :records_collected,
                    error_message = :error_message
                WHERE id = :run_id
                """
            ),
            {
                "run_id": run_id,
                "status": status,
                "finished_at": finished_at,
                "records_collected": records_collected,
                "error_message": error_category,
            },
        )


def _collect_source(
    engine: Engine,
    source: dict[str, Any],
    slot_at: datetime,
) -> dict[str, Any]:
    started_clock = time.monotonic()
    started_at = _utc_now()
    run_id: str | None = None
    record_count = 0
    metrics_written = 0
    try:
        run_id = _start_run(engine, source, slot_at, started_at)
        payloads = _fetch_payloads(source)
        raw_records: list[tuple[str, dict[str, Any]]] = []
        for period, payload in payloads:
            source_record_key = f"{source['source_id']}:{period}:{slot_at.isoformat()}"
            with engine.begin() as connection:
                raw_data_id = store_raw_response(
                    connection,
                    organization_id=source["organization_id"],
                    team_id=source["team_id"],
                    source_id=source["source_id"],
                    provider_id=source["provider_id"],
                    collection_run_id=run_id,
                    source_record_key=source_record_key,
                    payload=payload,
                )
            record_count += 1
            raw_records.append((raw_data_id, payload))

        processed_records = [
            (
                raw_data_id,
                _process(source, payload, slot_at),
            )
            for raw_data_id, payload in raw_records
        ]
        pending_metrics_written = 0
        with engine.begin() as connection:
            for raw_data_id, metrics in processed_records:
                pending_metrics_written += store_processed_metrics(
                    connection,
                    organization_id=source["organization_id"],
                    team_id=source["team_id"],
                    source_id=source["source_id"],
                    raw_data_id=raw_data_id,
                    metrics=metrics,
                    observed_at=slot_at,
                )
        metrics_written = pending_metrics_written

        _finish_run(
            engine,
            run_id=run_id,
            status="succeeded",
            finished_at=_utc_now(),
            records_collected=record_count,
            error_category=None,
        )
        outcome = "succeeded"
        category = None
    except Exception as error:
        category = _error_category(error)
        outcome = "failed"
        if run_id is not None:
            try:
                _finish_run(
                    engine,
                    run_id=run_id,
                    status="failed",
                    finished_at=_utc_now(),
                    records_collected=record_count,
                    error_category=category,
                )
            except Exception:
                category = "database_finalization"

    duration_ms = int((time.monotonic() - started_clock) * 1000)
    _log_event(
        provider=source["provider_key"],
        source_id=source["source_id"],
        run_id=run_id,
        duration_ms=duration_ms,
        outcome=outcome,
        error_category=category,
    )
    return {
        "provider": source["provider_key"],
        "source_id": source["source_id"],
        "run_id": run_id,
        "outcome": outcome,
        "records_collected": record_count,
        "metrics_written": metrics_written,
        "error_category": category,
        "duration_ms": duration_ms,
    }


def run_collection(
    engine: Engine,
    *,
    scheduled_at: datetime | None = None,
) -> dict[str, Any]:
    """Collect enabled sources independently and return a machine-readable summary."""
    slot_at = _six_hour_slot(scheduled_at or _utc_now())
    with engine.connect() as connection:
        sources = [
            dict(row)
            for row in connection.execute(ENABLED_SOURCES).mappings().all()
        ]

    results = [_collect_source(engine, source, slot_at) for source in sources]
    successes = sum(result["outcome"] == "succeeded" for result in results)
    failures = len(results) - successes
    return {
        "status": "succeeded" if failures == 0 else "partial_failure",
        "slot_at": slot_at.isoformat(),
        "source_count": len(results),
        "succeeded": successes,
        "failed": failures,
        "records_collected": sum(result["records_collected"] for result in results),
        "metrics_written": sum(result["metrics_written"] for result in results),
        "sources": results,
    }


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    engine: Engine | None = None
    try:
        engine = create_database_engine()
        summary = run_collection(engine)
        print(json.dumps(summary, sort_keys=True))
        return 0 if summary["failed"] == 0 else 1
    except Exception as error:
        summary = {"status": "failed", "error_category": _error_category(error)}
        LOGGER.error("%s", json.dumps(summary, sort_keys=True))
        print(json.dumps(summary, sort_keys=True))
        return 1
    finally:
        if engine is not None:
            engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
