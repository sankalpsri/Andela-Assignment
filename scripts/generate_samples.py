"""Generate deterministic sample billing / inventory / metrics files with planted waste.

Usage:
    python -m uv run python scripts/generate_samples.py [--config config/sample_data.yaml] [--output DIR]

Writes (default sample_data/): aws_billing.csv/.json (legacy CUR records), azure_billing.csv (cost details)
and azure_billing.json (Usage Details API shape), aws_inventory.json (describe-volumes),
azure_inventory.json (az disk list), metrics.csv, expected_findings.json. Prints a summary of what was planted.
"""

import argparse
import logging
import random
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sample_generator.aws import COL_LINE_ITEM_TYPE, CUR_COLUMNS, TAX_LINE, AwsScenarioBuilder
from sample_generator.azure import COST_COLUMNS, AzureScenarioBuilder, usage_details_document
from sample_generator.config import SampleConfig, load_config
from sample_generator.expectations import build_expected_findings
from sample_generator.model import BillingPeriod
from sample_generator.writers import write_csv, write_json, write_metrics

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = ROOT / "config" / "sample_data.yaml"
logger = logging.getLogger("generate_samples")


@dataclass(frozen=True)
class GenerationResult:
    """What was written: the expected-findings document and record counts per file."""

    expected: dict[str, Any]
    counts: dict[str, int]
    tax_rows: int


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--output", type=Path, default=None, help="overrides output_dir from the config")
    return parser.parse_args(argv)


def generate(cfg: SampleConfig, output_dir: Path) -> GenerationResult:
    """Build both scenarios, write all files and return what was written.

    Raises:
        OSError: if the output directory or files cannot be written.
    """
    rng = random.Random(cfg.seed)  # noqa: S311  # nosec B311  # seeded synthetic data, not security-sensitive
    period = BillingPeriod(cfg.period.end_date, cfg.period.days)
    aws = AwsScenarioBuilder(cfg.aws, period, rng, cfg.days_per_month, cfg.metrics_period_days).build()
    azure = AzureScenarioBuilder(cfg.azure, period, rng, cfg.days_per_month, cfg.metrics_period_days).build()

    output_dir.mkdir(parents=True, exist_ok=True)
    counts = {
        "aws_billing.csv": write_csv(output_dir / "aws_billing.csv", CUR_COLUMNS, aws.billing_rows),
        "azure_billing.csv": write_csv(output_dir / "azure_billing.csv", COST_COLUMNS, azure.billing_rows),
        "aws_billing.json": len(aws.billing_rows),
        "azure_billing.json": len(azure.billing_rows),
        "metrics.csv": write_metrics(output_dir / "metrics.csv", [*aws.metrics, *azure.metrics]),
        "aws_inventory.json": len(aws.inventory["Volumes"]),
        "azure_inventory.json": len(azure.inventory),
    }
    write_json(output_dir / "aws_billing.json", aws.billing_rows)
    write_json(output_dir / "azure_billing.json", usage_details_document(azure.billing_rows, cfg.azure.subscription_id))
    write_json(output_dir / "aws_inventory.json", aws.inventory)
    write_json(output_dir / "azure_inventory.json", azure.inventory)
    expected = build_expected_findings(cfg, [*aws.planted, *azure.planted])
    write_json(output_dir / "expected_findings.json", expected)
    logger.info("samples_written dir=%s findings=%d", output_dir, len(expected["findings"]))
    tax_rows = sum(row[COL_LINE_ITEM_TYPE] == TAX_LINE for row in aws.billing_rows)
    return GenerationResult(expected, counts, tax_rows)


def _print_summary(result: GenerationResult, output_dir: Path) -> None:
    expected = result.expected
    findings, decoys = expected["findings"], expected["decoys"]
    print(f"Sample data written to {output_dir}  (seed={expected['seed']}, period={expected['period']})")
    print("\nFiles:")
    for name, count in result.counts.items():
        print(f"  {name:<24} {count:>6} {'rows' if 'billing' in name or name.endswith('.csv') else 'records'}")
    print("  expected_findings.json")
    print(f"  (aws billing includes {result.tax_rows} account-level Tax lines that ingestion must skip)")
    print(f"\nPlanted findings ({len(findings)}):")
    by_rule = Counter((f["provider"], f["rule_id"], f["confidence"]) for f in findings)
    for (provider, rule, confidence), count in sorted(by_rule.items()):
        print(f"  {provider:<6} {rule:<16} {confidence:<10} x{count}")
    print(f"\nDecoys / noise that must NOT be flagged ({len(decoys)}):")
    for (provider, role), count in sorted(Counter((d["provider"], d["role"]) for d in decoys).items()):
        print(f"  {provider:<6} {role:<22} x{count}")


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    args = _parse_args(sys.argv[1:] if argv is None else argv)
    cfg = load_config(args.config)
    output_dir = args.output or (ROOT / cfg.output_dir)
    _print_summary(generate(cfg, output_dir), output_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
