"""Transform Hacker News Algolia responses for the retrieved hit sample."""

from datetime import datetime
from typing import Any

from app.processing.common import (
    ProcessedMetric,
    normalize_observed_at,
    require_nonnegative_integer,
    require_object,
)


def process_story_search(
    payload: dict[str, Any],
    *,
    observed_at: datetime,
) -> list[ProcessedMetric]:
    """Aggregate only returned hits; Algolia's total match count may be approximate."""
    normalize_observed_at(observed_at)
    payload = require_object(payload, "Hacker News response")
    hits = payload.get("hits")
    if not isinstance(hits, list):
        raise ValueError("hits must be a list.")

    hit_count = len(hits)
    total_points = 0
    total_comments = 0
    for index, hit in enumerate(hits):
        hit = require_object(hit, f"hits[{index}]")
        total_points += require_nonnegative_integer(hit, "points")
        total_comments += require_nonnegative_integer(hit, "num_comments")

    reported_matches = payload.get("nbHits")
    dimensions: dict[str, Any] = {
        "retrieved_hit_count": hit_count,
        "sample_scope": "retrieved_hits_only",
    }
    if reported_matches is not None:
        if isinstance(reported_matches, bool) or not isinstance(reported_matches, int):
            raise ValueError("nbHits must be an integer when provided.")
        if reported_matches < 0:
            raise ValueError("nbHits must not be negative.")
        dimensions["reported_matching_story_count"] = reported_matches

    return [
        ProcessedMetric("hn_retrieved_story_count", hit_count, "stories", dimensions),
        ProcessedMetric("hn_retrieved_story_points", total_points, "points", dimensions),
        ProcessedMetric(
            "hn_retrieved_story_comments", total_comments, "comments", dimensions
        ),
    ]
