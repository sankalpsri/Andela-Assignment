"""Output writers (CSV / JSON), UTF-8 with LF line endings."""

import csv
import json
from collections.abc import Iterable, Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

from sample_generator.model import MetricRow

METRIC_COLUMNS = ["provider", "resource_id", "avg_cpu_pct", "period_days"]


def write_csv(path: Path, columns: Sequence[str], rows: Iterable[dict[str, Any]]) -> int:
    """Write rows with a header; return the number of data rows written."""
    count = 0
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(columns), lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
            count += 1
    return count


def write_metrics(path: Path, metrics: Iterable[MetricRow]) -> int:
    """Write the metrics CSV and return the number of rows."""
    return write_csv(path, METRIC_COLUMNS, (asdict(metric) for metric in metrics))


def write_json(path: Path, document: Any) -> None:
    """Write a JSON document with a trailing newline (LF line endings)."""
    path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8", newline="\n")
