"""CSV / JSON readers and reader selection."""

import io

import pytest

from app.core.errors import ValidationError
from app.core.ingestion.readers import CsvReader, JsonReader
from app.core.ingestion.registry import ReaderRegistry

ENVELOPES = ("value", "Volumes")


def test_csv_reader_handles_bom_and_quotes() -> None:
    data = '\ufeffa,b\n1,"x, y"\n'.encode()
    assert list(CsvReader().read(io.BytesIO(data))) == [{"a": "1", "b": "x, y"}]


def test_csv_reader_rejects_undecodable_bytes() -> None:
    with pytest.raises(ValidationError, match="malformed CSV"):
        list(CsvReader().read(io.BytesIO(b"a,b\n\xff\xfe,1\n")))


@pytest.mark.parametrize("document", [b'[{"a": 1}]', b'{"value": [{"a": 1}]}', b'{"Volumes": [{"a": 1}]}'])
def test_json_reader_unwraps_envelopes(document: bytes) -> None:
    assert [dict(r) for r in JsonReader(ENVELOPES).read(io.BytesIO(document))] == [{"a": 1}]


@pytest.mark.parametrize(
    ("document", "message"),
    [(b"{not json", "malformed JSON"), (b'{"items": []}', "array or an object"), (b"[1, 2]", "not a JSON object")],
)
def test_json_reader_rejects_bad_documents(document: bytes, message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        list(JsonReader(ENVELOPES).read(io.BytesIO(document)))


def test_json_numbers_are_decimals() -> None:
    row = next(JsonReader(ENVELOPES).read(io.BytesIO(b'[{"cost": 0.1}]')))
    assert str(row["cost"]) == "0.1" and type(row["cost"]).__name__ == "Decimal"


def test_reader_registry_selects_by_extension() -> None:
    registry = ReaderRegistry([CsvReader(), JsonReader(ENVELOPES)])
    assert isinstance(registry.for_filename("X.CSV"), CsvReader)
    assert isinstance(registry.for_filename("a.json"), JsonReader)
    with pytest.raises(ValidationError, match=r"unsupported file type '\.xlsx'"):
        registry.for_filename("a.xlsx")
