import asyncio
import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Dict, List
import urllib.request
import websockets  # pip install websockets


REQUIRED_TOP_LEVEL_KEYS = {
    "schema_version",
    "case_reference",
    "whistleblower_id",
    "filing_date",
    "jurisdiction",
    "financial_reconciliation",
    "hydraulic_telemetry_nodes",
    "parcel_registry",
    "personal_property_ledger",
    "disputed_hardware_assets",
}


class PhoenixTurnkeyIngestor:
    def __init__(self, ws_url: str, rest_url: str, api_token: str | None = None):
        self.ws_url = ws_url
        self.rest_url = rest_url
        self.api_token = api_token
        self.last_hash = "GENESIS"

    def validate_payload(self, payload: Dict[str, Any]) -> None:
        missing = REQUIRED_TOP_LEVEL_KEYS - set(payload.keys())
        if missing:
            raise ValueError(f"Missing required schema keys: {sorted(missing)}")
        if payload.get("schema_version") != "PTK-MP-2026-REV2":
            raise ValueError(f"Unsupported schema_version: {payload.get('schema_version')}")

    def build_ledger_entries(self, payload: Dict[str, Any]) -> List[Dict[str, Any]]:
        self.validate_payload(payload)
        ingested_at = datetime.now(timezone.utc).isoformat()
        entries: List[Dict[str, Any]] = []

        def append_event(domain: str, record_id: str, data: Dict[str, Any]) -> None:
            record = {
                "ingested_at": ingested_at,
                "schema_version": payload["schema_version"],
                "case_reference": payload["case_reference"],
                "whistleblower_id": payload["whistleblower_id"],
                "filing_date": payload["filing_date"],
                "jurisdiction": payload["jurisdiction"],
                "domain": domain,
                "record_id": record_id,
                "data": data,
                "prev_hash": self.last_hash,
            }
            canonical = json.dumps(record, sort_keys=True, separators=(",", ":")).encode("utf-8")
            record_hash = hashlib.sha256(canonical).hexdigest()
            record["entry_hash"] = record_hash
            self.last_hash = record_hash
            entries.append(record)

        append_event(
            "financial_reconciliation",
            payload["financial_reconciliation"]["source_a"],
            payload["financial_reconciliation"],
        )

        for node in payload["hydraulic_telemetry_nodes"]:
            append_event("hydraulic_telemetry_node", node["node_id"], node)

        for parcel in payload["parcel_registry"]:
            append_event("parcel_registry", parcel["axis"], parcel)

        for prop in payload["personal_property_ledger"]:
            append_event("personal_property_ledger", prop["assessment_id"], prop)

        for idx, hw in enumerate(payload["disputed_hardware_assets"], start=1):
            append_event("disputed_hardware_asset", f"HW-{idx:02d}", hw)

        return entries

    async def stream_websocket(self, entries: List[Dict[str, Any]]) -> None:
        headers = {"Authorization": f"Bearer {self.api_token}"} if self.api_token else {}
        async with websockets.connect(self.ws_url, additional_headers=headers) as ws:
            for entry in entries:
                message = json.dumps({
                    "topic": "ptk_ledger:ingest",
                    "event": "append_record",
                    "payload": entry,
                })
                await ws.send(message)
                ack = await ws.recv()
                print("WS ACK:", ack)

    def post_rest_batch(self, entries: List[Dict[str, Any]]) -> Dict[str, Any]:
        body = json.dumps({"entries": entries}).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if self.api_token:
            headers["Authorization"] = f"Bearer {self.api_token}"
        req = urllib.request.Request(self.rest_url, data=body, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))


if __name__ == "__main__":
    with open("ptk_mp_2026_rev2_cu25_12033.json", "r", encoding="utf-8") as f:
        schema_data = json.load(f)

    ingestor = PhoenixTurnkeyIngestor(
        ws_url="ws://localhost:4000/socket/websocket",
        rest_url="http://localhost:4000/api/v1/ptk/ingest",
    )
    ledger_entries = ingestor.build_ledger_entries(schema_data)
    print(f"Prepared {len(ledger_entries)} hash-chained entries.")

    # Uncomment to push over WebSocket or REST once phoenix-iot-dashboard is running:
    # asyncio.run(ingestor.stream_websocket(ledger_entries))
    # print(ingestor.post_rest_batch(ledger_entries))