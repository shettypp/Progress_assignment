"""Deterministic tests for provider-to-metric transformations and retries."""

from datetime import datetime, timezone

import pytest

from app.collect import retry_call
from app.collectors.http import (
    ProviderConnectionError,
    ProviderHTTPError,
    ProviderTimeoutError,
)
from app.processing.github import process_repository
from app.processing.hacker_news import process_story_search
from app.processing.pypi import process_recent_downloads


OBSERVED_AT = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)


def test_github_repository_metrics_and_last_push_metadata() -> None:
    metrics = process_repository(
        {
            "stargazers_count": 123,
            "forks_count": 12,
            "open_issues_count": 7,
            "pushed_at": "2026-12-19T13:00:00+01:00",
        },
        observed_at=OBSERVED_AT,
    )

    assert [(metric.metric_name, metric.metric_value) for metric in metrics] == [
        ("repository_stars", 123),
        ("repository_forks", 12),
        ("repository_open_issues", 7),
    ]
    assert all(
        metric.dimensions["last_push_at"] == "2026-12-19T13:00:00+01:00"
        for metric in metrics
    )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("stargazers_count", None),
        ("stargazers_count", "3"),
        ("stargazers_count", True),
        ("stargazers_count", -1),
        ("forks_count", None),
        ("forks_count", "3"),
        ("forks_count", True),
        ("forks_count", -1),
        ("open_issues_count", None),
        ("open_issues_count", "3"),
        ("open_issues_count", True),
        ("open_issues_count", -1),
    ],
)
def test_github_rejects_null_wrong_type_and_negative_counts(field, value) -> None:
    response = {
        "stargazers_count": 1,
        "forks_count": 1,
        "open_issues_count": 1,
        field: value,
    }
    with pytest.raises(ValueError):
        process_repository(response, observed_at=OBSERVED_AT)


@pytest.mark.parametrize(
    "missing_field",
    ["stargazers_count", "forks_count", "open_issues_count"],
)
def test_github_rejects_missing_required_counts(missing_field) -> None:
    response = {
        field: 1
        for field in ("stargazers_count", "forks_count", "open_issues_count")
        if field != missing_field
    }
    with pytest.raises(ValueError):
        process_repository(response, observed_at=OBSERVED_AT)


@pytest.mark.parametrize(
    "response",
    [
        {
            "stargazers_count": 1,
            "forks_count": 1,
            "open_issues_count": 1,
            "pushed_at": "not-a-timestamp",
        },
        {
            "stargazers_count": 1,
            "forks_count": 1,
            "open_issues_count": 1,
            "pushed_at": "2026-12-19T12:00:00",
        },
        [],
    ],
)
def test_github_rejects_malformed_metadata_and_response(response) -> None:
    with pytest.raises(ValueError):
        process_repository(response, observed_at=OBSERVED_AT)


def test_github_accepts_unavailable_optional_last_push() -> None:
    response = {
        "stargazers_count": 1,
        "forks_count": 2,
        "open_issues_count": 3,
        "pushed_at": None,
    }

    metrics = process_repository(response, observed_at=OBSERVED_AT)

    assert all("last_push_at" not in metric.dimensions for metric in metrics)


def test_pypi_recent_response_produces_all_rolling_download_windows() -> None:
    metrics = process_recent_downloads(
        {
            "package": "requests",
            "type": "recent_downloads",
            "data": {"last_day": 10, "last_week": 70, "last_month": 300},
        },
        expected_package="requests",
        observed_at=OBSERVED_AT,
    )

    assert [(metric.metric_name, metric.metric_value) for metric in metrics] == [
        ("pypi_downloads_daily", 10),
        ("pypi_downloads_weekly", 70),
        ("pypi_downloads_monthly", 300),
    ]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("last_day", None),
        ("last_day", "1"),
        ("last_day", True),
        ("last_day", -1),
        ("last_week", None),
        ("last_week", "1"),
        ("last_week", True),
        ("last_week", -1),
        ("last_month", None),
        ("last_month", "1"),
        ("last_month", True),
        ("last_month", -1),
    ],
)
def test_pypi_rejects_null_wrong_type_and_negative_download_counts(field, value) -> None:
    response = {
        "package": "requests",
        "data": {"last_day": 1, "last_week": 2, "last_month": 3},
    }
    response["data"][field] = value
    with pytest.raises(ValueError):
        process_recent_downloads(
            response,
            expected_package="requests",
            observed_at=OBSERVED_AT,
        )


@pytest.mark.parametrize(
    "response",
    [
        {"package": "requests", "data": []},
        {"data": {"last_day": 1, "last_week": 2, "last_month": 3}},
        {
            "package": "other",
            "data": {"last_day": 1, "last_week": 2, "last_month": 3},
        },
        None,
    ],
)
def test_pypi_rejects_incomplete_or_malformed_response(response) -> None:
    with pytest.raises(ValueError):
        process_recent_downloads(
            response,
            expected_package="requests",
            observed_at=OBSERVED_AT,
        )


@pytest.mark.parametrize("missing_field", ["last_day", "last_week", "last_month"])
def test_pypi_rejects_missing_rolling_window_counts(missing_field) -> None:
    data = {"last_day": 1, "last_week": 2, "last_month": 3}
    del data[missing_field]
    with pytest.raises(ValueError):
        process_recent_downloads(
            {"package": "requests", "data": data},
            expected_package="requests",
            observed_at=OBSERVED_AT,
        )


def test_hacker_news_sums_only_retrieved_hits() -> None:
    metrics = process_story_search(
        {
            "hits": [
                {"objectID": "1", "points": 5, "num_comments": 2},
                {"objectID": "2", "points": 9, "num_comments": 4},
            ],
            "nbHits": 1000,
            "exhaustiveNbHits": False,
        },
        observed_at=OBSERVED_AT,
    )

    assert [(metric.metric_name, metric.metric_value) for metric in metrics] == [
        ("hn_retrieved_story_count", 2),
        ("hn_retrieved_story_points", 14),
        ("hn_retrieved_story_comments", 6),
    ]
    assert all(
        metric.dimensions["sample_scope"] == "retrieved_hits_only"
        for metric in metrics
    )
    assert all(
        metric.dimensions["reported_matching_story_count"] == 1000
        for metric in metrics
    )


def test_hacker_news_empty_results_are_valid_zero_observations() -> None:
    metrics = process_story_search(
        {"hits": [], "nbHits": 0},
        observed_at=OBSERVED_AT,
    )

    assert [metric.metric_value for metric in metrics] == [0, 0, 0]
    assert all(metric.dimensions["retrieved_hit_count"] == 0 for metric in metrics)


@pytest.mark.parametrize(
    "response",
    [
        {},
        {"hits": "not-a-list"},
        {"hits": [{"points": 1}]},
        {"hits": [{"points": None, "num_comments": 1}]},
        {"hits": [{"points": -1, "num_comments": 1}]},
        {"hits": [{"points": 1, "num_comments": True}]},
        {"hits": [None]},
        {"hits": [], "nbHits": "many"},
        {"hits": [], "nbHits": -1},
    ],
)
def test_hacker_news_rejects_invalid_counts(response) -> None:
    with pytest.raises(ValueError):
        process_story_search(response, observed_at=OBSERVED_AT)


def test_hacker_news_allows_unknown_optional_reported_match_count() -> None:
    metrics = process_story_search(
        {"hits": [], "nbHits": None, "other": "optional"},
        observed_at=OBSERVED_AT,
    )
    assert all(
        "reported_matching_story_count" not in metric.dimensions
        for metric in metrics
    )


def test_processors_require_timezone_aware_observation_times() -> None:
    naive = datetime(2026, 12, 19, 12, 0)
    with pytest.raises(ValueError, match="timezone-aware"):
        process_story_search({"hits": []}, observed_at=naive)


def test_retry_call_retries_provider_timeout_and_rate_limit() -> None:
    pauses = []
    calls = 0

    def operation():
        nonlocal calls
        calls += 1
        if calls == 1:
            raise ProviderTimeoutError("timeout")
        if calls == 2:
            raise ProviderHTTPError(429, retry_after="7")
        return {"ok": True}

    result = retry_call(operation, sleep=pauses.append)

    assert result == {"ok": True}
    assert calls == 3
    assert pauses == [1.0, 7.0]


def test_retry_call_does_not_retry_permanent_http_errors() -> None:
    calls = 0

    def operation():
        nonlocal calls
        calls += 1
        raise ProviderHTTPError(404)

    with pytest.raises(ProviderHTTPError):
        retry_call(operation, sleep=lambda _: pytest.fail("unexpected retry"))

    assert calls == 1


def test_retry_call_stops_after_bounded_connection_attempts() -> None:
    calls = 0

    def operation():
        nonlocal calls
        calls += 1
        raise ProviderConnectionError("connection failed")

    with pytest.raises(ProviderConnectionError):
        retry_call(operation, sleep=lambda _: None)

    assert calls == 3


def test_retry_call_defers_rate_limit_when_retry_after_exceeds_budget() -> None:
    with pytest.raises(RuntimeError, match="exceeds"):
        retry_call(
            lambda: (_ for _ in ()).throw(ProviderHTTPError(429, retry_after="120")),
            sleep=lambda _: pytest.fail("must not retry before Retry-After"),
        )


def test_retry_call_uses_one_total_wait_budget() -> None:
    pauses = []
    calls = 0

    def operation():
        nonlocal calls
        calls += 1
        if calls == 1:
            raise ProviderConnectionError("temporary connection failure")
        raise ProviderHTTPError(429, retry_after="60")

    with pytest.raises(RuntimeError, match="exceeds"):
        retry_call(operation, sleep=pauses.append)

    assert calls == 2
    assert pauses == [1.0]
