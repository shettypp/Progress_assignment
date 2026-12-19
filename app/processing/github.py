"""Transform GitHub repository metadata into numeric observations."""

from datetime import datetime
from typing import Any

from app.processing.common import (
    ProcessedMetric,
    normalize_observed_at,
    require_nonnegative_integer,
    require_object,
)


def process_repository(
    payload: dict[str, Any],
    *,
    observed_at: datetime,
) -> list[ProcessedMetric]:
    """Extract repository counts and retain a validated push time as metadata."""
    normalize_observed_at(observed_at)
    payload = require_object(payload, "GitHub response")
    pushed_at = payload.get("pushed_at")
    dimensions: dict[str, Any] = {}
    if pushed_at is not None:
        if not isinstance(pushed_at, str):
            raise ValueError("pushed_at must be a timezone-aware ISO timestamp.")
        try:
            parsed_push = datetime.fromisoformat(pushed_at.replace("Z", "+00:00"))
        except ValueError as error:
            raise ValueError(
                "pushed_at must be a timezone-aware ISO timestamp."
            ) from error
        if parsed_push.tzinfo is None or parsed_push.utcoffset() is None:
            raise ValueError("pushed_at must be a timezone-aware ISO timestamp.")
        dimensions["last_push_at"] = parsed_push.isoformat()

    metrics = (
        ("repository_stars", "stargazers_count"),
        ("repository_forks", "forks_count"),
        ("repository_open_issues", "open_issues_count"),
    )
    return [
        ProcessedMetric(
            metric_name=metric_name,
            metric_value=require_nonnegative_integer(payload, field_name),
            metric_unit="count",
            dimensions=dimensions.copy(),
        )
        for metric_name, field_name in metrics
    ]
