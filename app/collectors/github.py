"""GitHub REST API collector for public repository metadata."""

import os
from urllib.parse import quote

from app.collectors.http import get_json


API_ROOT = "https://api.github.com"


def fetch_repository(full_name: str, token: str | None = None) -> dict:
    """Fetch one public repository; token is optional and never logged."""
    parts = full_name.strip().split("/")
    if len(parts) != 2 or any(not part or part in {".", ".."} for part in parts):
        raise ValueError("Repository must use the owner/name format.")

    owner, repository = (quote(part, safe="") for part in parts)
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    access_token = token if token is not None else os.environ.get("GITHUB_TOKEN")
    if access_token:
        headers["Authorization"] = f"Bearer {access_token}"

    return get_json(
        f"{API_ROOT}/repos/{owner}/{repository}",
        headers=headers,
    )
