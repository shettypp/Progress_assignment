"""Small standard-library HTTP client shared by provider collectors."""

import json
from collections.abc import Mapping
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class ProviderHTTPError(RuntimeError):
    """A provider rejected a request; retry metadata is preserved."""

    def __init__(
        self,
        status_code: int,
        retry_after: str | None = None,
        rate_limit_reset: str | None = None,
    ) -> None:
        self.status_code = status_code
        self.retry_after = retry_after
        self.rate_limit_reset = rate_limit_reset
        super().__init__(f"Provider returned HTTP {status_code}.")


class ProviderConnectionError(RuntimeError):
    """A request could not connect to its provider."""


class ProviderTimeoutError(ProviderConnectionError):
    """A provider request exceeded its configured timeout."""


class ProviderResponseError(RuntimeError):
    """A provider response was not a JSON object."""


def get_json(
    url: str,
    headers: Mapping[str, str] | None = None,
    timeout: float = 15,
) -> dict[str, Any]:
    request_headers = {"User-Agent": "team-data-hub/0.1"}
    if headers:
        request_headers.update(headers)
    request = Request(url, headers=request_headers, method="GET")

    try:
        with urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read())
    except HTTPError as error:
        response_headers = error.headers or {}
        raise ProviderHTTPError(
            status_code=error.code,
            retry_after=response_headers.get("Retry-After"),
            rate_limit_reset=response_headers.get("X-RateLimit-Reset")
            or response_headers.get("RateLimit-Reset"),
        ) from None
    except TimeoutError as error:
        raise ProviderTimeoutError("Provider request timed out.") from error
    except URLError as error:
        if isinstance(error.reason, TimeoutError):
            raise ProviderTimeoutError("Provider request timed out.") from error
        raise ProviderConnectionError("Could not reach the data provider.") from error
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise ProviderResponseError("Provider returned invalid JSON.") from error

    if not isinstance(payload, dict):
        raise ProviderResponseError("Provider response must be a JSON object.")
    return payload
