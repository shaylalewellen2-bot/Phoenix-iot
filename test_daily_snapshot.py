import unittest

import verify_daily_snapshot


def make_snapshot(previous_hash="GENESIS", amendment_of_hash=None):
    snapshot = {
        "schema_version": "1.0.0-synthetic",
        "mode": "SYNTHETIC_HOLD",
        "log_date_utc": "2026-12-23",
        "prev_snapshot_hash": previous_hash,
        "snapshot_hash": "0" * 64,
        "records": [
            {
                "corridor_city": "Fairfield",
                "apn_bucket": "SYN-APN-001",
                "provider_tier": "NODE_14",
                "cohort_count_bucket": "SUPPRESSED",
                "rent_cap_status": "UNVERIFIED",
                "payee_firewall": "UNVERIFIED",
                "variance_usd": 0.0,
                "verification_state": "CONFIRMED_SYNTHETIC",
                "routing_ref": "SYN-TKT-0001",
            }
        ],
    }
    if amendment_of_hash is not None:
        snapshot["amendment_of_hash"] = amendment_of_hash
    snapshot["snapshot_hash"] = verify_daily_snapshot.compute_snapshot_hash(snapshot)
    return snapshot


class DailySnapshotVerificationTests(unittest.TestCase):
    def test_verifies_synthetic_snapshot_and_hash_chain(self):
        first = make_snapshot()
        second = make_snapshot(previous_hash=first["snapshot_hash"])

        valid, errors = verify_daily_snapshot.verify_snapshots([first, second])

        self.assertTrue(valid, errors)

    def test_rejects_broken_previous_hash_link(self):
        first = make_snapshot()
        second = make_snapshot(previous_hash="f" * 64)

        valid, errors = verify_daily_snapshot.verify_snapshots([first, second])

        self.assertFalse(valid)
        self.assertTrue(any("does not link" in error for error in errors))

    def test_rejects_hash_tampering(self):
        snapshot = make_snapshot()
        snapshot["records"][0]["variance_usd"] = 1.25

        valid, errors = verify_daily_snapshot.verify_snapshots([snapshot])

        self.assertFalse(valid)
        self.assertTrue(any("does not match" in error for error in errors))

    def test_rejects_raw_apn_and_non_synthetic_bucket(self):
        snapshot = make_snapshot()
        snapshot["records"][0]["apn_bucket"] = "0123456789"
        snapshot["snapshot_hash"] = verify_daily_snapshot.compute_snapshot_hash(snapshot)

        valid, errors = verify_daily_snapshot.verify_snapshots([snapshot])

        self.assertFalse(valid)
        self.assertTrue(any("Raw APN-like value" in error for error in errors))
        self.assertTrue(any("SYN-APN-###" in error for error in errors))

    def test_detects_formatted_raw_apn_variants(self):
        for value in (
            "0123456789",
            "012-345-6789",
            "012 345 6789",
            "APN: 012-345-6789",
            "Solano County Parcel 012-345-6789",
            "Assessor's Parcel 012-345-678-9",
        ):
            with self.subTest(value=value):
                self.assertTrue(verify_daily_snapshot.contains_raw_apn(value))

    def test_does_not_flag_buckets_or_iso_dates_as_raw_apns(self):
        for value in (
            "SYN-APN-001",
            "COR-APN-001",
            "2026-12-23",
            "2026-12-23T20:50:00Z",
        ):
            with self.subTest(value=value):
                self.assertFalse(verify_daily_snapshot.contains_raw_apn(value))

    def test_rejects_amendment_to_unknown_snapshot(self):
        snapshot = make_snapshot(amendment_of_hash="f" * 64)

        valid, errors = verify_daily_snapshot.verify_snapshots([snapshot])

        self.assertFalse(valid)
        self.assertTrue(any("earlier verified snapshot" in error for error in errors))

    def test_accepts_amendment_reference_to_prior_snapshot_hash(self):
        original = make_snapshot()
        amendment = make_snapshot(
            previous_hash=original["snapshot_hash"],
            amendment_of_hash=original["snapshot_hash"],
        )

        valid, errors = verify_daily_snapshot.verify_snapshots([original, amendment])

        self.assertTrue(valid, errors)


if __name__ == "__main__":
    unittest.main()
