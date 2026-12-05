"""Azure scenario: cost-details billing rows, `az disk list` inventory, VM CPU metrics.

Realism note: cost exports carry lower-cased ARM resource IDs, while `az` output keeps the original
casing (e.g. `resourceGroups/RG-APP-01`). The generator reproduces that, so normalizers must compare
Azure IDs case-insensitively. Expected findings use the lower-cased (billing) form.
"""

import itertools
import random
from datetime import date
from decimal import Decimal
from typing import Any

from sample_generator.config import AzureConfig, AzureVmSpec
from sample_generator.model import BillingPeriod, IdFactory, MetricRow, PlantedResource, ProviderScenario, money

PROVIDER = "azure"
HOURS_PER_DAY = 24
VM_TYPE = "Microsoft.Compute/virtualMachines"
DISK_TYPE = "Microsoft.Compute/disks"
PUBLIC_IP_TYPE = "Microsoft.Network/publicIPAddresses"
# Azure cost-details column names (the export format; not tunable).
COL_RESOURCE_ID = "ResourceId"
COL_METER_CATEGORY = "MeterCategory"
COL_RESOURCE_GROUP = "ResourceGroup"
COL_LOCATION = "ResourceLocation"
COL_DATE = "Date"
COL_COST = "CostInBillingCurrency"
COST_COLUMNS = [COL_RESOURCE_ID, COL_METER_CATEGORY, COL_RESOURCE_GROUP, COL_LOCATION, COL_DATE, COL_COST]
DATE_FORMAT = "%m/%d/%Y"  # cost-details exports use US dates


class AzureScenarioBuilder:
    """Builds the Azure half of the sample data set."""

    def __init__(
        self, cfg: AzureConfig, period: BillingPeriod, rng: random.Random, days_per_month: int, metrics_period_days: int
    ) -> None:
        self._cfg = cfg
        self._period = period
        self._rng = rng
        self._ids = IdFactory(rng)
        self._days_per_month = Decimal(days_per_month)
        self._metrics_period_days = metrics_period_days
        self._regions = itertools.cycle(cfg.regions)
        self._disks: list[dict[str, Any]] = []
        self._out = ProviderScenario()

    def build(self) -> ProviderScenario:
        """Plant all Azure resources and return billing rows, inventory, metrics and the planted list."""
        self._add_vms("idle", "idle_vm", self._cfg.vms.idle)
        self._add_vms("busy", "busy_vm", self._cfg.vms.busy)
        self._add_unattached_disks()
        self._add_unassociated_public_ips()
        self._out.billing_rows.sort(key=lambda row: (row[COL_DATE][6:], row[COL_DATE], row[COL_RESOURCE_ID]))
        self._out.inventory = self._disks
        return self._out

    # --- resource builders -------------------------------------------------------------------
    def _add_vms(self, label: str, role: str, spec: AzureVmSpec) -> None:
        for index in range(spec.count):
            name, region = f"vm-{label}-{index + 1:02d}", next(self._regions)
            group = f"rg-app-{label}-{index + 1:02d}"
            vm_id = self._arm_id(group, VM_TYPE, name)
            self._plant(role, vm_id, region)
            self._bill_daily(vm_id, "vm", group, region, self._cfg.prices.vm_hour[spec.size] * HOURS_PER_DAY)
            cpu = round(self._rng.uniform(*spec.cpu_pct_range), 2)
            self._out.metrics.append(MetricRow(PROVIDER, vm_id, cpu, self._metrics_period_days))
            os_disk = f"{name}_OsDisk_1_{self._rng.getrandbits(128):032x}"
            self._add_disk(
                "attached_disk",
                group,
                region,
                os_disk,
                self._cfg.os_disk.sku,
                self._cfg.os_disk.size_gb,
                managed_by=vm_id,
            )
            self._add_public_ip("associated_public_ip", group, region, f"{name}-ip")

    def _add_unattached_disks(self) -> None:
        spec = self._cfg.unattached_disks
        for index in range(spec.count):
            sku = spec.skus[index % len(spec.skus)]
            self._add_disk(
                "unattached_disk",
                spec.resource_group,
                next(self._regions),
                f"disk-orphan-{index + 1:02d}",
                sku,
                spec.size_gb,
                managed_by=None,
            )

    def _add_disk(
        self, role: str, group: str, region: str, name: str, sku: str, size_gb: int, managed_by: str | None
    ) -> None:
        disk_id = self._arm_id(group, DISK_TYPE, name)
        self._plant(role, disk_id, region)
        self._bill_daily(disk_id, "disk", group, region, self._cfg.prices.disk_month[sku] / self._days_per_month)
        created = self._period.created_before_start(self._rng, self._cfg.created_days_before_period_range)
        self._disks.append(
            {
                "id": disk_id,
                "name": name,
                "type": DISK_TYPE,
                "location": region,
                "resourceGroup": group.upper(),
                "managedBy": managed_by,
                "diskSizeGB": size_gb,
                "diskState": "Attached" if managed_by else "Unattached",
                "sku": {"name": sku, "tier": sku.split("_")[0]},
                "timeCreated": created.isoformat(timespec="microseconds"),
                "provisioningState": "Succeeded",
                "osType": "Linux" if managed_by else None,
                "tags": {},
            }
        )

    def _add_unassociated_public_ips(self) -> None:
        spec = self._cfg.unassociated_public_ips
        for index in range(spec.count):
            self._add_public_ip(
                "unassociated_public_ip", spec.resource_group, next(self._regions), f"pip-orphan-{index + 1:02d}"
            )

    def _add_public_ip(self, role: str, group: str, region: str, name: str) -> None:
        ip_id = self._arm_id(group, PUBLIC_IP_TYPE, name)
        self._plant(role, ip_id, region)
        self._bill_daily(ip_id, "public_ip", group, region, self._cfg.prices.public_ip_hour * HOURS_PER_DAY)

    # --- helpers -------------------------------------------------------------------------------
    def _arm_id(self, group: str, resource_type: str, name: str) -> str:
        """ARM ID in `az` casing: resource group upper-cased."""
        subscription = f"/subscriptions/{self._cfg.subscription_id}"
        return f"{subscription}/resourceGroups/{group.upper()}/providers/{resource_type}/{name}"

    def _plant(self, role: str, arm_id: str, region: str) -> None:
        self._out.planted.append(PlantedResource(PROVIDER, role, arm_id.lower(), region))

    def _bill_daily(self, arm_id: str, meter_key: str, group: str, region: str, daily_cost: Decimal) -> None:
        for day in self._period.all_days():
            self._bill(arm_id, meter_key, group, region, daily_cost, day)

    def _bill(self, arm_id: str, meter_key: str, group: str, region: str, cost: Decimal, day: date) -> None:
        self._out.billing_rows.append(
            {
                COL_RESOURCE_ID: arm_id.lower(),
                COL_METER_CATEGORY: self._cfg.meter_category[meter_key],
                COL_RESOURCE_GROUP: group,
                COL_LOCATION: region,
                COL_DATE: day.strftime(DATE_FORMAT),
                COL_COST: money(cost),
            }
        )
