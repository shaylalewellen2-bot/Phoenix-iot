import csv
import tempfile
import unittest
from pathlib import Path

import run_audit


class SchemaDetectionTests(unittest.TestCase):
    def test_detects_audit_summary_log(self):
        columns = ["record_type", "timestamp", "metric_name", "status_or_code"]
        self.assertEqual(
            run_audit.detect_csv_schema(columns),
            run_audit.SCHEMA_AUDIT_LOG,
        )

    def test_detects_cross_reference_matrix(self):
        columns = [
            "record_type",
            "record_count",
            "nonroutine_status_count",
            "content_summary",
        ]
        self.assertEqual(
            run_audit.detect_csv_schema(columns),
            run_audit.SCHEMA_CROSS_REFERENCE_MATRIX,
        )

    def test_detects_vendor_export_by_filename(self):
        self.assertEqual(
            run_audit.detect_csv_schema(
                ["invoice_number", "amount"], Path("nextrequest_dump.csv")
            ),
            run_audit.SCHEMA_VENDOR_EXPORT,
        )

    def test_detects_cdiac_export_by_filename(self):
        self.assertEqual(
            run_audit.detect_csv_schema(
                ["issuer", "principal"], Path("cdiac_cfd_2023_1_assets.csv")
            ),
            run_audit.SCHEMA_CDIAC_EXPORT,
        )

    def test_unknown_schema_is_reported_without_missing_column_error(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "unknown.csv"
            with path.open("w", newline="", encoding="utf-8") as destination:
                writer = csv.writer(destination)
                writer.writerow(["name", "description"])
                writer.writerow(["Example", "Unknown format"])

            schema, columns, records = run_audit.validate_csv_schema(path)

        self.assertEqual(schema, run_audit.SCHEMA_UNKNOWN)
        self.assertEqual(columns, ["name", "description"])
        self.assertEqual(len(records), 1)

    def test_external_export_summary_is_deidentified(self):
        records = [{"vendor_name": "Private", "amount": "123.45"}]
        summary = run_audit.summarize_external_export(
            records,
            ["vendor_name", "amount"],
            run_audit.SCHEMA_VENDOR_EXPORT,
        )
        rendered = str(summary)
        self.assertNotIn("Private", rendered)
        self.assertNotIn("123.45", rendered)


if __name__ == "__main__":
    unittest.main()
