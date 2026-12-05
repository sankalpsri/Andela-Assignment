"""AWS scenario: legacy-CUR billing rows, `describe-volumes` inventory, VM CPU metrics."""

import itertools
import random
from collections.abc import Callable
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sample_generator.config import AwsConfig, AwsInstanceSpec, SnapshotSpec
from sample_generator.model import (
    BillingPeriod,
    Charge,
    IdFactory,
    MetricRow,
    PlantedResource,
    ProviderScenario,
    money,
    quantity,
)

PROVIDER = "aws"
HOURS_PER_DAY = 24
ROOT_DEVICE = "/dev/xvda"
# Legacy CUR column names (the export format; not tunable).
COL_RESOURCE_ID = "lineItem/ResourceId"
COL_USAGE_TYPE = "lineItem/UsageType"
COL_PRODUCT_CODE = "lineItem/ProductCode"
COL_USAGE_START = "lineItem/UsageStartDate"
COL_COST = "lineItem/UnblendedCost"
COL_REGION = "product/region"
COL_USAGE_AMOUNT = "lineItem/UsageAmount"
COL_CURRENCY = "lineItem/CurrencyCode"
COL_LINE_ITEM_TYPE = "lineItem/LineItemType"
CUR_COLUMNS = [
    COL_RESOURCE_ID,
    COL_USAGE_TYPE,
    COL_PRODUCT_CODE,
    COL_USAGE_START,
    COL_COST,
    COL_REGION,
    COL_USAGE_AMOUNT,
    COL_CURRENCY,
    COL_LINE_ITEM_TYPE,
]
USAGE_LINE = "Usage"
TAX_LINE = "Tax"
TAX_PRODUCT = "AWS"

# Default provisioned IOPS per volume type, as describe-volumes reports them (type without IOPS -> omitted).
_IOPS_BY_TYPE: dict[str, Callable[[int], int]] = {
    "gp3": lambda _size: 3000,
    "gp2": lambda size: max(100, 3 * size),
}


def _iso(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%S.000Z")


class AwsScenarioBuilder:
    """Builds the AWS half of the sample data set."""

    def __init__(
        self, cfg: AwsConfig, period: BillingPeriod, rng: random.Random, days_per_month: int, metrics_period_days: int
    ) -> None:
        self._cfg = cfg
        self._period = period
        self._rng = rng
        self._ids = IdFactory(rng)
        self._days_per_month = Decimal(days_per_month)
        self._metrics_period_days = metrics_period_days
        self._regions = itertools.cycle(cfg.regions)
        self._volumes: list[dict[str, Any]] = []
        self._out = ProviderScenario()

    def build(self) -> ProviderScenario:
        """Plant all AWS resources and return billing rows, inventory, metrics and the planted list."""
        self._add_instances("idle_instance", self._cfg.instances.idle)
        self._add_instances("busy_instance", self._cfg.instances.busy)
        self._add_unattached_volumes()
        self._add_idle_public_ips()
        self._add_snapshots("old_snapshot", self._cfg.snapshots.old)
        self._add_snapshots("young_snapshot", self._cfg.snapshots.young)
        self._add_s3_buckets()
        self._add_monthly_tax()
        self._out.billing_rows.sort(key=lambda row: (row[COL_USAGE_START], row[COL_RESOURCE_ID]))
        self._out.inventory = {"Volumes": self._volumes}
        return self._out

    # --- resource builders -------------------------------------------------------------------
    def _add_instances(self, role: str, spec: AwsInstanceSpec) -> None:
        hourly = self._cfg.prices.instance_hour[spec.instance_type]
        for _ in range(spec.count):
            instance_id, region = self._ids.aws("i"), next(self._regions)
            self._plant(role, instance_id, region)
            self._bill_daily(
                instance_id,
                region,
                "AmazonEC2",
                f"BoxUsage:{spec.instance_type}",
                Charge(hourly * HOURS_PER_DAY, Decimal(HOURS_PER_DAY)),
                self._period.all_days(),
            )
            cpu = round(self._rng.uniform(*spec.cpu_pct_range), 2)
            self._out.metrics.append(MetricRow(PROVIDER, instance_id, cpu, self._metrics_period_days))
            self._add_volume(
                "attached_volume",
                region,
                self._cfg.root_volume.volume_type,
                self._cfg.root_volume.size_gb,
                attached_to=instance_id,
            )
            self._add_instance_extras(instance_id, region, spec)

    def _add_instance_extras(self, instance_id: str, region: str, spec: AwsInstanceSpec) -> None:
        if spec.public_ip:
            self._add_public_ip("in_use_public_ip", region, "PublicIPv4:InUseAddress")
        if spec.data_transfer_gb_per_day_range:
            for day in self._period.all_days():
                gigabytes = Decimal(self._rng.randint(*spec.data_transfer_gb_per_day_range))
                self._bill(
                    instance_id,
                    region,
                    "AmazonEC2",
                    "DataTransfer-Out-Bytes",
                    Charge(gigabytes * self._cfg.prices.data_transfer_out_gb, gigabytes),
                    day,
                )

    def _add_unattached_volumes(self) -> None:
        spec = self._cfg.unattached_volumes
        for index in range(spec.count):
            volume_type = spec.volume_types[index % len(spec.volume_types)]
            self._add_volume(
                "unattached_volume",
                next(self._regions),
                volume_type,
                self._rng.randint(*spec.size_gb_range),
                attached_to=None,
            )

    def _add_volume(self, role: str, region: str, volume_type: str, size_gb: int, attached_to: str | None) -> None:
        volume_id = self._ids.aws("vol")
        self._plant(role, volume_id, region)
        gb_months = Decimal(size_gb) / self._days_per_month
        daily = Charge(gb_months * self._cfg.prices.ebs_gb_month[volume_type], gb_months)
        self._bill_daily(
            volume_id, region, "AmazonEC2", f"EBS:VolumeUsage.{volume_type}", daily, self._period.all_days()
        )
        self._volumes.append(self._describe_volume(volume_id, region, volume_type, size_gb, attached_to))

    def _describe_volume(
        self, volume_id: str, region: str, volume_type: str, size_gb: int, attached_to: str | None
    ) -> dict[str, Any]:
        created = self._period.created_before_start(self._rng, self._cfg.created_days_before_period_range)
        attachments = [
            {
                "AttachTime": _iso(created),
                "Device": ROOT_DEVICE,
                "InstanceId": instance_id,
                "State": "attached",
                "VolumeId": volume_id,
                "DeleteOnTermination": True,
            }
            for instance_id in [attached_to]
            if instance_id
        ]
        record: dict[str, Any] = {
            "Attachments": attachments,
            "AvailabilityZone": f"{region}a",
            "CreateTime": _iso(created),
            "Encrypted": True,
            "Size": size_gb,
            "SnapshotId": "",
            "State": "in-use" if attachments else "available",
            "VolumeId": volume_id,
            "VolumeType": volume_type,
            "MultiAttachEnabled": False,
            "Tags": [{"Key": "Name", "Value": f"sample-{volume_type}-{size_gb}g"}],
        }
        iops = _IOPS_BY_TYPE.get(volume_type)
        record.update({"Iops": iops(size_gb)} if iops else {})
        return record

    def _add_idle_public_ips(self) -> None:
        for _ in range(self._cfg.idle_public_ips.count):
            self._add_public_ip("idle_public_ip", next(self._regions), "PublicIPv4:IdleAddress")

    def _add_public_ip(self, role: str, region: str, usage_type: str) -> None:
        allocation_id = self._ids.aws("eipalloc")
        self._plant(role, allocation_id, region)
        self._bill_daily(
            allocation_id,
            region,
            "AmazonVPC",
            usage_type,
            Charge(self._cfg.prices.public_ipv4_hour * HOURS_PER_DAY, Decimal(HOURS_PER_DAY)),
            self._period.all_days(),
        )

    def _add_snapshots(self, role: str, spec: SnapshotSpec) -> None:
        for billed_days in spec.billed_days:
            region = next(self._regions)
            snapshot_arn = f"arn:aws:ec2:{region}:{self._cfg.account_id}:snapshot/{self._ids.aws('snap')}"
            self._plant(role, snapshot_arn, region)
            gb_months = Decimal(self._rng.randint(*spec.size_gb_range)) / self._days_per_month
            daily = Charge(gb_months * self._cfg.prices.snapshot_gb_month, gb_months)
            self._bill_daily(
                snapshot_arn, region, "AmazonEC2", "EBS:SnapshotUsage", daily, self._period.last_days(billed_days)
            )

    def _add_s3_buckets(self) -> None:
        spec = self._cfg.s3_buckets
        for index in range(spec.count):
            bucket, region = f"sample-logs-bucket-{index + 1:02d}", next(self._regions)
            self._plant("s3_bucket", bucket, region)
            gb_months = Decimal(self._rng.randint(*spec.size_gb_range)) / self._days_per_month
            daily = Charge(gb_months * self._cfg.prices.s3_gb_month, gb_months)
            self._bill_daily(bucket, region, "AmazonS3", "TimedStorage-ByteHrs", daily, self._period.all_days())

    # --- helpers -------------------------------------------------------------------------------
    def _plant(self, role: str, resource_id: str, region: str) -> None:
        self._out.planted.append(PlantedResource(PROVIDER, role, resource_id, region))

    def _add_monthly_tax(self) -> None:
        """One account-level Tax line per month (no resource ID): ingestion must skip non-usage lines (R7)."""
        usage_by_month: dict[date, Decimal] = {}
        for row in self._out.billing_rows:
            month = date.fromisoformat(row[COL_USAGE_START][:10]).replace(day=1)
            usage_by_month[month] = usage_by_month.get(month, Decimal(0)) + Decimal(row[COL_COST])
        for month, usage_cost in sorted(usage_by_month.items()):
            self._out.billing_rows.append(
                {
                    COL_RESOURCE_ID: "",
                    COL_USAGE_TYPE: "",
                    COL_PRODUCT_CODE: TAX_PRODUCT,
                    COL_USAGE_START: f"{month.isoformat()}T00:00:00Z",
                    COL_COST: money(usage_cost * self._cfg.tax_rate),
                    COL_REGION: "",
                    COL_USAGE_AMOUNT: quantity(Decimal(0)),
                    COL_CURRENCY: self._cfg.currency,
                    COL_LINE_ITEM_TYPE: TAX_LINE,
                }
            )

    def _bill_daily(
        self, resource_id: str, region: str, product: str, usage: str, daily: Charge, days: list[date]
    ) -> None:
        for day in days:
            self._bill(resource_id, region, product, usage, daily, day)

    def _bill(self, resource_id: str, region: str, product: str, usage: str, charge: Charge, day: date) -> None:
        self._out.billing_rows.append(
            {
                COL_RESOURCE_ID: resource_id,
                COL_USAGE_TYPE: f"{self._cfg.usage_type_prefix[region]}{usage}",
                COL_PRODUCT_CODE: product,
                COL_USAGE_START: f"{day.isoformat()}T00:00:00Z",
                COL_COST: money(charge.cost),
                COL_REGION: region,
                COL_USAGE_AMOUNT: quantity(charge.amount),
                COL_CURRENCY: self._cfg.currency,
                COL_LINE_ITEM_TYPE: USAGE_LINE,
            }
        )
