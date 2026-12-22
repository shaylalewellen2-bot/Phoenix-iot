#!/usr/bin/env python3
"""Inspect the audit CSV and write a de-identified cross-reference summary."""

import csv
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List


ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "ptk_mp_2026_rev2_cu25_12033_audit_log.csv"
OUTPUT = ROOT / "generated" / "PTK_REBRAND_CROSS_REFERENCE_MATRIX.csv"
REQUIRED_COLUMNS = {
    "record_type",
    "timestamp",
    "metric_name",
    "status_or_code",
}
ROUTINE_STATUSES = {"CONFIGURED", "RECORDED_PARCEL"}
SUMMARIES = {
    "financial_reconciliation": (
        "Financial reconciliation data present; independently validate before reliance."
    ),
    "hydraulic_telemetry_node": (
        "Telemetry and equipment status data present; operational details withheld."
    ),
    "parcel_registry": (
        "Parcel records present; identifying and property details withheld."
    ),
    "personal_property_ledger": (
        "Property valuation records present; identifiers and amounts withheld."
    ),
    "disputed_hardware_asset": (
        "Disputed asset records present; item and custodian details withheld."
    ),
}
OUTPUT_COLUMNS = [
    "record_type",
    "record_count",
    "date_range_utc",
    "metric_fields",
    "status_categories",
    "nonroutine_status_count",
    "content_summary",
]


def load_records(path: Path) -> tuple[List[str], List[Dict[str, str]]]:
    with path.open(newline="", encoding="utf-8-sig") as source:
        reader = csv.DictReader(source)
        columns = reader.fieldnames or []
        missing = REQUIRED_COLUMNS - set(columns)
        if missing:
            raise ValueError(f"CSV is missing required columns: {', '.join(sorted(missing))}")

        records = list(reader)
        if not records:
            raise ValueError("CSV contains no audit records.")
        if any(None in record for record in records):
            raise ValueError("CSV contains a row with more fields than its header.")
        return columns, records


def summarize(records: List[Dict[str, str]]) -> List[Dict[str, str]]:
    grouped = defaultdict(list)
    for record in records:
        record_type = record["record_type"].strip()
        timestamp = record["timestamp"].strip()
        metric = record["metric_name"].strip()
        status = record["status_or_code"].strip()
        if not record_type or not metric or not status:
            raise ValueError("CSV contains a blank record type, metric name, or status.")
        try:
            parsed_timestamp = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError(f"Invalid timestamp in record type {record_type!r}.") from exc
        if parsed_timestamp.tzinfo is None:
            raise ValueError(f"Timestamp in record type {record_type!r} has no timezone.")
        parsed_timestamp = parsed_timestamp.astimezone(timezone.utc)
        grouped[record_type].append((parsed_timestamp, metric, status))

    summaries = []
    for record_type in sorted(grouped):
        entries = grouped[record_type]
        statuses = {
            "routine" if status in ROUTINE_STATUSES else "nonroutine"
            for _, _, status in entries
        }
        nonroutine_count = sum(
            status not in ROUTINE_STATUSES for _, _, status in entries
        )
        date_range = sorted(timestamp.date().isoformat() for timestamp, _, _ in entries)
        summaries.append(
            {
                "record_type": record_type,
                "record_count": str(len(entries)),
                "date_range_utc": f"{date_range[0]} to {date_range[-1]}",
                "metric_fields": "; ".join(
                    sorted({metric for _, metric, _ in entries})
                ),
                "status_categories": "; ".join(sorted(statuses)),
                "nonroutine_status_count": str(nonroutine_count),
                "content_summary": SUMMARIES.get(
                    record_type,
                    "Audit records present; source identifiers and values withheld.",
                ),
            }
        )
    return summaries


def main() -> None:
    columns, records = load_records(SOURCE)
    summaries = summarize(records)

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT.open("w", newline="", encoding="utf-8") as destination:
        writer = csv.DictWriter(
            destination, fieldnames=OUTPUT_COLUMNS, lineterminator="\n"
        )
        writer.writeheader()
        writer.writerows(summaries)

    print(f"Inspected columns: {', '.join(columns)}")
    print(f"Inspected {len(records)} audit records across {len(summaries)} record types.")
    print(f"Saved cleaned summary: {OUTPUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
