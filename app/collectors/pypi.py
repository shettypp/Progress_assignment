"""PyPI Stats collector for aggregate package download counts."""

from urllib.parse import quote

from app.collectors.http import get_json


API_ROOT = "https://pypistats.org/api/packages"


def fetch_recent_downloads(package: str) -> dict:
    """Fetch the documented recent-download aggregate for one package."""
    package_name = package.strip()
    if not package_name:
        raise ValueError("Package name must not be blank.")

    encoded_package = quote(package_name, safe="")
    return get_json(
        f"{API_ROOT}/{encoded_package}/recent?period=day",
        headers={"Accept": "application/json"},
    )
