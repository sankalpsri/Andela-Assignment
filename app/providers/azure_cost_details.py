"""Azure billing source: the Cost Details API (`generateCostDetailsReport`), read-only."""

import json
import math
from collections.abc import Callable, Iterator, Mapping
from datetime import date
from typing import Any, Protocol
from urllib.parse import urlsplit

import httpx2
import structlog
from azure.core.exceptions import ClientAuthenticationError

from app.config.settings import AzureSyncSettings
from app.core.enums import Provider, UploadKind
from app.core.errors import ConfigurationError, ProviderError, ProviderTimeoutError
from app.core.sync.models import FetchedFile, SyncWindow
from app.providers.resilience import SourceLimits, TransientProviderError, call_with_retry, read_capped

logger = structlog.stdlib.get_logger(__name__)

SOURCE_NAME = "azure_cost_details"
REPORT_PATH = "/providers/Microsoft.CostManagement/generateCostDetailsReport"
HTTP_OK, HTTP_ACCEPTED, HTTP_CLIENT_ERROR = 200, 202, 400  # HTTP semantics
TOO_MANY_REQUESTS, SERVER_ERROR = 429, 500  # HTTP semantics: worth retrying
RUNNING_STATES = frozenset({"InProgress", "Queued", "Running"})  # report states while it is generated
AUTH_HINT = (
    "Azure authentication failed (set AZURE_TENANT_ID/AZURE_CLIENT_ID/AZURE_CLIENT_SECRET, "
    "run az login, or use a managed identity)"
)


class AccessToken(Protocol):
    """A bearer token."""

    @property
    def token(self) -> str:
        """The token value."""
        ...


class TokenCredential(Protocol):
    """What this source needs from an azure-identity credential."""

    def get_token(self, *scopes: str) -> AccessToken:
        """A token for the scopes."""
        ...


def _error_code(response: httpx2.Response) -> str:
    try:
        return str(json.loads(response.read())["error"]["code"])
    except (ValueError, KeyError, TypeError):
        return response.reason_phrase or "error"


def _checked(response: httpx2.Response, action: str) -> httpx2.Response:
    """Return successful responses; raise transient (429, 5xx) or final (other 4xx) errors."""
    if response.status_code == TOO_MANY_REQUESTS or response.status_code >= SERVER_ERROR:
        raise TransientProviderError(ProviderError(f"Azure {action} failed: HTTP {response.status_code}"))
    if response.status_code >= HTTP_CLIENT_ERROR:
        raise ProviderError(f"Azure {action} failed: HTTP {response.status_code} {_error_code(response)}")
    return response


def _require_host(url: str, is_allowed: Callable[[str], bool], what: str) -> str:
    """SSRF guard: only https URLs on an expected host are followed (the URL itself is never logged)."""
    parts = urlsplit(url)
    if parts.scheme != "https" or not is_allowed(parts.hostname or ""):
        raise ProviderError(f"Azure returned a {what} URL on an unexpected host")
    return url


class AzureCostDetailsSource:
    """Requests a cost-details report for the window, waits for it, then downloads its CSV blobs."""

    def __init__(
        self,
        http: httpx2.Client,
        credential: TokenCredential,
        settings: AzureSyncSettings,
        limits: SourceLimits,
        sleep: Callable[[float], None],
    ) -> None:
        if settings.scope is None:
            raise ConfigurationError("sync.azure.scope is not set")
        self._http = http
        self._credential = credential
        self._settings = settings
        self._scope = settings.scope
        self._limits = limits
        self._sleep = sleep
        self._management_host = urlsplit(settings.management_url).hostname or ""

    @property
    def name(self) -> str:
        """`azure_cost_details`."""
        return SOURCE_NAME

    @property
    def provider(self) -> Provider:
        """Azure."""
        return Provider.AZURE

    def fetch(self, window: SyncWindow) -> Iterator[FetchedFile]:
        """Yield the report's CSV files (none when Azure has no data for the window).

        Raises:
            ProviderError: a call failed, the report failed, or a URL is on an unexpected host.
            ProviderTimeoutError: a call timed out, or the report was not ready within `poll_timeout_s`.
        """
        blobs = self._wait(self._request_report(window))
        logger.info("azure_cost_report_ready", files=len(blobs))
        for index, blob in enumerate(blobs, start=1):
            url = _require_host(str(blob["blobLink"]), self._is_blob_host, "download")
            name = f"azure-cost-details-{window.start}-{window.end}-{index}.csv"
            yield FetchedFile(name, self._download(url), UploadKind.BILLING, Provider.AZURE)

    def close(self) -> None:
        """Close the HTTP client."""
        self._http.close()

    def _is_blob_host(self, host: str) -> bool:
        return host.endswith(self._settings.allowed_blob_host_suffix)

    def _request_report(self, window: SyncWindow) -> str:
        body = {"metric": self._settings.metric, "timePeriod": {"start": _iso(window.start), "end": _iso(window.end)}}
        url = f"{self._settings.management_url}{self._scope}{REPORT_PATH}"
        params = {"api-version": self._settings.api_version}
        response = self._send("report request", "POST", url, json=body, params=params)
        location = response.headers.get("location")
        if response.status_code != HTTP_ACCEPTED or not location:
            raise ProviderError("Azure did not accept the cost details report request")
        return _require_host(location, lambda host: host == self._management_host, "status")

    def _wait(self, location: str) -> list[Mapping[str, Any]]:
        polls = math.ceil(self._settings.poll_timeout_s / self._settings.poll_interval_s)
        for _ in range(polls):
            response = self._send("report status", "GET", location)
            state: Mapping[str, Any] = response.json() if response.status_code == HTTP_OK else {"status": "InProgress"}
            status = str(state.get("status"))
            if status == "Completed":
                return list(state.get("manifest", {}).get("blobs", []))
            if status == "NoDataFound":
                return []
            if status not in RUNNING_STATES:
                raise ProviderError(f"Azure cost details report ended with status {status}")
            self._sleep(self._settings.poll_interval_s)
        raise ProviderTimeoutError(f"Azure cost details report not ready after {self._settings.poll_timeout_s}s")

    def _send(self, action: str, method: str, url: str, **kwargs: Any) -> httpx2.Response:  # reason: httpx kwargs
        return self._call(
            action, lambda: _checked(self._http.request(method, url, headers=self._auth(), **kwargs), action)
        )

    def _download(self, url: str) -> bytes:
        def get() -> bytes:
            with self._http.stream("GET", url) as response:  # SAS URL: carries its own token, no auth header
                _checked(response, "report download")
                return read_capped(response.iter_bytes(), self._limits.max_bytes)

        return self._call("report download", get)

    def _auth(self) -> dict[str, str]:
        token = self._credential.get_token(f"{self._settings.management_url}/.default").token
        return {"Authorization": f"Bearer {token}"}

    def _call[T](self, action: str, operation: Callable[[], T]) -> T:
        def attempt() -> T:
            try:
                return operation()
            except httpx2.TimeoutException as exc:  # translate: retried
                raise TransientProviderError(ProviderTimeoutError(f"Azure {action} timed out")) from exc
            except httpx2.TransportError as exc:  # translate: retried
                raise TransientProviderError(ProviderError(f"cannot reach Azure ({action})")) from exc
            except ClientAuthenticationError as exc:  # translate: not retried, no SDK details exposed
                raise ProviderError(AUTH_HINT) from exc

        return call_with_retry(self._limits.retry, f"azure.{action}", attempt)


def _iso(day: date) -> str:
    return day.isoformat()
