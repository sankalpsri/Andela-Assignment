"""`AzureCostDetailsSource` against `httpx2.MockTransport`: request, polling, download, errors, SSRF guard."""

import json
from collections.abc import Callable
from datetime import date
from typing import Any

import httpx2
import pytest
from azure.core.exceptions import ClientAuthenticationError

from app.config.settings import AzureSyncSettings
from app.core.errors import ConfigurationError, ProviderError, ProviderTimeoutError
from app.core.sync.models import SyncWindow
from app.providers.azure_cost_details import AUTH_HINT, AzureCostDetailsSource
from app.providers.resilience import RetryPolicy, SourceLimits

WINDOW = SyncWindow(date(2026, 11, 1), date(2026, 12, 6))
LIMITS = SourceLimits(RetryPolicy(max_attempts=3, backoff_base_s=0.001, backoff_max_s=0.002), max_bytes=1000)
SCOPE = "/subscriptions/00000000-0000-0000-0000-000000000001"
REPORT_URL = f"https://management.azure.com{SCOPE}/providers/Microsoft.CostManagement/generateCostDetailsReport"
STATUS_URL = "https://management.azure.com/operations/op-1?api-version=2023-11-01"
BLOB_URL = "https://acct.blob.core.windows.net/reports/part-1.csv?sig=secret"
CSV = b"Date,CostInBillingCurrency\n2026-11-01,1.0\n"

type Reply = Callable[[httpx2.Request], httpx2.Response]


def _settings(**changes: Any) -> AzureSyncSettings:  # reason: pydantic field overrides
    values = {"scope": SCOPE, "management_url": "https://management.azure.com", "api_version": "2023-11-01",
              "metric": "ActualCost", "poll_interval_s": 5, "poll_timeout_s": 15,
              "allowed_blob_host_suffix": ".blob.core.windows.net"} | changes  # fmt: skip
    return AzureSyncSettings(**values)


class _Token:
    token = "t0ken"


class FakeCredential:
    """Hands out a token, or raises the given error."""

    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.scopes: list[str] = []

    def get_token(self, *scopes: str) -> _Token:
        self.scopes.extend(scopes)
        if self.error is not None:
            raise self.error
        return _Token()


def _accepted(location: str = STATUS_URL) -> httpx2.Response:
    return httpx2.Response(202, headers={"location": location})


def _status(state: str, blobs: list[str] | None = None) -> httpx2.Response:
    manifest = {"blobs": [{"blobLink": link} for link in blobs or []]}
    return httpx2.Response(200, json={"status": state, "manifest": manifest})


class Azure:
    """Routes by URL: each route answers from its list (the last answer repeats)."""

    def __init__(self, routes: dict[str, list[httpx2.Response | Exception]]) -> None:
        self.routes = routes
        self.requests: list[httpx2.Request] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        key = str(request.url.copy_with(query=None))
        answers = self.routes[key]
        answer = answers.pop(0) if len(answers) > 1 else answers[0]
        if isinstance(answer, Exception):
            raise answer
        return answer


def _source(
    azure: Azure, credential: FakeCredential | None = None, **changes: Any
) -> tuple[AzureCostDetailsSource, list[float]]:
    sleeps: list[float] = []
    http = httpx2.Client(transport=httpx2.MockTransport(azure))
    source = AzureCostDetailsSource(http, credential or FakeCredential(), _settings(**changes), LIMITS, sleeps.append)
    return source, sleeps


def _routes(*status: httpx2.Response, blob: httpx2.Response | Exception | None = None) -> Azure:
    return Azure({
        REPORT_URL: [_accepted()],
        STATUS_URL.split("?")[0]: list(status),
        BLOB_URL.split("?")[0]: [blob or httpx2.Response(200, content=CSV)],
    })  # fmt: skip


def test_requires_a_scope() -> None:
    with pytest.raises(ConfigurationError):
        _source(_routes(_status("Completed")), scope=None)


def test_request_poll_and_download() -> None:
    azure = _routes(httpx2.Response(202), _status("InProgress"), _status("Completed", [BLOB_URL]))
    credential = FakeCredential()
    source, sleeps = _source(azure, credential)
    (file,) = source.fetch(WINDOW)
    assert (file.name, file.content) == ("azure-cost-details-2026-11-01-2026-12-06-1.csv", CSV)
    assert sleeps == [5, 5]
    request, *polls, download = azure.requests
    assert request.url.params["api-version"] == "2023-11-01"
    assert json.loads(request.content) == {
        "metric": "ActualCost", "timePeriod": {"start": "2026-11-01", "end": "2026-12-06"}
    }  # fmt: skip
    assert request.headers["Authorization"] == "Bearer t0ken"
    assert len(polls) == 3
    assert "Authorization" not in download.headers  # the SAS URL carries its own token
    assert credential.scopes[0] == "https://management.azure.com/.default"
    source.close()


def test_no_data_found_yields_nothing() -> None:
    source, _ = _source(_routes(_status("NoDataFound")))
    assert list(source.fetch(WINDOW)) == []


def test_failed_report_is_a_provider_error() -> None:
    source, _ = _source(_routes(_status("Failed")))
    with pytest.raises(ProviderError, match="status Failed"):
        list(source.fetch(WINDOW))


def test_report_not_ready_in_time_is_a_timeout() -> None:
    source, sleeps = _source(_routes(_status("InProgress")))
    with pytest.raises(ProviderTimeoutError):
        list(source.fetch(WINDOW))
    assert len(sleeps) == 3  # poll_timeout_s / poll_interval_s


def test_throttling_is_retried() -> None:
    azure = Azure({**_routes(_status("NoDataFound")).routes, REPORT_URL: [httpx2.Response(429), _accepted()]})
    source, _ = _source(azure)
    assert list(source.fetch(WINDOW)) == []


def test_forbidden_is_not_retried_and_names_the_error_code() -> None:
    forbidden = httpx2.Response(403, json={"error": {"code": "AuthorizationFailed"}})
    azure = Azure({REPORT_URL: [forbidden]})
    source, _ = _source(azure)
    with pytest.raises(ProviderError, match="403 AuthorizationFailed"):
        list(source.fetch(WINDOW))
    assert len(azure.requests) == 1


def test_non_json_error_uses_the_reason_phrase() -> None:
    source, _ = _source(Azure({REPORT_URL: [httpx2.Response(404, text="<html>")]}))
    with pytest.raises(ProviderError, match="404 Not Found"):
        list(source.fetch(WINDOW))


def test_unexpected_accept_is_an_error() -> None:
    source, _ = _source(Azure({REPORT_URL: [httpx2.Response(200, json={})]}))
    with pytest.raises(ProviderError, match="did not accept"):
        list(source.fetch(WINDOW))


@pytest.mark.parametrize(
    ("location", "blob"),
    [
        ("https://evil.example.com/operations/op-1", BLOB_URL),
        (STATUS_URL, "https://evil.example.com/part-1.csv"),
        (STATUS_URL, "http://acct.blob.core.windows.net/part-1.csv"),
    ],
)
def test_urls_on_unexpected_hosts_are_refused(location: str, blob: str) -> None:
    azure = _routes(_status("Completed", [blob]))
    azure.routes[REPORT_URL] = [_accepted(location)]
    source, _ = _source(azure)
    with pytest.raises(ProviderError, match="unexpected host"):
        list(source.fetch(WINDOW))


def test_timeouts_and_connection_errors_are_retried_then_reported() -> None:
    source, _ = _source(Azure({REPORT_URL: [httpx2.ReadTimeout("slow")]}))
    with pytest.raises(ProviderTimeoutError):
        list(source.fetch(WINDOW))
    source, _ = _source(Azure({REPORT_URL: [httpx2.ConnectError("refused")]}))
    with pytest.raises(ProviderError, match="cannot reach Azure"):
        list(source.fetch(WINDOW))


def test_authentication_failure_gives_a_hint() -> None:
    source, _ = _source(_routes(_status("Completed")), FakeCredential(ClientAuthenticationError("bad secret")))
    with pytest.raises(ProviderError) as caught:
        list(source.fetch(WINDOW))
    assert str(caught.value) == AUTH_HINT


def test_downloads_are_capped() -> None:
    azure = _routes(_status("Completed", [BLOB_URL]), blob=httpx2.Response(200, content=b"x" * 5000))
    source, _ = _source(azure)
    (file,) = source.fetch(WINDOW)
    assert len(file.content) == LIMITS.max_bytes + 1
