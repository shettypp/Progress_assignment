"""PyPI Stats collector for aggregate package download counts."""

from urllib.parse import quote

from app.collectors.http import get_json


API_ROOT = "https://pypistats.org/api/packages"
VALID_PERIODS = {"day", "week", "month"}


def fetch_recent_downloads(package: str, period: str | None = None) -> dict:
    """Fetch the documented recent-download aggregate for one package."""
    package_name = package.strip()
    if not package_name:
        raise ValueError("Package name must not be blank.")
    if period is not None and period not in VALID_PERIODS:
        raise ValueError("period must be day, week, or month.")

    encoded_package = quote(package_name, safe="")
    period_query = f"?period={period}" if period is not None else ""
    return get_json(
        f"{API_ROOT}/{encoded_package}/recent{period_query}",
        headers={"Accept": "application/json"},
    )
