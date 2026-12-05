"""Format detection and normalization using the real config/ingestion_schemas.yaml."""

from decimal import Decimal

import pytest

from app.config.ingestion import load_ingestion_config
from app.config.settings import Settings
from app.core.enums import Provider, ResourceType, UploadKind
from app.core.errors import ConfigurationError, ValidationError
from app.core.ingestion.classifier import ResourceTypeClassifier
from app.core.ingestion.normalizer import MappedNormalizer
from app.core.ingestion.registry import NormalizerRegistry
from app.core.records import InventoryRecord, LineItemRecord, MetricRecord

AZ_DISK = "/subscriptions/0/resourceGroups/RG-X/providers/Microsoft.Compute/disks/Disk-1"


@pytest.fixture(scope="module")
def registry() -> NormalizerRegistry:
    config = load_ingestion_config(Settings(_env_file=None).ingestion.schemas_path)
    classifier = ResourceTypeClassifier(config.resource_type_rules)
    return NormalizerRegistry([MappedNormalizer(schema, classifier, config.id_case) for schema in config.schemas])


def _cur(**overrides: str) -> dict[str, str]:
    row = {
        "lineItem/ResourceId": "vol-0abc",
        "lineItem/UsageType": "EU-EBS:VolumeUsage.gp3",
        "lineItem/ProductCode": "AmazonEC2",
        "lineItem/UsageStartDate": "2026-08-03T00:00:00Z",
        "lineItem/UnblendedCost": "0.25",
        "product/region": "eu-west-1",
        "lineItem/UsageAmount": "3.33",
        "lineItem/CurrencyCode": "usd",
        "lineItem/LineItemType": "Usage",
        "resourceTags/user:team": "data",
    }
    return {**row, **overrides}


def test_aws_cur_row_is_normalized(registry: NormalizerRegistry) -> None:
    normalizer = registry.detect(UploadKind.BILLING, None, _cur())
    record = normalizer.normalize(_cur())
    assert normalizer.name == "aws_cur_legacy" and isinstance(record, LineItemRecord)
    assert record.resource_type is ResourceType.DISK  # region-prefixed usage type (G5)
    assert (record.billed_cost, record.usage_quantity, record.currency) == (Decimal("0.25"), Decimal("3.33"), "USD")
    assert record.tags == {"user:team": "data"}


@pytest.mark.parametrize(
    "row",
    [_cur(**{"lineItem/LineItemType": "Tax", "lineItem/ResourceId": ""}), _cur(**{"lineItem/ResourceId": ""})],
)
def test_non_usage_or_resource_less_rows_are_skipped(registry: NormalizerRegistry, row: dict[str, str]) -> None:
    assert registry.detect(UploadKind.BILLING, Provider.AWS, row).normalize(row) is None


def test_bad_values_are_rejected(registry: NormalizerRegistry) -> None:
    normalizer = registry.detect(UploadKind.BILLING, None, _cur())
    with pytest.raises(ValidationError, match="billed_cost"):
        normalizer.normalize(_cur(**{"lineItem/UnblendedCost": "n/a"}))
    with pytest.raises(ValidationError, match="usage_type"):
        normalizer.normalize(_cur(**{"lineItem/UsageType": ""}))


def test_azure_ids_are_lower_cased_including_attachment(registry: NormalizerRegistry) -> None:
    row = {
        "id": AZ_DISK,
        "diskState": "Attached",
        "managedBy": AZ_DISK.replace("disks/Disk-1", "virtualMachines/VM"),
        "timeCreated": "2025-01-01T00:00:00+00:00",
    }
    record = registry.detect(UploadKind.INVENTORY, None, row).normalize(row)
    assert isinstance(record, InventoryRecord)
    assert record.resource_id == AZ_DISK.lower() and record.attached_to == record.attached_to.lower()  # type: ignore[union-attr]
    assert record.resource_type == "disk"


def test_azure_usage_details_json_is_detected(registry: NormalizerRegistry) -> None:
    row = {
        "properties": {
            "resourceId": AZ_DISK.lower(),
            "costInBillingCurrency": Decimal("0.5"),
            "meterCategory": "Storage",
            "meterSubCategory": "Premium SSD Managed Disks",
            "date": "2026-08-03T00:00:00.0000000Z",
            "billingCurrency": "USD",
        }
    }
    normalizer = registry.detect(UploadKind.BILLING, None, row)
    record = normalizer.normalize(row)
    assert normalizer.name == "azure_usage_details_json" and isinstance(record, LineItemRecord)
    assert record.resource_type is ResourceType.DISK and record.usage_type == "Premium SSD Managed Disks"


def test_mixed_provider_metrics(registry: NormalizerRegistry) -> None:
    rows = [
        {"provider": "AWS", "resource_id": "i-1", "avg_cpu_pct": "2.5", "period_days": "30"},
        {"provider": "azure", "resource_id": AZ_DISK, "avg_cpu_pct": "40", "period_days": "30"},
    ]
    normalizer = registry.detect(UploadKind.METRICS, None, rows[0])
    records = [normalizer.normalize(row) for row in rows]
    assert normalizer.provider is None
    assert [r.provider for r in records if isinstance(r, MetricRecord)] == [Provider.AWS, Provider.AZURE]


@pytest.mark.parametrize(
    ("overrides", "message"),
    [({"avg_cpu_pct": "140"}, "outside"), ({"period_days": "0"}, "positive"), ({"provider": "gcp"}, "unsupported")],
)
def test_invalid_metrics_are_rejected(registry: NormalizerRegistry, overrides: dict[str, str], message: str) -> None:
    row = {"provider": "aws", "resource_id": "i-1", "avg_cpu_pct": "2.5", "period_days": "30", **overrides}
    with pytest.raises(ValidationError, match=message):
        registry.detect(UploadKind.METRICS, None, row).normalize(row)


def test_unknown_format_and_provider_mismatch(registry: NormalizerRegistry) -> None:
    with pytest.raises(ValidationError, match="no known billing format"):
        registry.detect(UploadKind.BILLING, None, {"foo": "bar"})
    with pytest.raises(ValidationError, match="looks like aws_cur_legacy"):
        registry.detect(UploadKind.BILLING, Provider.AZURE, _cur())


def test_invalid_schema_file_is_a_configuration_error(tmp_path: object) -> None:
    from pathlib import Path

    bad = Path(str(tmp_path)) / "bad.yaml"
    bad.write_text("schemas: []\n", encoding="utf-8")
    with pytest.raises(ConfigurationError):
        load_ingestion_config(bad)


def _azure_csv(tags: str) -> dict[str, str]:
    return {
        "ResourceId": AZ_DISK,
        "MeterCategory": "Storage",
        "MeterSubCategory": "Standard SSD Managed Disks",
        "CostInBillingCurrency": "1.5",
        "Date": "11/30/2026",
        "BillingCurrency": "EUR",
        "Tags": tags,
    }


@pytest.mark.parametrize(
    ("tags", "expected"),
    [('{"env": "prod", "n": 1}', {"env": "prod", "n": "1"}), ("", {})],
)
def test_azure_json_tags_are_parsed(registry: NormalizerRegistry, tags: str, expected: dict[str, str]) -> None:
    row = _azure_csv(tags)
    record = registry.detect(UploadKind.BILLING, None, row).normalize(row)
    assert isinstance(record, LineItemRecord)
    assert record.tags == expected


@pytest.mark.parametrize(("tags", "message"), [("{not json", "invalid JSON"), ('["a"]', "expected a JSON object")])
def test_bad_azure_tags_reject_the_row(registry: NormalizerRegistry, tags: str, message: str) -> None:
    row = _azure_csv(tags)
    with pytest.raises(ValidationError, match=message):
        registry.detect(UploadKind.BILLING, None, row).normalize(row)


@pytest.mark.parametrize("provider_source", [{}, {"provider": "aws", "provider_field": "provider"}])
def test_schema_needs_exactly_one_provider_source(provider_source: dict[str, str]) -> None:
    from pydantic import ValidationError as PydanticValidationError

    from app.core.ingestion.schema import SourceSchema

    with pytest.raises(PydanticValidationError, match="exactly one"):
        SourceSchema(
            name="x", kind=UploadKind.BILLING, signature=("a",), fields={"resource_id": "a"}, **provider_source
        )
