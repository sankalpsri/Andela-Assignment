"""AWS billing source: CUR / Data Export files in S3 (read-only: ListObjectsV2, GetObject)."""

import re
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from typing import Any, Protocol

import structlog
from botocore.exceptions import (
    BotoCoreError,
    ClientError,
    ConnectTimeoutError,
    EndpointConnectionError,
    NoCredentialsError,
    ReadTimeoutError,
)

from app.config.settings import AwsSyncSettings
from app.core.enums import Provider, UploadKind
from app.core.errors import ConfigurationError, ProviderError, ProviderTimeoutError
from app.core.field_limits import LONG_LEN
from app.core.sync.models import FetchedFile, SyncWindow
from app.providers.resilience import SourceLimits, TransientProviderError, call_with_retry, read_capped

logger = structlog.stdlib.get_logger(__name__)

SOURCE_NAME = "aws_s3_cur"
READ_CHUNK_BYTES = 1024 * 1024  # download granularity
# S3 error codes that mean "try again later" (throttling and server-side trouble).
TRANSIENT_CODES = frozenset(
    {"Throttling", "ThrottlingException", "SlowDown", "RequestTimeout", "InternalError", "ServiceUnavailable"}
)
TOO_MANY_REQUESTS = 429  # HTTP semantics
SERVER_ERROR = 500  # HTTP semantics: 5xx and above are server-side
NO_CREDENTIALS_HINT = (
    "no AWS credentials found (set AWS_PROFILE or AWS_ACCESS_KEY_ID/AWS_SECRET_ACCESS_KEY, or use a role)"
)


class S3Client(Protocol):
    """The two boto3 S3 calls this source uses."""

    def list_objects_v2(self, **kwargs: Any) -> Mapping[str, Any]:  # reason: boto3 keyword API
        """One page of object metadata."""
        ...

    def get_object(self, **kwargs: Any) -> Mapping[str, Any]:  # reason: boto3 keyword API
        """Object metadata plus a streaming `Body`."""
        ...

    def close(self) -> None:
        """Release the connection pool."""
        ...


@dataclass(frozen=True, slots=True)
class _S3Object:
    key: str
    modified: datetime


def _client_error(exc: ClientError, action: str) -> Exception:
    code = str(exc.response.get("Error", {}).get("Code", "Unknown"))
    status = int(exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode", 0))
    error = ProviderError(f"AWS S3 {action} failed: {code}")
    is_transient = code in TRANSIENT_CODES or status == TOO_MANY_REQUESTS or status >= SERVER_ERROR
    return TransientProviderError(error) if is_transient else error


def _translate(exc: Exception, action: str) -> Exception:
    """Botocore error → retryable `TransientProviderError` or a final `ProviderError`."""
    if isinstance(exc, ConnectTimeoutError | ReadTimeoutError):
        return TransientProviderError(ProviderTimeoutError(f"AWS S3 {action} timed out"))
    if isinstance(exc, EndpointConnectionError):
        return TransientProviderError(ProviderError(f"cannot reach AWS S3 ({action})"))
    if isinstance(exc, NoCredentialsError):
        return ProviderError(NO_CREDENTIALS_HINT)
    if isinstance(exc, ClientError):
        return _client_error(exc, action)
    return ProviderError(f"AWS S3 {action} failed: {type(exc).__name__}")


def _display_name(key: str) -> str:
    """Last two path segments (e.g. `20261101-20261201/report-1.csv.gz`), within the filename limit."""
    return "/".join(key.split("/")[-2:])[-LONG_LEN:]


class AwsCurS3Source:
    """Lists the export prefix, keeps recent matching files (newest first) and downloads them."""

    def __init__(self, client: S3Client, settings: AwsSyncSettings, limits: SourceLimits) -> None:
        if settings.bucket is None:
            raise ConfigurationError("sync.aws.bucket is not set")
        self._client = client
        self._bucket = settings.bucket
        self._prefix = settings.prefix
        self._pattern = re.compile(settings.key_pattern)
        self._max_files = settings.max_files
        self._limits = limits

    @property
    def name(self) -> str:
        """`aws_s3_cur`."""
        return SOURCE_NAME

    @property
    def provider(self) -> Provider:
        """AWS."""
        return Provider.AWS

    def fetch(self, window: SyncWindow) -> Iterator[FetchedFile]:
        """Yield the newest export files modified within the window (at most `max_files`).

        Raises:
            ProviderError: listing or downloading failed (ProviderTimeoutError on timeouts).
        """
        objects = self._recent(window)
        logger.info("s3_export_files_selected", files=len(objects))
        for item in objects:
            yield FetchedFile(_display_name(item.key), self._download(item.key), UploadKind.BILLING, Provider.AWS)

    def close(self) -> None:
        """Close the S3 client."""
        self._client.close()

    def _recent(self, window: SyncWindow) -> list[_S3Object]:
        matching = [
            item for item in self._list() if self._pattern.search(item.key) and item.modified.date() >= window.start
        ]
        return sorted(matching, key=lambda item: item.modified, reverse=True)[: self._max_files]

    def _list(self) -> Iterator[_S3Object]:
        token: str | None = None
        while True:
            arguments = self._list_arguments(token)
            page = self._call("list", partial(self._client.list_objects_v2, **arguments))
            yield from (_S3Object(str(item["Key"]), item["LastModified"]) for item in page.get("Contents", []))
            token = page.get("NextContinuationToken")
            if not page.get("IsTruncated") or not token:
                return

    def _list_arguments(self, token: str | None) -> dict[str, str]:
        arguments = {"Bucket": self._bucket, "Prefix": self._prefix}
        return {**arguments, "ContinuationToken": token} if token else arguments

    def _download(self, key: str) -> bytes:
        def get() -> bytes:
            body = self._client.get_object(Bucket=self._bucket, Key=key)["Body"]
            return read_capped(iter(lambda: body.read(READ_CHUNK_BYTES), b""), self._limits.max_bytes)

        return self._call("download", get)

    def _call[T](self, action: str, operation: Callable[[], T]) -> T:
        def attempt() -> T:
            try:
                return operation()
            except (BotoCoreError, ClientError) as exc:  # translate: SDK error → domain error
                raise _translate(exc, action) from exc

        return call_with_retry(self._limits.retry, f"s3.{action}", attempt)
