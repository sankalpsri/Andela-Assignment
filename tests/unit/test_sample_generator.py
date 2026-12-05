"""The sample generator must plant exactly the requested waste and decoys, deterministically."""

import json
from collections import Counter
from pathlib import Path

import pytest

from generate_samples import DEFAULT_CONFIG, generate
from sample_generator.config import load_config

EXPECTED_FINDINGS = {
    ("aws", "unattached_disk", "high"): 3,
    ("aws", "idle_public_ip", "high"): 2,
    ("aws", "idle_vm", "high"): 2,
    ("aws", "old_snapshot", "suspected"): 2,
    ("azure", "unattached_disk", "high"): 2,
    ("azure", "idle_vm", "high"): 1,
    ("azure", "idle_public_ip", "suspected"): 1,
}
OUTPUT_FILES = {
    "aws_billing.csv",
    "aws_billing.json",
    "azure_billing.csv",
    "azure_billing.json",
    "aws_inventory.json",
    "azure_inventory.json",
    "metrics.csv",
    "expected_findings.json",
}


@pytest.fixture(scope="module")
def output(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("samples")
    generate(load_config(DEFAULT_CONFIG), out)
    return out


def test_writes_all_files(output: Path) -> None:
    assert {path.name for path in output.iterdir()} == OUTPUT_FILES


def test_plants_exact_findings(output: Path) -> None:
    findings = json.loads((output / "expected_findings.json").read_text(encoding="utf-8"))["findings"]
    assert Counter((f["provider"], f["rule_id"], f["confidence"]) for f in findings) == EXPECTED_FINDINGS


def test_decoys_include_required_kinds(output: Path) -> None:
    decoys = json.loads((output / "expected_findings.json").read_text(encoding="utf-8"))["decoys"]
    roles = {d["role"] for d in decoys}
    assert {"attached_volume", "busy_instance", "young_snapshot", "attached_disk", "busy_vm"} <= roles


def test_cpu_ranges_and_snapshot_ages(output: Path) -> None:
    rows = (output / "metrics.csv").read_text(encoding="utf-8").splitlines()[1:]
    cpus = sorted(float(row.split(",")[2]) for row in rows)
    assert all(1.0 <= cpu <= 3.0 for cpu in cpus[:3]) and all(38.0 <= cpu <= 42.0 for cpu in cpus[3:])
    snapshot_days = Counter(
        line.split(",")[0]
        for line in (output / "aws_billing.csv").read_text(encoding="utf-8").splitlines()
        if "SnapshotUsage" in line
    )
    assert sorted(snapshot_days.values()) == [30, 95, 120]


def test_is_deterministic(output: Path, tmp_path: Path) -> None:
    generate(load_config(DEFAULT_CONFIG), tmp_path)
    for name in OUTPUT_FILES:
        assert (tmp_path / name).read_bytes() == (output / name).read_bytes(), name


def test_uses_only_placeholder_account_ids(output: Path) -> None:
    text = (output / "aws_billing.csv").read_text(encoding="utf-8")
    azure = (output / "azure_billing.csv").read_text(encoding="utf-8")
    assert ":123456789012:" in text and text.count("arn:aws:ec2:") == text.count(":123456789012:")
    assert all("/subscriptions/00000000-0000-0000-0000-000000000000/" in line for line in azure.splitlines()[1:])


def test_billing_has_extended_columns_and_tax_lines(output: Path) -> None:
    aws_header = (output / "aws_billing.csv").read_text(encoding="utf-8").splitlines()[0].split(",")
    azure_header = (output / "azure_billing.csv").read_text(encoding="utf-8").splitlines()[0].split(",")
    assert {"lineItem/UsageAmount", "lineItem/CurrencyCode", "lineItem/LineItemType"} <= set(aws_header)
    assert {"MeterSubCategory", "Quantity", "BillingCurrency"} <= set(azure_header)
    aws_rows = json.loads((output / "aws_billing.json").read_text(encoding="utf-8"))
    tax = [row for row in aws_rows if row["lineItem/LineItemType"] == "Tax"]
    assert len(tax) == 4 and all(row["lineItem/ResourceId"] == "" for row in tax)  # Aug-Nov


def test_json_billing_matches_csv(output: Path) -> None:
    aws_csv_rows = len((output / "aws_billing.csv").read_text(encoding="utf-8").splitlines()) - 1
    azure_csv_rows = len((output / "azure_billing.csv").read_text(encoding="utf-8").splitlines()) - 1
    azure_doc = json.loads((output / "azure_billing.json").read_text(encoding="utf-8"))
    assert len(json.loads((output / "aws_billing.json").read_text(encoding="utf-8"))) == aws_csv_rows
    assert len(azure_doc["value"]) == azure_csv_rows
    first = azure_doc["value"][0]
    assert first["type"] == "Microsoft.Consumption/usageDetails"
    assert {"resourceId", "meterCategory", "meterSubCategory", "quantity", "costInBillingCurrency", "date"} <= set(
        first["properties"]
    )
