"""Hacker News Algolia Search API collector."""

from urllib.parse import urlencode

from app.collectors.http import get_json


API_ROOT = "https://hn.algolia.com/api/v1/search"
MAX_HITS_PER_PAGE = 100


def search_stories(
    query: str,
    since_epoch: int | None = None,
    hits_per_page: int = 100,
) -> dict:
    """Search matching stories, optionally bounded to a creation timestamp."""
    search_term = query.strip()
    if not search_term:
        raise ValueError("Search query must not be blank.")
    if not 1 <= hits_per_page <= MAX_HITS_PER_PAGE:
        raise ValueError(f"hits_per_page must be between 1 and {MAX_HITS_PER_PAGE}.")
    if since_epoch is not None and since_epoch < 0:
        raise ValueError("since_epoch must not be negative.")

    parameters = {
        "query": search_term,
        "tags": "story",
        "hitsPerPage": hits_per_page,
    }
    if since_epoch is not None:
        parameters["numericFilters"] = f"created_at_i>={since_epoch}"

    return get_json(
        f"{API_ROOT}?{urlencode(parameters)}",
        headers={"Accept": "application/json"},
    )
