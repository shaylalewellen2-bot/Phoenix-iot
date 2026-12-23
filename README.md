# Phoenix-iot
Real time telemetry for iot and micro grid notes

[![Audit Pipeline](https://github.com/shaylalewellen2-bot/Phoenix-iot/actions/workflows/audit-pipeline.yml/badge.svg)](https://github.com/shaylalewellen2-bot/Phoenix-iot/actions/workflows/audit-pipeline.yml)

## Audit log schema

The audit pipeline reads `ptk_mp_2026_rev2_cu25_12033_audit_log.csv` and writes a de-identified summary to `generated/PTK_REBRAND_CROSS_REFERENCE_MATRIX.csv`.

| Column | Type | Purpose |
| --- | --- | --- |
| `record_type` | string | Audit category used to group records in the summary. |
| `timestamp` | ISO 8601 UTC timestamp | Record date and time. |
| `case_reference` | string | Case or project reference. |
| `entity_id` | string | Source entity or asset identifier. |
| `location_or_ref` | string | Location or reference associated with the record. |
| `metric_name` | string | Name of the measured or reconciled metric. |
| `value` | string | Raw metric value as stored in the CSV; may represent numeric or textual values. |
| `unit` | string | Unit associated with the metric value. |
| `status_or_code` | string | Operational or reconciliation status. |
| `notes` | string | Additional source context. |

## Run the audit

```bash
python run_audit.py
```

The pipeline accepts `--source` to inspect another supported CSV:

```bash
python run_audit.py --source nextrequest_26_655_dump.csv
python run_audit.py --source cdiac_cfd_2023_1_assets.csv
```

CSV input is classified before processing. Supported input schemas are:

- **Audit summary log:** `record_type`, `timestamp`, `metric_name`, and `status_or_code`
- **Raw vendor export:** detected by vendor/disbursement filenames or fields
- **Raw CDIAC export:** detected by CDIAC/bond/debt filenames or fields

Raw vendor and CDIAC exports are summarized without including source identifiers or
financial values. The existing cross-reference matrix is an output schema and is not
accepted as a replacement audit-log input.

## Read-only dashboard

Install the optional dashboard dependency and start the read-only Streamlit app:

```bash
python -m pip install -r requirements.txt
streamlit run dashboard.py
```

The dashboard defaults to the generated cross-reference matrix (or the source audit
log if the matrix is unavailable). It accepts supported CSV uploads, validates the
schema, and displays only de-identified summaries. It does not write or append ledger
events. The "8 City Corridor & CDIAC Nodes" tab maps approximate city/hub orientation
points and descriptive corridor roles; its $11.1M variance marker is a source-level
reference, not a city allocation, and requires independent validation.
