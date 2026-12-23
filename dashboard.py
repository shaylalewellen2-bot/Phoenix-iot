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
CORRIDOR_NODES = [
    {
        "name": "Benicia",
        "latitude": 38.0494,
        "longitude": -122.1586,
        "corridor_role": "Industrial and Port Transition Corridor",
        "variance_marker": "—",
        "radius": 1400,
        "color": [13, 148, 136, 210],
    },
    {
        "name": "Dixon",
        "latitude": 38.4455,
        "longitude": -121.8233,
        "corridor_role": "Agribotics and Controlled-Environment Agriculture Node",
        "variance_marker": "—",
        "radius": 1400,
        "color": [13, 148, 136, 210],
    },
    {
        "name": "Fairfield",
        "latitude": 38.2494,
        "longitude": -122.0399,
        "corridor_role": "Framework HQ · CFD No. 2023-1 source reference",
        "variance_marker": (
            "$11,100,000 source-level target variance; not allocated to a city"
        ),
        "radius": 2400,
        "color": [220, 38, 38, 230],
    },
    {
        "name": "Rio Vista",
        "latitude": 38.1558,
        "longitude": -121.6913,
        "corridor_role": "Delta Energy and Eastern Corridor Anchor",
        "variance_marker": "—",
        "radius": 1400,
        "color": [13, 148, 136, 210],
    },
    {
        "name": "Suisun City",
        "latitude": 38.2382,
        "longitude": -122.0402,
        "corridor_role": "Rail and Car-Free Micro-Transit Connector",
        "variance_marker": "—",
        "radius": 1400,
        "color": [13, 148, 136, 210],
    },
    {
        "name": "Vacaville",
        "latitude": 38.3566,
        "longitude": -121.9877,
        "corridor_role": "Workforce and Logistics Node",
        "variance_marker": "—",
        "radius": 2200,
        "color": [13, 148, 136, 210],
    },
    {
        "name": "Vallejo",
        "latitude": 38.1041,
        "longitude": -122.2566,
        "corridor_role": "Maritime and Workforce Node",
        "variance_marker": "—",
        "radius": 2000,
        "color": [13, 148, 136, 210],
    },
    {
        "name": "Unincorporated Solano (Cordelia / Elmira)",
        "latitude": 38.2102,
        "longitude": -122.1264,
        "corridor_role": "Inter-City E-Bike and Agricultural Supply Link",
        "variance_marker": "—",
        "radius": 1200,
        "color": [59, 130, 246, 200],
    },
]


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


def build_corridor_deck():
    import pydeck as pdk

    nodes = CORRIDOR_NODES
    return pdk.Deck(
        layers=[
            pdk.Layer(
                "ScatterplotLayer",
                data=nodes,
                get_position="[longitude, latitude]",
                get_fill_color="color",
                get_radius="radius",
                radius_min_pixels=5,
                radius_max_pixels=18,
                pickable=True,
                auto_highlight=True,
            ),
            pdk.Layer(
                "TextLayer",
                data=nodes,
                get_position="[longitude, latitude]",
                get_text="name",
                get_size=13,
                get_color=[39, 39, 42],
                get_pixel_offset=[0, 14],
                get_alignment_baseline="'top'",
            ),
        ],
        initial_view_state=pdk.ViewState(
            latitude=38.2494,
            longitude=-122.0000,
            zoom=8.4,
            pitch=25,
        ),
        map_style="https://basemaps.cartocdn.com/gl/positron-gl-style/style.json",
        tooltip={
            "html": (
                "<b>{name}</b><br/>"
                "Role: {corridor_role}<br/>"
                "Approximate coordinates: {latitude}, {longitude}<br/>"
                "CFD No. 2023-1 variance: {variance_marker}"
            ),
            "style": {
                "backgroundColor": "#18181b",
                "color": "white",
            },
        },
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

    summary_tab, corridor_tab = st.tabs(
        ["Ledger Summary", "8 City Corridor & CDIAC Nodes"]
    )
    with summary_tab:
        summary_rows = rows
        if only_nonroutine:
            summary_rows = [
                row
                for row in rows
                if int(row["nonroutine_status_count"] or 0) > 0
            ]

        total_records = sum(
            int(row["record_count"] or 0) for row in summary_rows
        )
        nonroutine_count = sum(
            int(row["nonroutine_status_count"] or 0) for row in summary_rows
        )
        metric_columns = st.columns(3)
        metric_columns[0].metric("Records summarized", total_records)
        metric_columns[1].metric("Nonroutine records", nonroutine_count)
        metric_columns[2].metric("Record types shown", len(summary_rows))
        st.caption(f"Detected schema: `{schema}` · Source: `{filename}`")
        summary_frame = pd.DataFrame(
            summary_rows, columns=run_audit.OUTPUT_COLUMNS
        )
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

    with corridor_tab:
        st.subheader("Solano County 8 City Corridor")
        st.caption(
            "City and hub coordinates are approximate orientation points, not "
            "facility locations. Corridor roles are descriptive. The $11.1M "
            "CFD No. 2023-1 target variance is a source-level reference associated "
            "with Fairfield ACFR records; it is not allocated to any city and "
            "requires independent validation."
        )
        st.pydeck_chart(build_corridor_deck(), use_container_width=True, height=560)
        map_rows = [
            {
                "Node": node["name"],
                "Latitude (approx.)": node["latitude"],
                "Longitude (approx.)": node["longitude"],
                "Corridor Role": node["corridor_role"],
                "CFD No. 2023-1 Variance Marker": node["variance_marker"],
            }
            for node in CORRIDOR_NODES
        ]
        st.dataframe(pd.DataFrame(map_rows), use_container_width=True, hide_index=True)


if __name__ == "__main__":
    main()
