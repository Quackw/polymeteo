#!/usr/bin/env python3
"""Build the frozen 47-market settlement identity table locally."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.settlement_source_identity_v1 import build_event_settlement_contract


DEFAULT_FIXTURE = ROOT / "config/settlement_source_identity_47_markets_v1.json"
DEFAULT_OUTPUT = ROOT / "outputs/settlement_source_identity_v1"
DEFAULT_OFFICIAL_AUDIT = ROOT / "reports/analysis/polymarket_settlement_source_audit.json"


def _read(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("fixture must be an object")
    return payload


def _official_event_contracts(
    rows: list[Mapping[str, Any]],
    *,
    stations: set[str],
) -> dict[str, dict[str, Any]]:
    """Return exact event evidence only when the audit row is self-consistent."""

    contracts: dict[str, dict[str, Any]] = {}
    ambiguous: set[str] = set()
    for row in rows:
        station = str(row.get("icao") or "").upper()
        if station not in stations or station in ambiguous:
            continue
        if row.get("event_found") is not True:
            continue
        if row.get("source_match_status") != "match" or row.get("timezone_status") != "match":
            continue
        if list(row.get("issues") or []):
            continue
        local_date = str(row.get("local_date") or "")
        if local_date != "2026-08-22":
            continue
        if station in contracts:
            # Duplicate station/date evidence is ambiguous and must not be
            # resolved by first/last wins.
            contracts.pop(station, None)
            ambiguous.add(station)
            continue
        event = {
            "id": "",
            "slug": str(row.get("event_slug") or ""),
            "declared_station_code": str(row.get("declared_station_code") or ""),
            "declared_station_name": str(row.get("declared_station_name") or ""),
            "description": str(row.get("rule_excerpt") or ""),
            "resolutionSource": str(row.get("resolution_source_url") or ""),
            "resolution_table_or_field": str(row.get("resolution_table_or_field") or ""),
            "source_precision": str(row.get("source_precision") or ""),
            "finalization_rule": str(row.get("finalization_rule") or ""),
            "contract_fetched_at_utc": str(row.get("contract_fetched_at_utc") or ""),
        }
        candidate = build_event_settlement_contract(
            market_station=station,
            market_date=local_date,
            event=event,
            fetched_at_utc=str(row.get("contract_fetched_at_utc") or "") or None,
        )
        # An incomplete fresh row must never mask a previously proven exact
        # contract.  Contradictions remain useful and fail closed; incomplete
        # evidence simply does not participate in the overlay.
        if candidate["identity_status"] in {"MATCH", "MISMATCH"}:
            contracts[station] = event
    return contracts


def build_audit(
    fixture: Mapping[str, Any],
    *,
    generated_at_utc: str,
    official_rows: list[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    stations = [str(value).upper() for value in fixture.get("markets") or []]
    if len(stations) != 47 or len(set(stations)) != 47:
        raise ValueError("frozen fixture must contain exactly 47 unique markets")
    known = fixture.get("known_contracts") if isinstance(fixture.get("known_contracts"), Mapping) else {}
    official = _official_event_contracts(official_rows or [], stations=set(stations))
    forced_unproven = set(fixture.get("forced_unproven") or [])
    forced_mismatch = set(fixture.get("forced_mismatch") or [])
    rows: list[dict[str, Any]] = []
    for station in stations:
        event = dict(official.get(station) or known.get(station) or {})
        event.setdefault("id", f"fixture-{station}")
        event.setdefault("slug", f"fixture-{station.lower()}")
        if station == "OPKC":
            event.update({
                "declared_station_name": "Masroor Airbase",
                "description": "Resolved using the maximum temperature at Masroor Airbase.",
                "resolutionSource": "https://www.wunderground.com/history/daily/pk/karachi/OPKC",
            })
        contract = build_event_settlement_contract(
            market_station=station,
            market_date="2026-08-22",
            event=event,
            fetched_at_utc=str(event.get("contract_fetched_at_utc") or generated_at_utc),
        )
        if station in forced_unproven:
            # These stations have an exact settlement contract, but historical
            # operational-to-finalized parity still needs separate proof.  Do
            # not mislabel that as missing settlement identity.
            contract["operational_settlement_parity_status"] = "UNPROVEN"
            contract["operational_parity_blocks_decision"] = True
        if station in forced_mismatch:
            contract["identity_status"] = "MISMATCH"
            contract["settlement_identity_ready"] = False
        rows.append(contract)
    counts = Counter(row["identity_status"] for row in rows)
    return {
        "schema_version": "settlement_source_identity_audit_v1",
        "generated_at_utc": generated_at_utc,
        "read_only": True,
        "decision_influence": False,
        "runtime_changed": False,
        "official_event_rows_used": len(official),
        "operational_parity_gates": sorted(forced_unproven),
        "summary": {"markets": len(rows), "by_status": dict(counts)},
        "rows": rows,
    }


def render(payload: Mapping[str, Any]) -> str:
    lines = [
        "# Settlement Source Identity — 47 Market Audit",
        "",
        f"- Generated: `{payload.get('generated_at_utc')}`.",
        f"- Summary: `{payload.get('summary')}`.",
        "- Local evidence-only audit; no runtime or trading authority.",
        "",
        "| Market | Status | Settlement station | Exact URL | Reasons |",
        "|---|---|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        lines.append(
            f"| `{row.get('market_station')}` | `{row.get('identity_status')}` | "
            f"`{row.get('settlement_station') or ''}` | {row.get('resolution_source_url') or '—'} | "
            f"`{','.join(row.get('identity_reasons') or [])}` |"
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fixture", type=Path, default=DEFAULT_FIXTURE)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--official-audit", type=Path, default=DEFAULT_OFFICIAL_AUDIT)
    args = parser.parse_args()
    generated = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    official_rows: list[Mapping[str, Any]] = []
    if args.official_audit.exists():
        official_payload = _read(args.official_audit)
        official_rows = [row for row in official_payload.get("rows") or [] if isinstance(row, Mapping)]
    payload = build_audit(
        _read(args.fixture),
        generated_at_utc=generated,
        official_rows=official_rows,
    )
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "latest.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (args.output_dir / "latest.md").write_text(render(payload), encoding="utf-8")
    print(json.dumps(payload["summary"], sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
