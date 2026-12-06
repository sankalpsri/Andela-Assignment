"""`AwsCurS3Source` with a fake S3 client: listing, filtering, size cap, retries and error mapping."""

import io
from collections.abc import Mapping
from datetime import UTC, date, datetime
from typing import Any

import pytest
from botocore.exceptions import ClientError, NoCredentialsError, ReadTimeoutError

from app.config.settings import AwsSyncSettings
from app.core.errors import ConfigurationError, ProviderError, ProviderTimeoutError
from app.core.sync.models import SyncWindow
from app.providers.aws_s3_cur import NO_CREDENTIALS_HINT, AwsCurS3Source
from app.providers.resilience import RetryPolicy, SourceLimits

WINDOW = SyncWindow(date(2026, 11, 1), date(2026, 12, 6))
LIMITS = SourceLimits(RetryPolicy(max_attempts=3, backoff_base_s=0.001, backoff_max_s=0.002), max_bytes=100)


def _settings(**changes: Any) -> AwsSyncSettings:  # reason: pydantic field overrides
    values = {"bucket": "billing-exports", "prefix": "cur/", "region": None, "key_pattern": r"\.csv(\.gz)?$",
              "max_files": 2} | changes  # fmt: skip
    return AwsSyncSettings(**values)


def _at(day: int, month: int = 11) -> datetime:
    return datetime(2026, month, day, tzinfo=UTC)


class FakeS3:
    """Two listing pages; `errors` are raised (in order) before answering a call."""

    def __init__(self, objects: Mapping[str, tuple[datetime, bytes]], errors: list[Exception] | None = None) -> None:
        self.objects = dict(objects)
        self.errors = errors or []
        self.list_calls: list[dict[str, Any]] = []
        self.is_closed = False

    def list_objects_v2(self, **kwargs: Any) -> Mapping[str, Any]:  # reason: boto3 keyword API
        self._maybe_fail()
        self.list_calls.append(kwargs)
        keys = sorted(self.objects)
        page = keys[1:] if "ContinuationToken" in kwargs else keys[:1]
        contents = [{"Key": key, "LastModified": self.objects[key][0]} for key in page]
        is_first = "ContinuationToken" not in kwargs
        return {"Contents": contents, "IsTruncated": is_first, "NextContinuationToken": "next" if is_first else None}

    def get_object(self, **kwargs: Any) -> Mapping[str, Any]:  # reason: boto3 keyword API
        self._maybe_fail()
        return {"Body": io.BytesIO(self.objects[kwargs["Key"]][1])}

    def close(self) -> None:
        self.is_closed = True

    def _maybe_fail(self) -> None:
        if self.errors:
            raise self.errors.pop(0)


def _client_error(code: str, status: int) -> ClientError:
    return ClientError({"Error": {"Code": code}, "ResponseMetadata": {"HTTPStatusCode": status}}, "ListObjectsV2")


OBJECTS = {
    "cur/20261101-20261201/a.csv.gz": (_at(20), b"newest"),
    "cur/20261101-20261201/b.csv": (_at(10), b"middle"),
    "cur/20261001-20261101/c.csv": (_at(5), b"oldest"),
    "cur/20261001-20261101/manifest.json": (_at(25), b"{}"),
    "cur/20260901-20261001/d.csv": (_at(1, 10), b"outside window"),
}


def test_requires_a_bucket() -> None:
    with pytest.raises(ConfigurationError):
        AwsCurS3Source(FakeS3({}), _settings(bucket=None), LIMITS)


def test_newest_matching_files_in_the_window_across_pages() -> None:
    s3 = FakeS3(OBJECTS)
    source = AwsCurS3Source(s3, _settings(), LIMITS)
    files = list(source.fetch(WINDOW))
    assert [(f.name, f.content) for f in files] == [
        ("20261101-20261201/a.csv.gz", b"newest"),
        ("20261101-20261201/b.csv", b"middle"),
    ]
    assert [call.get("ContinuationToken") for call in s3.list_calls] == [None, "next"]
    assert s3.list_calls[0] == {"Bucket": "billing-exports", "Prefix": "cur/"}
    source.close()
    assert s3.is_closed


def test_downloads_are_capped() -> None:
    s3 = FakeS3({"cur/x/big.csv": (_at(20), b"x" * 500)})
    (file,) = AwsCurS3Source(s3, _settings(), LIMITS).fetch(WINDOW)
    assert len(file.content) == LIMITS.max_bytes + 1  # ingestion rejects it as too large


def test_throttling_is_retried_then_succeeds() -> None:
    s3 = FakeS3(OBJECTS, [_client_error("SlowDown", 503)])
    assert len(list(AwsCurS3Source(s3, _settings(), LIMITS).fetch(WINDOW))) == 2


def test_timeouts_become_provider_timeouts_after_retries() -> None:
    errors: list[Exception] = [ReadTimeoutError(endpoint_url="https://s3") for _ in range(3)]
    with pytest.raises(ProviderTimeoutError):
        list(AwsCurS3Source(FakeS3(OBJECTS, errors), _settings(), LIMITS).fetch(WINDOW))


def test_access_denied_is_not_retried() -> None:
    s3 = FakeS3(OBJECTS, [_client_error("AccessDenied", 403)])
    with pytest.raises(ProviderError, match="AccessDenied"):
        list(AwsCurS3Source(s3, _settings(), LIMITS).fetch(WINDOW))
    assert s3.list_calls == []


def test_missing_credentials_give_a_hint() -> None:
    with pytest.raises(ProviderError, match="no AWS credentials") as caught:
        list(AwsCurS3Source(FakeS3(OBJECTS, [NoCredentialsError()]), _settings(), LIMITS).fetch(WINDOW))
    assert str(caught.value) == NO_CREDENTIALS_HINT
