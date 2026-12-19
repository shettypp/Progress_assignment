"""Network-free tests for provider collector request construction."""

from io import BytesIO
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

import pytest

from app.collectors import github, hacker_news, http, pypi
from app.collectors.http import (
    ProviderHTTPError,
    ProviderResponseError,
    ProviderTimeoutError,
)


class FakeResponse(BytesIO):
    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *args: object) -> None:
        self.close()


def test_github_repository_request_uses_version_and_optional_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured = {}

    def fake_urlopen(request, timeout):
        captured["request"] = request
        captured["timeout"] = timeout
        return FakeResponse(b'{"full_name":"python/cpython"}')

    monkeypatch.setattr(http, "urlopen", fake_urlopen)

    result = github.fetch_repository("python/cpython", token="test-token")

    request = captured["request"]
    assert result["full_name"] == "python/cpython"
    assert request.full_url == "https://api.github.com/repos/python/cpython"
    assert request.get_header("X-github-api-version") == "2022-11-28"
    assert request.get_header("Authorization") == "Bearer test-token"


def test_github_rejects_malformed_repository_name() -> None:
    with pytest.raises(ValueError, match="owner/name"):
        github.fetch_repository("python")


def test_pypi_package_name_is_encoded_and_recent_daily_endpoint_used(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured = {}

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        return FakeResponse(b'{"package":"my package","data":{"last_day":12}}')

    monkeypatch.setattr(http, "urlopen", fake_urlopen)

    result = pypi.fetch_recent_downloads("my package")

    assert result["data"]["last_day"] == 12
    assert captured["url"] == (
        "https://pypistats.org/api/packages/my%20package/recent"
    )


def test_pypi_can_request_one_explicit_period(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured = {}

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        return FakeResponse(b'{"package":"requests","data":{"last_week":12}}')

    monkeypatch.setattr(http, "urlopen", fake_urlopen)

    pypi.fetch_recent_downloads("requests", period="week")

    assert captured["url"].endswith("/requests/recent?period=week")


def test_hacker_news_query_is_bounded_and_encodes_filters(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured = {}

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        return FakeResponse(b'{"hits":[],"nbHits":0}')

    monkeypatch.setattr(http, "urlopen", fake_urlopen)

    result = hacker_news.search_stories(
        "AI tooling", since_epoch=1_700_000_000, hits_per_page=25
    )

    query = parse_qs(urlsplit(captured["url"]).query)
    assert result["nbHits"] == 0
    assert query == {
        "query": ["AI tooling"],
        "tags": ["story"],
        "hitsPerPage": ["25"],
        "numericFilters": ["created_at_i>=1700000000"],
    }


def test_provider_rate_limit_error_preserves_retry_headers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def rate_limited_urlopen(request, timeout):
        raise HTTPError(
            request.full_url,
            429,
            "Too Many Requests",
            {"Retry-After": "30", "X-RateLimit-Reset": "1797665188"},
            None,
        )

    monkeypatch.setattr(http, "urlopen", rate_limited_urlopen)

    with pytest.raises(ProviderHTTPError) as raised:
        http.get_json("https://example.test/data")

    assert raised.value.status_code == 429
    assert raised.value.retry_after == "30"
    assert raised.value.rate_limit_reset == "1797665188"


def test_provider_timeout_is_reported_as_a_connection_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def timeout_urlopen(request, timeout):
        raise TimeoutError("test timeout")

    monkeypatch.setattr(http, "urlopen", timeout_urlopen)

    with pytest.raises(ProviderTimeoutError):
        http.get_json("https://example.test/data", timeout=0.01)


@pytest.mark.parametrize(
    "response",
    [b"not-json", b"[]"],
)
def test_provider_rejects_non_object_or_invalid_json(
    monkeypatch: pytest.MonkeyPatch,
    response: bytes,
) -> None:
    monkeypatch.setattr(http, "urlopen", lambda request, timeout: FakeResponse(response))

    with pytest.raises(ProviderResponseError):
        http.get_json("https://example.test/data")
