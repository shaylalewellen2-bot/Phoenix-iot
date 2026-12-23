import csv
import tempfile
import unittest
from pathlib import Path

import run_audit
import dashboard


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

    def test_dashboard_summarizes_uploaded_audit_log(self):
        content = (
            b"record_type,timestamp,metric_name,status_or_code\n"
            b"telemetry,2026-09-15T00:00:00Z,node_status,CONFIGURED\n"
        )
        schema, rows = dashboard.summarize_csv(content, "audit.csv")

        self.assertEqual(schema, run_audit.SCHEMA_AUDIT_LOG)
        self.assertEqual(rows[0]["record_count"], "1")
        self.assertNotIn("CONFIGURED", str(rows))

    def test_dashboard_rejects_unknown_schema(self):
        with self.assertRaisesRegex(ValueError, "Unsupported CSV schema"):
            dashboard.summarize_csv(
                b"name,description\nExample,Unknown format\n", "unknown.csv"
            )

    def test_dashboard_rejects_short_rows(self):
        content = (
            b"record_type,timestamp,metric_name,status_or_code\n"
            b"telemetry,2026-09-15T00:00:00Z,node_status\n"
        )
        with self.assertRaisesRegex(ValueError, "does not match its header"):
            dashboard.summarize_csv(content, "audit.csv")

    def test_corridor_map_has_all_nodes_and_only_source_level_variance_marker(self):
        names = {node["name"] for node in dashboard.CORRIDOR_NODES}
        self.assertEqual(
            names,
            {
                "Benicia",
                "Dixon",
                "Fairfield",
                "Rio Vista",
                "Suisun City",
                "Vacaville",
                "Vallejo",
                "Unincorporated Solano (Cordelia / Elmira)",
            },
        )
        marked_nodes = [
            node
            for node in dashboard.CORRIDOR_NODES
            if node["variance_marker"] != "—"
        ]
        self.assertEqual([node["name"] for node in marked_nodes], ["Fairfield"])
        self.assertIn("not allocated to a city", marked_nodes[0]["variance_marker"])
        self.assertEqual(marked_nodes[0]["radius"], 2400)
        self.assertEqual(marked_nodes[0]["color"], [220, 38, 38, 230])
        self.assertTrue(
            all(
                38.0 <= node["latitude"] <= 38.5
                and -122.4 <= node["longitude"] <= -121.5
                for node in dashboard.CORRIDOR_NODES
            )
        )

    def test_corridor_deck_has_interactive_node_and_label_layers(self):
        deck = dashboard.build_corridor_deck()
        self.assertEqual(
            [layer.type for layer in deck.layers],
            ["ScatterplotLayer", "TextLayer"],
        )


if __name__ == "__main__":
    unittest.main()
