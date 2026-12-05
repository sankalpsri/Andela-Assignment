"""Typed, validated view of config/sample_data.yaml."""

from datetime import date
from decimal import Decimal
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class PeriodConfig(_Strict):
    end_date: date
    days: int = Field(gt=0)


class Expectation(_Strict):
    rule_id: str
    confidence: str


class AwsInstanceSpec(_Strict):
    count: int = Field(ge=0)
    instance_type: str
    cpu_pct_range: tuple[float, float]
    public_ip: bool
    data_transfer_gb_per_day_range: tuple[int, int] | None = None


class AwsInstances(_Strict):
    idle: AwsInstanceSpec
    busy: AwsInstanceSpec


class AwsRootVolume(_Strict):
    volume_type: str
    size_gb: int = Field(gt=0)


class AwsUnattachedVolumes(_Strict):
    count: int = Field(ge=0)
    volume_types: list[str]
    size_gb_range: tuple[int, int]


class CountSpec(_Strict):
    count: int = Field(ge=0)


class SnapshotSpec(_Strict):
    billed_days: list[int]
    size_gb_range: tuple[int, int]


class AwsSnapshots(_Strict):
    old: SnapshotSpec
    young: SnapshotSpec


class SizedCountSpec(_Strict):
    count: int = Field(ge=0)
    size_gb_range: tuple[int, int]


class AwsPrices(_Strict):
    ebs_gb_month: dict[str, Decimal]
    snapshot_gb_month: Decimal
    instance_hour: dict[str, Decimal]
    public_ipv4_hour: Decimal
    data_transfer_out_gb: Decimal
    s3_gb_month: Decimal


class AwsConfig(_Strict):
    account_id: str
    currency: str
    tax_rate: Decimal
    regions: list[str]
    usage_type_prefix: dict[str, str]
    prices: AwsPrices
    instances: AwsInstances
    root_volume: AwsRootVolume
    unattached_volumes: AwsUnattachedVolumes
    idle_public_ips: CountSpec
    snapshots: AwsSnapshots
    s3_buckets: SizedCountSpec
    created_days_before_period_range: tuple[int, int]


class AzureVmSpec(_Strict):
    count: int = Field(ge=0)
    size: str
    cpu_pct_range: tuple[float, float]


class AzureVms(_Strict):
    idle: AzureVmSpec
    busy: AzureVmSpec


class AzureOsDisk(_Strict):
    sku: str
    size_gb: int = Field(gt=0)


class AzureUnattachedDisks(_Strict):
    count: int = Field(ge=0)
    skus: list[str]
    size_gb: int = Field(gt=0)
    resource_group: str


class AzureGroupedCount(_Strict):
    count: int = Field(ge=0)
    resource_group: str


class AzurePrices(_Strict):
    vm_hour: dict[str, Decimal]
    disk_month: dict[str, Decimal]
    public_ip_hour: Decimal


class AzureConfig(_Strict):
    subscription_id: str
    currency: str
    meter_sub_category: dict[str, str]
    regions: list[str]
    meter_category: dict[str, str]
    prices: AzurePrices
    vms: AzureVms
    os_disk: AzureOsDisk
    unattached_disks: AzureUnattachedDisks
    unassociated_public_ips: AzureGroupedCount
    created_days_before_period_range: tuple[int, int]


class SampleConfig(_Strict):
    seed: int
    output_dir: Path
    period: PeriodConfig
    days_per_month: int = Field(gt=0)
    metrics_period_days: int = Field(gt=0)
    expectations: dict[str, Expectation]
    aws: AwsConfig
    azure: AzureConfig


def load_config(path: Path) -> SampleConfig:
    """Load and validate the generator configuration.

    Raises:
        FileNotFoundError: if the file does not exist.
        pydantic.ValidationError: if the content does not match the schema.
    """
    with path.open(encoding="utf-8") as handle:
        return SampleConfig.model_validate(yaml.safe_load(handle))
