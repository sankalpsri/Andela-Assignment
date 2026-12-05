"""Upload metadata validation: provider rules per kind (milestone review C2)."""

import pytest
from pydantic import ValidationError

from app.core.enums import Provider, UploadKind
from app.schemas.upload import UploadCreate

SHA = "d" * 64


@pytest.mark.parametrize("kind", [UploadKind.INVENTORY, UploadKind.METRICS])
def test_mixed_provider_kinds_allow_missing_provider(kind: UploadKind) -> None:
    assert UploadCreate(kind=kind, filename="f.json", file_sha256=SHA).provider is None


def test_billing_upload_requires_provider() -> None:
    with pytest.raises(ValidationError, match="provider is required for billing uploads"):
        UploadCreate(kind=UploadKind.BILLING, filename="cur.csv", file_sha256=SHA)


def test_billing_upload_with_provider_is_valid() -> None:
    upload = UploadCreate(provider=Provider.AZURE, kind=UploadKind.BILLING, filename="c.csv", file_sha256=SHA)
    assert upload.provider is Provider.AZURE


def test_rejects_unknown_fields_and_bad_hash() -> None:
    with pytest.raises(ValidationError):
        UploadCreate(kind=UploadKind.METRICS, filename="m.csv", file_sha256="not-a-hash")
    with pytest.raises(ValidationError):
        UploadCreate(kind=UploadKind.METRICS, filename="m.csv", file_sha256=SHA, extra="x")  # type: ignore[call-arg]
