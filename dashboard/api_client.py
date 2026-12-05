"""HTTP client of the API: timeouts, retries for idempotent calls, friendly errors (AGENTS §11)."""

import re
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

import httpx2
import structlog
from tenacity import RetryCallState, Retrying, retry_if_exception_type, stop_after_attempt, wait_exponential_jitter

from dashboard.config import DashboardSettings, RetrySettings

logger = structlog.get_logger(__name__)

type Json = dict[str, Any]  # reason: API response bodies, shaped by the OpenAPI contract
type Params = Mapping[str, str | int | float]

TRANSIENT_STATUSES = frozenset({429, 500, 502, 503, 504})  # HTTP semantics: worth retrying
REQUEST_ID_HEADER = "X-Request-ID"
_FILENAME = re.compile(r'filename="([^"]+)"')


class ApiError(Exception):
    """A failed API call, with a message fit for the user (never a stack trace)."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


class _TransientError(Exception):
    """A failure worth retrying; carries the error to show if retries run out."""

    def __init__(self, error: ApiError) -> None:
        super().__init__(error.message)
        self.error = error


@dataclass(frozen=True, slots=True)
class DownloadedScript:
    """A remediation script returned by the API."""

    filename: str
    media_type: str
    content: bytes


def _error_from(response: httpx2.Response) -> ApiError:
    """The problem `detail` when the body is RFC 7807 JSON, else the reason phrase."""
    try:
        detail = str(response.json()["detail"])
    except (ValueError, KeyError, TypeError):
        detail = response.reason_phrase or "request failed"
    return ApiError(detail, response.status_code)


def _log_retry(state: RetryCallState) -> None:
    delay = state.next_action.sleep if state.next_action else 0.0
    logger.warning("api_retry", attempt=state.attempt_number, delay_s=round(delay, 3))


class ApiClient:
    """Typed wrapper around the `/api/v1` endpoints the dashboard uses."""

    def __init__(self, http: httpx2.Client, prefix: str, retry: RetrySettings, actor_header: str) -> None:
        self._http = http
        self._prefix = prefix
        self._retry = retry
        self._actor_header = actor_header

    @classmethod
    def from_settings(cls, settings: DashboardSettings) -> "ApiClient":
        """Client with the configured base URL, timeouts and API key."""
        headers = {settings.api_key_header: settings.api_key.get_secret_value()} if settings.api_key else {}
        timeout = httpx2.Timeout(settings.timeout.read_s, connect=settings.timeout.connect_s)
        http = httpx2.Client(base_url=settings.api_base_url, timeout=timeout, headers=headers)
        return cls(http, settings.api_prefix, settings.retry, settings.actor_header)

    def close(self) -> None:
        """Release the connection pool."""
        self._http.close()

    # --- idempotent calls: retried on transient errors ----------------------------------------
    def summary(self) -> Json:
        """`GET /summary`."""
        return self._json("GET", "/summary", is_retryable=True)

    def list_findings(self, filters: Params, limit: int, offset: int) -> Json:
        """`GET /findings` with filters and paging."""
        params = {**filters, "limit": limit, "offset": offset}
        return self._json("GET", "/findings", is_retryable=True, params=params)

    def get_finding(self, finding_id: int) -> Json:
        """`GET /findings/{id}` (finding and audit trail)."""
        return self._json("GET", f"/findings/{finding_id}", is_retryable=True)

    def remediation_plan(self, finding_id: int) -> Json:
        """`GET /findings/{id}/remediation`."""
        return self._json("GET", f"/findings/{finding_id}/remediation", is_retryable=True)

    def run_analysis(self) -> Json:
        """`POST /analysis/run` (idempotent: findings are upserted)."""
        return self._json("POST", "/analysis/run", is_retryable=True)

    def script(self, script_format: str) -> DownloadedScript:
        """`GET /remediation/script` as a downloadable file."""
        response = self._send("GET", "/remediation/script", is_retryable=True, params={"format": script_format})
        match = _FILENAME.search(response.headers.get("content-disposition", ""))
        filename = match.group(1) if match else f"remediation.{script_format}"
        return DownloadedScript(filename, response.headers.get("content-type", ""), response.content)

    # --- non-idempotent calls: never retried ------------------------------------------------------
    def upload(self, filename: str, content: bytes, kind: str, provider: str | None) -> Json:
        """`POST /uploads` (a retry would hit the duplicate guard, so none)."""
        data = {"kind": kind, **({"provider": provider} if provider else {})}
        return self._json("POST", "/uploads", is_retryable=False, data=data, files={"file": (filename, content)})

    def act(self, finding_id: int, action: str, actor: str, note: str | None) -> Json:
        """`POST /findings/{id}/{action}` → `{finding, audit}` (a retry would be a 409, so none)."""
        body = {"note": note} if note else None
        headers = {self._actor_header: actor}
        return self._json("POST", f"/findings/{finding_id}/{action}", is_retryable=False, json=body, headers=headers)

    # --- plumbing -----------------------------------------------------------------------------
    def _json(self, method: str, path: str, *, is_retryable: bool, **kwargs: Any) -> Json:  # reason: httpx kwargs
        body: Json = self._send(method, path, is_retryable=is_retryable, **kwargs).json()
        return body

    def _send(self, method: str, path: str, *, is_retryable: bool, **kwargs: Any) -> httpx2.Response:  # reason: httpx
        """One call, retried when idempotent.

        Raises:
            ApiError: on any failure, with a user-facing message.
        """
        attempt: Callable[[], httpx2.Response] = lambda: self._once(method, path, **kwargs)  # noqa: E731
        try:
            return self._retrying()(attempt) if is_retryable else attempt()
        except _TransientError as exc:
            logger.error("api_call_failed", method=method, path=path, status=exc.error.status)
            raise exc.error from exc

    def _once(self, method: str, path: str, **kwargs: Any) -> httpx2.Response:  # reason: as above
        headers = {REQUEST_ID_HEADER: uuid.uuid4().hex, **kwargs.pop("headers", {})}
        try:
            response = self._http.request(method, self._prefix + path, headers=headers, **kwargs)
        except httpx2.TimeoutException as exc:
            raise _TransientError(ApiError("The API did not answer in time. Try again.")) from exc
        except httpx2.TransportError as exc:
            raise _TransientError(ApiError("Cannot reach the API. Is it running?")) from exc
        if response.status_code in TRANSIENT_STATUSES:
            raise _TransientError(_error_from(response))
        if response.is_error:
            raise _error_from(response)
        return response

    def _retrying(self) -> Retrying:
        return Retrying(
            stop=stop_after_attempt(self._retry.max_attempts),
            wait=wait_exponential_jitter(
                multiplier=self._retry.backoff_base_s,
                max=self._retry.backoff_max_s,
                jitter=self._retry.backoff_base_s,
            ),
            retry=retry_if_exception_type(_TransientError),
            before_sleep=_log_retry,
            reraise=True,
        )
