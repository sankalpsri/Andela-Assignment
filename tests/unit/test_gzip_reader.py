"""Gzip support for uploads and sync (R11), with a decompressed-size cap."""

import gzip
import io

import pytest

from app.core.errors import PayloadTooLargeError, ValidationError
from app.core.ingestion.readers import CsvReader, GzipReader, JsonReader


def test_can_read_only_gz_of_a_supported_type() -> None:
    reader = GzipReader(CsvReader(), max_bytes=1000)
    assert reader.can_read("report-1.csv.gz")
    assert reader.can_read("REPORT.CSV.GZ")
    assert not reader.can_read("report.csv")
    assert not reader.can_read("report.parquet.gz")


def test_csv_and_json_rows_come_through() -> None:
    csv_rows = list(GzipReader(CsvReader(), 1000).read(io.BytesIO(gzip.compress(b"a,b\n1,2\n"))))
    assert csv_rows == [{"a": "1", "b": "2"}]
    json_rows = list(GzipReader(JsonReader(("value",)), 1000).read(io.BytesIO(gzip.compress(b'{"value": [{"x": 1}]}'))))
    assert json_rows == [{"x": 1}]


def test_corrupt_gzip_is_a_validation_error() -> None:
    with pytest.raises(ValidationError, match="malformed gzip"):
        list(GzipReader(CsvReader(), 1000).read(io.BytesIO(b"not gzip at all")))


def test_expansion_beyond_the_cap_is_rejected() -> None:
    bomb = gzip.compress(b"a\n" + b"0\n" * 5000)  # ~10 kB from a few dozen bytes
    with pytest.raises(PayloadTooLargeError):
        list(GzipReader(CsvReader(), max_bytes=1000).read(io.BytesIO(bomb)))


def test_gz_upload_goes_through_the_upload_api(client: object) -> None:
    from fastapi.testclient import TestClient

    from tests.sync_fakes import gzipped_sample

    assert isinstance(client, TestClient)
    files = {"file": ("aws_billing.csv.gz", gzipped_sample("aws_billing.csv"))}
    response = client.post("/api/v1/uploads", data={"kind": "billing"}, files=files)
    assert response.status_code == 201, response.text
    assert response.json()["source_format"] == "aws_cur_legacy"
