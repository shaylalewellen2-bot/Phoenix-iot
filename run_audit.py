#!/usr/bin/env python3
"""Inspect the audit CSV and write a de-identified cross-reference summary."""

import argparse
import csv
import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple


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

SCHEMA_AUDIT_LOG = "audit_summary_log"
SCHEMA_VENDOR_EXPORT = "raw_vendor_export"
SCHEMA_CDIAC_EXPORT = "raw_cdiac_export"
SCHEMA_CROSS_REFERENCE_MATRIX = "cross_reference_matrix"
SCHEMA_UNKNOWN = "unknown"


def _normalized_column(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def detect_csv_schema(
    columns: List[str], path: Optional[Path] = None
) -> str:
    """Classify a CSV before applying audit-specific validation."""
    normalized = {_normalized_column(column) for column in columns}
    filename = path.name.lower() if path is not None else ""

    if "record_type" in normalized and "timestamp" in normalized:
        if {"metric_name", "status_or_code"} <= normalized:
            return SCHEMA_AUDIT_LOG

    if "record_type" in normalized and "record_count" in normalized:
        if {"nonroutine_status_count", "content_summary"} <= normalized:
            return SCHEMA_CROSS_REFERENCE_MATRIX

    cdiac_markers = {
        "cdiac",
        "bond",
        "debt",
        "par_value",
        "principal",
        "issue_name",
        "maturity",
    }
    if "cdiac" in filename or cdiac_markers & normalized:
        return SCHEMA_CDIAC_EXPORT

    vendor_markers = {
        "vendor",
        "vendor_name",
        "invoice",
        "invoice_number",
        "purchase_order",
        "po_number",
        "disbursement",
        "payment_amount",
        "amount",
    }
    if (
        any(marker in filename for marker in ("nextrequest", "vendor", "disbursement"))
        or vendor_markers & normalized
    ):
        return SCHEMA_VENDOR_EXPORT

    return SCHEMA_UNKNOWN


# Short aliases make the schema helper convenient for external scripts and tests.
detect_schema = detect_csv_schema


def validate_csv_schema(
    path: Path,
) -> Tuple[str, List[str], List[Dict[str, str]]]:
    """Read a CSV, validate its shape, and report the detected schema."""
    with path.open(newline="", encoding="utf-8-sig") as source:
        reader = csv.DictReader(source)
        columns = reader.fieldnames or []
        if not columns:
            raise ValueError("CSV contains no header row.")

        records = list(reader)
        if not records:
            raise ValueError("CSV contains no data records.")
        if any(None in record for record in records):
            raise ValueError("CSV contains a row with more fields than its header.")

    schema = detect_csv_schema(columns, path)
    if schema == SCHEMA_AUDIT_LOG:
        missing = REQUIRED_COLUMNS - set(columns)
        if missing:
            raise ValueError(
                f"Audit log is missing required columns: "
                f"{', '.join(sorted(missing))}"
            )

    return schema, columns, records


validate_schema = validate_csv_schema


def load_records(path: Path) -> tuple[List[str], List[Dict[str, str]]]:
    schema, columns, records = validate_csv_schema(path)
    if schema not in (SCHEMA_AUDIT_LOG,):
        raise ValueError(
            f"Detected {schema}, not an audit summary log. "
            "Use a compatible audit log with record_type, timestamp, "
            "metric_name, and status_or_code columns."
        )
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


def summarize_external_export(
    records: List[Dict[str, str]],
    columns: List[str],
    schema: str,
) -> List[Dict[str, str]]:
    """Create a de-identified, category-level summary for raw exports."""
    date_columns = [
        column
        for column in columns
        if any(
            marker in _normalized_column(column)
            for marker in ("date", "timestamp", "year", "period")
        )
    ]
    dates = []
    for column in date_columns:
        for record in records:
            raw = (record.get(column) or "").strip()
            if not raw:
                continue
            try:
                parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=timezone.utc)
                dates.append(parsed.astimezone(timezone.utc).date().isoformat())
            except ValueError:
                if re.fullmatch(r"\d{4}", raw):
                    dates.append(raw)

    metric_markers = (
        "amount",
        "value",
        "balance",
        "quantity",
        "volume",
        "principal",
        "par",
        "debt",
        "interest",
        "variance",
        "acreage",
    )
    metric_fields = [
        column
        for column in columns
        if any(marker in _normalized_column(column) for marker in metric_markers)
    ]

    status_columns = [
        column
        for column in columns
        if any(
            marker in _normalized_column(column)
            for marker in ("status", "state", "category", "resolution")
        )
    ]
    status_categories = sorted(
        {
            (record.get(column) or "").strip()
            for column in status_columns
            for record in records
            if (record.get(column) or "").strip()
        }
    )

    if dates:
        date_range = f"{min(dates)} to {max(dates)}"
    else:
        date_range = "not available"

    record_type = (
        "raw_vendor_export"
        if schema == SCHEMA_VENDOR_EXPORT
        else "raw_cdiac_export"
    )
    content_summary = (
        "Raw vendor export detected; invoice, vendor, PO, and amount values withheld."
        if schema == SCHEMA_VENDOR_EXPORT
        else "Raw CDIAC export detected; bond, debt, and issuer values withheld."
    )
    return [
        {
            "record_type": record_type,
            "record_count": str(len(records)),
            "date_range_utc": date_range,
            "metric_fields": "; ".join(metric_fields)
            if metric_fields
            else "not detected",
            "status_categories": "; ".join(status_categories)
            if status_categories
            else "not detected",
            "nonroutine_status_count": "0",
            "content_summary": content_summary,
        }
    ]


def main(source: Optional[Path] = None) -> None:
    source = source or SOURCE
    schema, columns, records = validate_csv_schema(source)
    if schema == SCHEMA_AUDIT_LOG:
        summaries = summarize(records)
        inspected_description = (
            f"Inspected {len(records)} audit records across "
            f"{len(summaries)} record types."
        )
    elif schema in (SCHEMA_VENDOR_EXPORT, SCHEMA_CDIAC_EXPORT):
        summaries = summarize_external_export(records, columns, schema)
        inspected_description = (
            f"Inspected {len(records)} raw export records; "
            f"detected {schema}."
        )
    elif schema == SCHEMA_CROSS_REFERENCE_MATRIX:
        raise ValueError(
            "Detected cross-reference matrix, which is an output schema rather "
            "than an audit-log input."
        )
    else:
        raise ValueError(
            "Detected unknown CSV schema. Expected an audit summary log "
            "(record_type, timestamp, metric_name, status_or_code), "
            "a raw vendor export, or a raw CDIAC export."
        )

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT.open("w", newline="", encoding="utf-8") as destination:
        writer = csv.DictWriter(
            destination, fieldnames=OUTPUT_COLUMNS, lineterminator="\n"
        )
        writer.writeheader()
        writer.writerows(summaries)

    print(f"Detected schema: {schema}")
    print(f"Inspected columns: {', '.join(columns)}")
    print(inspected_description)
    print(f"Saved cleaned summary: {OUTPUT.relative_to(ROOT)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Detect and summarize supported audit CSV schemas."
    )
    parser.add_argument(
        "--source",
        type=Path,
        default=SOURCE,
        help="CSV input to inspect (defaults to the repository audit log).",
    )
    arguments = parser.parse_args()
    main(arguments.source)
