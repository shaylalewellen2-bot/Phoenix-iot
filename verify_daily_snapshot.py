#!/usr/bin/env python3
"""Verify synthetic daily snapshot schema, hash links, and APN redaction."""

import argparse
import hashlib
import json
import math
import re
import sys
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Dict, List, Tuple


GENESIS = "GENESIS"
HASH_PATTERN = re.compile(r"^[a-f0-9]{64}$")
APN_BUCKET_PATTERN = re.compile(r"^SYN-APN-[0-9]{3}$")
CORRIDOR_BUCKET_PATTERN = re.compile(r"^COR-APN-[0-9]{3}$")
RAW_APN_CANDIDATE_PATTERN = re.compile(
    r"(?<!\d)(?:\d{8,12}|\d{1,4}(?:[-/ ]\d{1,4}){2,3})(?!\d)"
)
APN_LABEL_PATTERN = re.compile(
    r"(?:\bAPN\b|\bPARCEL(?:\s+(?:ID|NUMBER))?\b|"
    r"\bASSESSOR(?:'S)?\s+PARCEL\b)\s*[:#-]?\s*$",
    re.IGNORECASE,
)
ISO_DATE_PATTERN = re.compile(r"\b\d{4}-\d{2}-\d{2}(?:T[^\s]+Z)?\b")
ROUTING_REF_PATTERN = re.compile(r"^SYN-TKT-[0-9]{4}$")
SNAPSHOT_FIELDS = {
    "schema_version",
    "mode",
    "log_date_utc",
    "prev_snapshot_hash",
    "snapshot_hash",
    "records",
}
OPTIONAL_SNAPSHOT_FIELDS = {"amendment_of_hash"}
RECORD_FIELDS = {
    "corridor_city",
    "apn_bucket",
    "provider_tier",
    "cohort_count_bucket",
    "rent_cap_status",
    "payee_firewall",
    "variance_usd",
    "verification_state",
    "routing_ref",
}
CORRIDOR_CITIES = {
    "Benicia",
    "Dixon",
    "Fairfield",
    "Rio Vista",
    "Suisun City",
    "Vacaville",
    "Vallejo",
}
ENUMS = {
    "provider_tier": {"CANB", "SLE_B", "NODE_14", "NODE_15"},
    "cohort_count_bucket": {"SUPPRESSED", "5_TO_9", "10_PLUS"},
    "rent_cap_status": {"PASS", "VARIANCE", "UNVERIFIED"},
    "payee_firewall": {"INDEPENDENT", "FLAGGED", "UNVERIFIED"},
    "verification_state": {"PENDING_RECONCILIATION", "CONFIRMED_SYNTHETIC"},
}


def canonical_snapshot_bytes(snapshot: Dict[str, Any]) -> bytes:
    """Serialize a snapshot for hashing, omitting its self-referential hash."""
    payload = {key: value for key, value in snapshot.items() if key != "snapshot_hash"}
    try:
        canonical = json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Snapshot is not canonicalizable JSON: {exc}") from exc
    return canonical.encode("utf-8")


def compute_snapshot_hash(snapshot: Dict[str, Any]) -> str:
    return hashlib.sha256(canonical_snapshot_bytes(snapshot)).hexdigest()


def contains_raw_apn(value: str) -> bool:
    """Detect likely raw parcel numbers without flagging approved bucket IDs."""
    if APN_BUCKET_PATTERN.fullmatch(value) or CORRIDOR_BUCKET_PATTERN.fullmatch(value):
        return False

    text = ISO_DATE_PATTERN.sub("", value)
    for candidate in RAW_APN_CANDIDATE_PATTERN.finditer(text):
        number = candidate.group()
        groups = re.findall(r"\d+", number)
        digit_count = sum(len(group) for group in groups)
        if not 8 <= digit_count <= 12:
            continue

        prefix = text[max(0, candidate.start() - 48) : candidate.start()]
        if APN_LABEL_PATTERN.search(prefix):
            return True

        if len(groups) == 1:
            return True
        if len(groups) == 3 and len(groups[0]) == 3 and len(groups[1]) == 3:
            return True
        if len(groups) == 4 and all(len(group) >= 2 for group in groups[:3]):
            return True

    return False


def _raw_apn_paths(value: Any, path: str = "snapshot") -> List[str]:
    matches = []
    if isinstance(value, dict):
        for key, child in value.items():
            matches.extend(_raw_apn_paths(child, f"{path}.{key}"))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            matches.extend(_raw_apn_paths(child, f"{path}[{index}]"))
    elif isinstance(value, str) and contains_raw_apn(value):
        matches.append(path)
    return matches


def _validate_record(record: Any, index: int) -> List[str]:
    prefix = f"records[{index}]"
    errors = []
    if not isinstance(record, dict):
        return [f"{prefix} must be an object."]

    missing = RECORD_FIELDS - record.keys()
    extra = record.keys() - RECORD_FIELDS
    if missing:
        errors.append(f"{prefix} is missing fields: {', '.join(sorted(missing))}.")
    if extra:
        errors.append(f"{prefix} has unexpected fields: {', '.join(sorted(extra))}.")

    if "corridor_city" in record and (
        not isinstance(record["corridor_city"], str)
        or record["corridor_city"] not in CORRIDOR_CITIES
    ):
        errors.append(f"{prefix}.corridor_city is outside the synthetic schema.")
    if "apn_bucket" in record:
        if not isinstance(record["apn_bucket"], str) or not APN_BUCKET_PATTERN.fullmatch(
            record["apn_bucket"]
        ):
            errors.append(f"{prefix}.apn_bucket must match SYN-APN-###.")
    for field, allowed in ENUMS.items():
        if field in record and (
            not isinstance(record[field], str) or record[field] not in allowed
        ):
            errors.append(f"{prefix}.{field} has an unsupported value.")
    if "variance_usd" in record:
        value = record["variance_usd"]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            errors.append(f"{prefix}.variance_usd must be a number.")
        elif not math.isfinite(value):
            errors.append(f"{prefix}.variance_usd must be finite.")
        else:
            try:
                if Decimal(str(value)) % Decimal("0.01") != 0:
                    errors.append(f"{prefix}.variance_usd must use cents precision.")
            except InvalidOperation:
                errors.append(f"{prefix}.variance_usd must be a decimal number.")
    if "routing_ref" in record:
        if not isinstance(record["routing_ref"], str) or not ROUTING_REF_PATTERN.fullmatch(
            record["routing_ref"]
        ):
            errors.append(f"{prefix}.routing_ref must match SYN-TKT-####.")

    errors.extend(
        f"Raw APN-like value found at {match}."
        for match in _raw_apn_paths(record, prefix)
    )
    return errors


def validate_snapshot(snapshot: Any, index: int = 0) -> List[str]:
    """Validate the synthetic-only snapshot contract and its stored digest."""
    prefix = f"snapshot[{index}]"
    if not isinstance(snapshot, dict):
        return [f"{prefix} must be an object."]

    errors = []
    missing = SNAPSHOT_FIELDS - snapshot.keys()
    extra = snapshot.keys() - SNAPSHOT_FIELDS - OPTIONAL_SNAPSHOT_FIELDS
    if missing:
        errors.append(f"{prefix} is missing fields: {', '.join(sorted(missing))}.")
    if extra:
        errors.append(f"{prefix} has unexpected fields: {', '.join(sorted(extra))}.")
    if snapshot.get("schema_version") != "1.0.0-synthetic":
        errors.append(f"{prefix}.schema_version must be 1.0.0-synthetic.")
    if snapshot.get("mode") != "SYNTHETIC_HOLD":
        errors.append(f"{prefix}.mode must be SYNTHETIC_HOLD.")

    log_date = snapshot.get("log_date_utc")
    try:
        if not isinstance(log_date, str) or date.fromisoformat(log_date).isoformat() != log_date:
            errors.append(f"{prefix}.log_date_utc must be an ISO 8601 date.")
    except ValueError:
        errors.append(f"{prefix}.log_date_utc must be an ISO 8601 date.")

    previous_hash = snapshot.get("prev_snapshot_hash")
    if not isinstance(previous_hash, str) or (
        previous_hash != GENESIS and not HASH_PATTERN.fullmatch(previous_hash)
    ):
        errors.append(f"{prefix}.prev_snapshot_hash is invalid.")

    stored_hash = snapshot.get("snapshot_hash")
    if not isinstance(stored_hash, str) or not HASH_PATTERN.fullmatch(stored_hash):
        errors.append(f"{prefix}.snapshot_hash is invalid.")
    elif not errors or not (missing or extra):
        try:
            computed_hash = compute_snapshot_hash(snapshot)
            if stored_hash != computed_hash:
                errors.append(f"{prefix}.snapshot_hash does not match the record.")
        except ValueError as exc:
            errors.append(f"{prefix}: {exc}")

    if "amendment_of_hash" in snapshot:
        amendment_hash = snapshot["amendment_of_hash"]
        if amendment_hash is not None and (
            not isinstance(amendment_hash, str)
            or not HASH_PATTERN.fullmatch(amendment_hash)
        ):
            errors.append(f"{prefix}.amendment_of_hash is invalid.")

    records = snapshot.get("records")
    if not isinstance(records, list):
        errors.append(f"{prefix}.records must be an array.")
    else:
        for record_index, record in enumerate(records):
            errors.extend(_validate_record(record, record_index))

    return errors


def verify_snapshots(
    snapshots: List[Dict[str, Any]], expected_genesis: str = GENESIS
) -> Tuple[bool, List[str]]:
    """Verify synthetic schema, canonical digests, chain links, and amendments."""
    errors = []
    known_hashes = set()
    expected_previous_hash = expected_genesis

    for index, snapshot in enumerate(snapshots):
        snapshot_errors = validate_snapshot(snapshot, index)
        errors.extend(snapshot_errors)
        if not isinstance(snapshot, dict):
            continue

        if snapshot.get("prev_snapshot_hash") != expected_previous_hash:
            errors.append(
                f"snapshot[{index}].prev_snapshot_hash does not link to the "
                "previous snapshot."
            )

        amendment_hash = snapshot.get("amendment_of_hash")
        if amendment_hash is not None and amendment_hash not in known_hashes:
            errors.append(
                f"snapshot[{index}].amendment_of_hash does not reference an "
                "earlier verified snapshot."
            )

        try:
            computed_hash = compute_snapshot_hash(snapshot)
        except ValueError:
            continue
        if snapshot.get("snapshot_hash") == computed_hash:
            known_hashes.add(computed_hash)
        expected_previous_hash = computed_hash

    return not errors, errors


def load_snapshots(path: Path) -> List[Dict[str, Any]]:
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".jsonl":
        return [json.loads(line) for line in text.splitlines() if line.strip()]

    data = json.loads(text)
    if isinstance(data, list):
        return data
    if isinstance(data, dict) and isinstance(data.get("snapshots"), list):
        return data["snapshots"]
    return [data]


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Verify a SYNTHETIC_HOLD daily snapshot or snapshot chain."
    )
    parser.add_argument("path", type=Path, help="Synthetic snapshot JSON or JSONL.")
    arguments = parser.parse_args()

    try:
        snapshots = load_snapshots(arguments.path)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        print(f"ERROR: Could not load snapshot file: {exc}", file=sys.stderr)
        return 1

    valid, errors = verify_snapshots(snapshots)
    if valid:
        print(f"PASS: Verified {len(snapshots)} synthetic snapshot(s).")
        return 0

    print(f"FAIL: Found {len(errors)} snapshot verification error(s):")
    for error in errors:
        print(f"  - {error}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
