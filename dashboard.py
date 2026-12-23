#!/usr/bin/env python3
"""Read-only Streamlit dashboard for de-identified ledger summaries."""

import csv
import io
from pathlib import Path
from typing import Dict, List, Tuple

import pandas as pd
import run_audit


ROOT = Path(__file__).resolve().parent
DEFAULT_MATRIX = ROOT / "generated" / "PTK_REBRAND_CROSS_REFERENCE_MATRIX.csv"
DEFAULT_AUDIT_LOG = ROOT / "ptk_mp_2026_rev2_cu25_12033_audit_log.csv"


def summarize_csv(content: bytes, filename: str) -> Tuple[str, List[Dict[str, str]]]:
    """Validate a supported CSV and return only its de-identified summary rows."""
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("CSV must be UTF-8 encoded.") from exc

    reader = csv.DictReader(io.StringIO(text, newline=""))
    columns = reader.fieldnames or []
    if not columns:
        raise ValueError("CSV contains no header row.")

    records = list(reader)
    if not records:
        raise ValueError("CSV contains no data records.")
    if any(
        None in record or any(value is None for value in record.values())
        for record in records
    ):
        raise ValueError("CSV contains a row that does not match its header.")

    schema = run_audit.detect_csv_schema(columns, Path(filename))
    if schema == run_audit.SCHEMA_AUDIT_LOG:
        missing = run_audit.REQUIRED_COLUMNS - set(columns)
        if missing:
            raise ValueError(
                f"Audit log is missing required columns: "
                f"{', '.join(sorted(missing))}"
            )
        return schema, run_audit.summarize(records)

    if schema in (run_audit.SCHEMA_VENDOR_EXPORT, run_audit.SCHEMA_CDIAC_EXPORT):
        return schema, run_audit.summarize_external_export(records, columns, schema)

    if schema == run_audit.SCHEMA_CROSS_REFERENCE_MATRIX:
        missing = set(run_audit.OUTPUT_COLUMNS) - set(columns)
        if missing:
            raise ValueError(
                f"Cross-reference matrix is missing required columns: "
                f"{', '.join(sorted(missing))}"
            )
        return schema, records

    raise ValueError(
        "Unsupported CSV schema. Upload an audit log, raw vendor/CDIAC export, "
        "or cross-reference matrix."
    )


def main() -> None:
    import streamlit as st

    st.set_page_config(
        page_title="Phoenix Turnkey Append-Only Ledger",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    st.title("Phoenix Turnkey Ledger Summary")
    st.caption(
        "Read-only, de-identified audit and telemetry summaries. "
        "This dashboard does not append or modify ledger records."
    )

    uploaded_file = st.sidebar.file_uploader("Load CSV Dataset", type=["csv"])
    only_nonroutine = st.sidebar.checkbox(
        "Show nonroutine summaries only", value=False
    )

    if uploaded_file is not None:
        content = uploaded_file.getvalue()
        filename = uploaded_file.name
    else:
        source = DEFAULT_MATRIX if DEFAULT_MATRIX.is_file() else DEFAULT_AUDIT_LOG
        if not source.is_file():
            st.error("No generated matrix or default audit log is available.")
            st.stop()
        try:
            content = source.read_bytes()
        except OSError as exc:
            st.error(f"Could not read the selected ledger file: {exc}")
            st.stop()
        filename = source.name

    try:
        schema, rows = summarize_csv(content, filename)
    except (ValueError, csv.Error) as exc:
        st.error(str(exc))
        st.stop()

    if only_nonroutine:
        rows = [
            row
            for row in rows
            if int(row["nonroutine_status_count"] or 0) > 0
        ]

    total_records = sum(int(row["record_count"] or 0) for row in rows)
    nonroutine_count = sum(
        int(row["nonroutine_status_count"] or 0) for row in rows
    )
    metric_columns = st.columns(3)
    metric_columns[0].metric("Records summarized", total_records)
    metric_columns[1].metric("Nonroutine records", nonroutine_count)
    metric_columns[2].metric("Record types shown", len(rows))
    st.caption(f"Detected schema: `{schema}` · Source: `{filename}`")
    summary_frame = pd.DataFrame(rows, columns=run_audit.OUTPUT_COLUMNS)
    st.dataframe(summary_frame, use_container_width=True, hide_index=True)
    if not summary_frame.empty:
        st.bar_chart(
            summary_frame.set_index("record_type")["record_count"].astype(int)
        )

    output = io.StringIO(newline="")
    writer = csv.DictWriter(
        output, fieldnames=run_audit.OUTPUT_COLUMNS, lineterminator="\n"
    )
    writer.writeheader()
    writer.writerows(summary_frame.to_dict(orient="records"))
    st.download_button(
        label="Download filtered de-identified summary",
        data=output.getvalue().encode("utf-8"),
        file_name="PTK_REBRAND_CROSS_REFERENCE_MATRIX.csv",
        mime="text/csv",
    )


if __name__ == "__main__":
    main()
