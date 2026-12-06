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


def http_client(settings: DashboardSettings) -> httpx2.Client:
    """The shared connection pool: base URL, default timeouts and the API key header."""
    headers = {settings.api_key_header: settings.api_key.get_secret_value()} if settings.api_key else {}
    timeout = httpx2.Timeout(settings.timeout.read_s, connect=settings.timeout.connect_s)
    return httpx2.Client(base_url=settings.api_base_url, timeout=timeout, headers=headers)


class _Transport:
    """One call to the API: request ID, retries for idempotent calls, friendly errors."""

    def __init__(self, http: httpx2.Client, prefix: str, retry: RetrySettings) -> None:
        self._http = http
        self._prefix = prefix
        self._retry = retry

    def json(self, method: str, path: str, *, is_retryable: bool, **kwargs: Any) -> Json:  # reason: httpx kwargs
        """The JSON body of a successful call.

        Raises:
            ApiError: on any failure, with a user-facing message.
        """
        body: Json = self.send(method, path, is_retryable=is_retryable, **kwargs).json()
        return body

    def send(self, method: str, path: str, *, is_retryable: bool, **kwargs: Any) -> httpx2.Response:  # reason: httpx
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


class ApiClient:
    """Typed wrapper around the review endpoints: health, summary, findings, remediation and scripts."""

    def __init__(
        self,
        http: httpx2.Client,
        prefix: str,
        retry: RetrySettings,
        actor_header: str,
        execute_timeout: httpx2.Timeout | None = None,
    ) -> None:
        self._http = http
        self._transport = _Transport(http, prefix, retry)
        self._actor_header = actor_header
        self._execute_timeout = execute_timeout  # None: the pool's default timeout

    @classmethod
    def from_settings(cls, settings: DashboardSettings, http: httpx2.Client) -> "ApiClient":
        """Client over the shared connection pool (see `http_client`), with `timeout.execute_read_s` for runs."""
        timeout = httpx2.Timeout(settings.timeout.execute_read_s, connect=settings.timeout.connect_s)
        return cls(http, settings.api_prefix, settings.retry, settings.actor_header, timeout)

    def close(self) -> None:
        """Release the connection pool."""
        self._http.close()

    def health(self) -> Json:
        """`GET /health`. Not retried: the status indicator should answer fast."""
        return self._transport.json("GET", "/health", is_retryable=False)

    # --- idempotent calls: retried on transient errors ----------------------------------------
    def summary(self) -> Json:
        """`GET /summary`."""
        return self._transport.json("GET", "/summary", is_retryable=True)

    def list_findings(self, filters: Params, limit: int, offset: int) -> Json:
        """`GET /findings` with filters and paging."""
        params = {**filters, "limit": limit, "offset": offset}
        return self._transport.json("GET", "/findings", is_retryable=True, params=params)

    def get_finding(self, finding_id: int) -> Json:
        """`GET /findings/{id}` (finding and audit trail)."""
        return self._transport.json("GET", f"/findings/{finding_id}", is_retryable=True)

    def remediation_plan(self, finding_id: int) -> Json:
        """`GET /findings/{id}/remediation`."""
        return self._transport.json("GET", f"/findings/{finding_id}/remediation", is_retryable=True)

    def script(self, script_format: str) -> DownloadedScript:
        """`GET /remediation/script` as a downloadable file."""
        params = {"format": script_format}
        response = self._transport.send("GET", "/remediation/script", is_retryable=True, params=params)
        match = _FILENAME.search(response.headers.get("content-disposition", ""))
        filename = match.group(1) if match else f"remediation.{script_format}"
        return DownloadedScript(filename, response.headers.get("content-type", ""), response.content)

    # --- non-idempotent calls: never retried ------------------------------------------------------
    def act(self, finding_id: int, action: str, actor: str, note: str | None) -> Json:
        """`POST /findings/{id}/{action}` → `{finding, audit}` (a retry would be a 409, so none)."""
        body = {"note": note} if note else None
        headers = {self._actor_header: actor}
        path = f"/findings/{finding_id}/{action}"
        return self._transport.json("POST", path, is_retryable=False, json=body, headers=headers)

    def execute(self, finding_ids: list[int], is_dry_run: bool, confirm: str | None, actor: str) -> Json:
        """`POST /remediation/execute` (ADR 0004). Never retried: a live run changes the cloud."""
        body = {"finding_ids": finding_ids, "dry_run": is_dry_run, "confirm": confirm}
        timeout = {"timeout": self._execute_timeout} if self._execute_timeout else {}
        headers = {self._actor_header: actor}
        path = "/remediation/execute"
        return self._transport.json("POST", path, is_retryable=False, json=body, headers=headers, **timeout)


class RulesClient:
    """The rule customization endpoints."""

    def __init__(self, http: httpx2.Client, prefix: str, retry: RetrySettings, actor_header: str) -> None:
        self._transport = _Transport(http, prefix, retry)
        self._actor_header = actor_header

    @classmethod
    def from_settings(cls, settings: DashboardSettings, http: httpx2.Client) -> "RulesClient":
        """Client over the shared connection pool."""
        return cls(http, settings.api_prefix, settings.retry, settings.actor_header)

    def list_rules(self) -> Json:
        """`GET /rules`: every rule with its effective settings. Retried."""
        return self._transport.json("GET", "/rules", is_retryable=True)

    def save_rule(self, rule_id: str, is_enabled: bool, params: Mapping[str, float], actor: str) -> Json:
        """`PUT /rules/{id}` (idempotent: the same body gives the same state, so retried)."""
        body = {"is_enabled": is_enabled, "params": dict(params)}
        headers = {self._actor_header: actor}
        return self._transport.json("PUT", f"/rules/{rule_id}", is_retryable=True, json=body, headers=headers)

    def reset_rule(self, rule_id: str) -> Json:
        """`DELETE /rules/{id}`: back to the configured defaults (idempotent, retried)."""
        return self._transport.json("DELETE", f"/rules/{rule_id}", is_retryable=True)


class DataClient:
    """The data endpoints: uploads and the analysis run."""

    def __init__(self, http: httpx2.Client, prefix: str, retry: RetrySettings) -> None:
        self._transport = _Transport(http, prefix, retry)

    @classmethod
    def from_settings(cls, settings: DashboardSettings, http: httpx2.Client) -> "DataClient":
        """Client over the shared connection pool."""
        return cls(http, settings.api_prefix, settings.retry)

    def upload(self, filename: str, content: bytes, kind: str | None, provider: str | None) -> Json:
        """`POST /uploads`; kind and provider are detected when omitted. Not retried (duplicate guard)."""
        data = {key: value for key, value in (("kind", kind), ("provider", provider)) if value}
        files = {"file": (filename, content)}
        return self._transport.json("POST", "/uploads", is_retryable=False, data=data, files=files)

    def list_uploads(self, limit: int) -> Json:
        """`GET /uploads`: the newest uploads first."""
        return self._transport.json("GET", "/uploads", is_retryable=True, params={"limit": limit, "offset": 0})

    def run_analysis(self) -> Json:
        """`POST /analysis/run` (idempotent: findings are upserted)."""
        return self._transport.json("POST", "/analysis/run", is_retryable=True)


class SyncClient:
    """The cloud billing sync endpoints (ADR 0003), with their own long timeout."""

    def __init__(self, http: httpx2.Client, prefix: str, retry: RetrySettings, timeout: httpx2.Timeout) -> None:
        self._transport = _Transport(http, prefix, retry)
        self._timeout = timeout

    @classmethod
    def from_settings(cls, settings: DashboardSettings, http: httpx2.Client) -> "SyncClient":
        """Client over the shared connection pool, with `timeout.sync_read_s` for the sync call."""
        timeout = httpx2.Timeout(settings.timeout.sync_read_s, connect=settings.timeout.connect_s)
        return cls(http, settings.api_prefix, settings.retry, timeout)

    def sync_sources(self) -> Json:
        """`GET /sync/sources`: configured billing sources (empty → no sync button). Retried."""
        return self._transport.json("GET", "/sync/sources", is_retryable=True)

    def sync(self, sources: list[str] | None, lookback_days: int | None) -> Json:
        """`POST /sync`. Not retried: it can run for minutes (a re-run is safe)."""
        body = {key: value for key, value in (("sources", sources), ("lookback_days", lookback_days)) if value}
        return self._transport.json("POST", "/sync", is_retryable=False, json=body or None, timeout=self._timeout)
