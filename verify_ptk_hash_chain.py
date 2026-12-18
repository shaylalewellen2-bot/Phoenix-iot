"""
SHA-256 Hash-Chain Verifier for PTK Ledger Entries (PTK-MP-2026-REV2)
Verifies append-only integrity across exported JSON/JSONL ledger records.
"""

import hashlib
import json
import sys
from typing import Any, Dict, List, Tuple


def compute_entry_hash(record: Dict[str, Any]) -> str:
    """Recompute the canonical SHA-256 hash of a ledger entry excluding entry_hash."""
    payload = {k: v for k, v in record.items() if k != "entry_hash"}
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def verify_chain(entries: List[Dict[str, Any]], expected_genesis: str = "GENESIS") -> Tuple[bool, List[str]]:
    """Verify sequential prev_hash links and individual entry_hash digests."""
    errors: List[str] = []
    expected_prev = expected_genesis

    for idx, entry in enumerate(entries):
        record_id = entry.get("record_id", f"index-{idx}")
        actual_prev = entry.get("prev_hash")
        actual_hash = entry.get("entry_hash")

        if actual_prev != expected_prev:
            errors.append(
                f"[{idx}] {record_id}: prev_hash mismatch "
                f"(expected {expected_prev[:12]}..., got {str(actual_prev)[:12]}...)"
            )

        recomputed = compute_entry_hash(entry)
        if actual_hash != recomputed:
            errors.append(
                f"[{idx}] {record_id}: entry_hash mismatch "
                f"(stored {str(actual_hash)[:12]}..., recomputed {recomputed[:12]}...)"
            )

        expected_prev = actual_hash or recomputed

    return len(errors) == 0, errors


def load_entries(path: str) -> List[Dict[str, Any]]:
    with open(path, "r", encoding="utf-8") as f:
        text = f.read().strip()
        if path.endswith(".jsonl"):
            return [json.loads(line) for line in text.splitlines() if line.strip()]
        data = json.loads(text)
        return data["entries"] if isinstance(data, dict) and "entries" in data else data


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python verify_ptk_hash_chain.py <ledger_export.json|jsonl>")
        sys.exit(1)

    records = load_entries(sys.argv[1])
    ok, errs = verify_chain(records)
    if ok:
        print(f"PASS: Verified {len(records)} chained ledger entries with zero tampering.")
        sys.exit(0)
    else:
        print(f"FAIL: Detected {len(errs)} integrity error(s):")
        for e in errs:
            print("  -", e)
        sys.exit(2)
