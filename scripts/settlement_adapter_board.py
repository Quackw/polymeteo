#!/usr/bin/env python3
"""Separate settlement mechanics from the weather-brain bucket judgment."""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
BRAIN_JSON = ANALYSIS_DIR / "weather_brain_decision_board.json"
SOURCE_CONFLICT_JSON = ANALYSIS_DIR / "source_conflict_resolution_board.json"
SETTLEMENT_AUDIT_JSON = ANALYSIS_DIR / "polymarket_settlement_source_audit.json"
REGISTRY_JSON = BASE_DIR / "config" / "settlement_adapter_registry.json"

OUTPUT_JSON = ANALYSIS_DIR / "settlement_adapter_board.json"
OUTPUT_MD = ANALYSIS_DIR / "settlement_adapter_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "settlement_adapter_board.csv"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path) -> Mapping[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


def rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    data = payload.get("rows")
    return [row for row in data if isinstance(row, Mapping)] if isinstance(data, list) else []


def by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or row.get("ICAO") or "").strip().upper()
        if icao:
            out[icao] = row
    return out


def settlement_row_map(payload: Mapping[str, Any]) -> dict[tuple[str, str], Mapping[str, Any]]:
    out: dict[tuple[str, str], Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        local_date = str(row.get("local_date") or "").strip()
        if icao and local_date:
            out[(icao, local_date)] = row
    return out


def registry_entry(payload: Mapping[str, Any], icao: str) -> Mapping[str, Any]:
    if not isinstance(payload.get(icao), Mapping):
        return payload.get("default") if isinstance(payload.get("default"), Mapping) else {}
    merged = dict(payload.get("default") or {})
    merged.update(payload.get(icao) or {})
    return merged


def settlement_risk(row: Mapping[str, Any] | None) -> str:
    status = str((row or {}).get("source_match_status") or "")
    if status == "match":
        return "low"
    if status in {"mismatch", "needs_manual_review", "event_missing"}:
        return "high"
    if not row:
        return "unknown"
    return "medium"


def build_payload(
    *,
    brain_json: Path = BRAIN_JSON,
    source_conflict_json: Path = SOURCE_CONFLICT_JSON,
    settlement_audit_json: Path = SETTLEMENT_AUDIT_JSON,
    registry_json: Path = REGISTRY_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    brain_rows = rows(read_json(brain_json))
    source_map = by_icao(read_json(source_conflict_json))
    settlement_map = settlement_row_map(read_json(settlement_audit_json))
    registry = read_json(registry_json)
    out_rows: list[dict[str, Any]] = []
    for brain in brain_rows:
        icao = str(brain.get("icao") or "").strip().upper()
        local_date = str(brain.get("local_date") or "")
        if not icao or not local_date:
            continue
        source = source_map.get(icao, {})
        settlement = settlement_map.get((icao, local_date), {})
        reg = registry_entry(registry, icao)
        raw_bucket = brain.get("primary_bucket")
        out_rows.append(
            {
                "icao": icao,
                "city": brain.get("city"),
                "local_date": local_date,
                "raw_weather_bucket": raw_bucket,
                "likely_settlement_bucket": raw_bucket,
                "settlement_detached": True,
                "rounding_rule": reg.get("rounding_rule"),
                "official_day_window": reg.get("official_day_window"),
                "settlement_reference_source": source.get("settlement_reference_source"),
                "settlement_station_hint": source.get("settlement_station_hint") or settlement.get("polymarket_station_hint"),
                "configured_station_hint": settlement.get("configured_station_hint"),
                "settlement_match_status": settlement.get("source_match_status"),
                "polymarket_resolution_family": settlement.get("polymarket_resolution_family"),
                "hard_override_required": settlement.get("hard_override_required"),
                "settlement_risk": settlement_risk(settlement),
                "settlement_explanation": (
                    f"weather bucket stays separate; settlement uses "
                    f"{settlement.get('polymarket_resolution_family') or source.get('settlement_reference_source') or 'unknown'} "
                    f"with rounding {reg.get('rounding_rule') or 'default'}"
                ),
            }
        )
    out_rows.sort(key=lambda row: (str(row.get("settlement_risk")), str(row.get("icao"))))
    by_risk = Counter(str(row.get("settlement_risk") or "") for row in out_rows)
    by_status = Counter(str(row.get("settlement_match_status") or "missing") for row in out_rows)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "settlement_adapter_board",
        "read_only": True,
        "summary": {
            "rows": len(out_rows),
            "by_settlement_risk": dict(by_risk),
            "by_settlement_match_status": dict(by_status),
            "high_risk_icaos": [row.get("icao") for row in out_rows if row.get("settlement_risk") == "high"],
        },
        "rows": out_rows,
        "source_paths": {
            "brain_json": str(brain_json),
            "source_conflict_json": str(source_conflict_json),
            "settlement_audit_json": str(settlement_audit_json),
            "registry_json": str(registry_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Settlement Adapter Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- Settlement risk: `{summary.get('by_settlement_risk')}`",
        f"- Match status: `{summary.get('by_settlement_match_status')}`",
        "",
        "| ICAO | Raw weather | Likely settlement | Risk | Family | Station | Match |",
        "|---:|---:|---:|---|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        if isinstance(row, Mapping):
            lines.append(
                "| `{icao}` | {raw_bucket} | {settlement_bucket} | {risk} | {family} | {station} | {status} |".format(
                    icao=row.get("icao"),
                    raw_bucket=row.get("raw_weather_bucket"),
                    settlement_bucket=row.get("likely_settlement_bucket"),
                    risk=row.get("settlement_risk"),
                    family=row.get("polymarket_resolution_family"),
                    station=row.get("settlement_station_hint"),
                    status=row.get("settlement_match_status"),
                )
            )
    return "\n".join(lines) + "\n"


def write_csv(payload: Mapping[str, Any], path: Path) -> None:
    fields = [
        "icao",
        "city",
        "local_date",
        "raw_weather_bucket",
        "likely_settlement_bucket",
        "settlement_detached",
        "rounding_rule",
        "official_day_window",
        "settlement_reference_source",
        "settlement_station_hint",
        "configured_station_hint",
        "settlement_match_status",
        "polymarket_resolution_family",
        "hard_override_required",
        "settlement_risk",
        "settlement_explanation",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                writer.writerow({field: row.get(field) for field in fields})


def run_settlement_adapter_board() -> dict[str, Any]:
    payload = build_payload()
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(payload, OUTPUT_CSV)
    return payload


def main() -> int:
    payload = run_settlement_adapter_board()
    print(json.dumps(payload.get("summary", {}), ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
