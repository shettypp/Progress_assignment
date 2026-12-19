"""Transform PyPI Stats recent-download responses."""

from datetime import datetime
from typing import Any

from app.processing.common import (
    ProcessedMetric,
    normalize_observed_at,
    require_nonnegative_integer,
    require_object,
)


PERIOD_FIELDS = {
    "day": ("pypi_downloads_daily", "last_day"),
    "week": ("pypi_downloads_weekly", "last_week"),
    "month": ("pypi_downloads_monthly", "last_month"),
}


def process_recent_downloads(
    payload: dict[str, Any],
    *,
    period: str | None = None,
    expected_package: str,
    observed_at: datetime,
) -> list[ProcessedMetric]:
    """Extract requested rolling windows; missing counts are never zero-filled."""
    if period is not None and period not in PERIOD_FIELDS:
        raise ValueError("period must be day, week, or month.")
    normalize_observed_at(observed_at)
    payload = require_object(payload, "PyPI response")
    package = payload.get("package")
    if not isinstance(package, str) or not package.strip():
        raise ValueError("package must be a non-empty string.")
    if package.casefold() != expected_package.casefold():
        raise ValueError("PyPI response package does not match the tracked source.")

    data = require_object(payload.get("data"), "data")
    periods = list(PERIOD_FIELDS) if period is None else [period]
    return [
        ProcessedMetric(
            metric_name=PERIOD_FIELDS[selected_period][0],
            metric_value=require_nonnegative_integer(
                data, PERIOD_FIELDS[selected_period][1]
            ),
            metric_unit="downloads",
            dimensions={"period": selected_period},
        )
        for selected_period in periods
    ]
