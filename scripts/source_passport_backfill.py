#!/usr/bin/env python3
from __future__ import annotations

"""Backfill source passports for active Polymarket dispatcher cities.

Read-only. This script does not fetch weather, place orders, or change live
flags. It converts the settlement-source audit plus static station passports
into one per-city source contract so newly discovered markets do not sit as
`unknown` until runtime weather state has warmed up.
"""

import csv
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from forecast.source_passports import source_passport_for_station  # noqa: E402
from project_paths import BASE_DIR  # noqa: E402
from scripts.polymarket_settlement_source_audit import OUTPUT_JSON as SETTLEMENT_JSON  # noqa: E402
from scripts.polymarket_weather_topology_watchdog import read_station_assignments  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
HUB_JSON = ANALYSIS_DIR / "polymarket_connection_hub.json"
OUTPUT_JSON = ANALYSIS_DIR / "source_passport_backfill.json"
OUTPUT_MD = ANALYSIS_DIR / "source_passport_backfill.md"
OUTPUT_CSV = ANALYSIS_DIR / "source_passport_backfill.csv"

SOURCE_RANK = {"A": 0, "B": 1, "C": 2, "D": 3, "U": 9}


FIELDNAMES = [
    "icao",
    "city",
    "city_slug",
    "region",
    "source_status",
    "source_grade",
    "primary_fact_source",
    "settlement_source_family",
    "settlement_station",
    "configured_station",
    "settlement_match_status",
    "settlement_rows",
    "event_missing_count",
    "mismatch_count",
    "needs_review_count",
    "hub_quote_rows",
    "hub_accepting_rows",
    "actual_sources",
    "source_policy",
    "operational_ready",
    "settlement_identity_ready",
    "settlement_finalization_ready",
    "decision_ready",
    "source_readiness",
    "settlement_status",
    "identity_migration_status",
    "notes",
    "next_action",
]


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path, default: Any) -> Any:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default
    return payload if isinstance(payload, type(default)) else default


def rows(payload: Any) -> list[Mapping[str, Any]]:
    if isinstance(payload, Mapping) and isinstance(payload.get("rows"), list):
        return [row for row in payload["rows"] if isinstance(row, Mapping)]
    return []


def station_name(cfg: Mapping[str, Any], icao: str) -> str:
    raw = str(cfg.get("name") or icao).replace("🇺🇸", "").replace("🇨🇳", "").strip()
    return raw or icao


def primary_fact_source(family: str, station: str) -> str:
    family = str(family or "").upper()
    if family == "NOAA_WRH":
        return "noaa_wrh_timeseries"
    if family == "WU":
        return "weather_underground_settlement"
    if family == "HKO":
        return "hko_official"
    if family == "METAR":
        return "metar_official"
    return f"{station.lower()}_official_actual" if station else "official_actual"


def grade_for(statuses: Sequence[str], families: Sequence[str]) -> str:
    status_set = {str(item or "") for item in statuses}
    family_set = {str(item or "").upper() for item in families if item}
    if "mismatch" in status_set:
        return "D"
    if "event_missing" in status_set:
        return "U"
    if "needs_manual_review" in status_set:
        return "C"
    if not family_set or family_set == {"UNKNOWN"}:
        return "C"
    if family_set & {"WU", "HKO"}:
        return "B"
    return "B"


def status_for(grade: str) -> str:
    if grade in {"A", "B"}:
        return "contract_ok"
    if grade == "C":
        return "contract_advisory"
    if grade == "D":
        return "contract_blocked"
    return "contract_missing"


def build_hub_counts(hub_payload: Mapping[str, Any]) -> tuple[Counter[str], Counter[str]]:
    quote_counts: Counter[str] = Counter()
    accepting_counts: Counter[str] = Counter()
    for row in rows(hub_payload):
        icao = str(row.get("icao") or "").upper().strip()
        if not icao:
            continue
        quote_counts[icao] += 1
        if row.get("accepting_orders"):
            accepting_counts[icao] += 1
    return quote_counts, accepting_counts


def build_payload(
    *,
    settlement_json: Path = SETTLEMENT_JSON,
    hub_json: Path = HUB_JSON,
    generated_at_utc: str | None = None,
) -> Dict[str, Any]:
    stations = read_station_assignments().get("STATIONS")
    if not isinstance(stations, Mapping):
        stations = {}
    settlement_payload = read_json(settlement_json, {})
    settlement_by_icao: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows(settlement_payload):
        icao = str(row.get("icao") or "").upper().strip()
        if icao:
            settlement_by_icao[icao].append(row)
    quote_counts, accepting_counts = build_hub_counts(read_json(hub_json, {}))

    output_rows: list[dict[str, Any]] = []
    for icao, cfg in sorted(stations.items()):
        if not isinstance(cfg, Mapping) or not cfg.get("polymarket_city"):
            continue
        code = str(icao or "").upper().strip()
        passport = source_passport_for_station(code)
        settlement_rows = settlement_by_icao.get(code, [])
        statuses = [str(row.get("source_match_status") or "") for row in settlement_rows]
        families = [str(row.get("polymarket_resolution_family") or "") for row in settlement_rows]
        station_hints = [str(row.get("polymarket_station_hint") or "") for row in settlement_rows if row.get("polymarket_station_hint")]
        configured_hints = [str(row.get("configured_station_hint") or "") for row in settlement_rows if row.get("configured_station_hint")]
        grade = grade_for(statuses, families)
        status = status_for(grade)
        family = next((item for item in families if item and item != "UNKNOWN"), families[0] if families else "")
        station_hint = station_hints[0] if station_hints else code
        issues: list[str] = []
        identity_migration_status = "CURRENT_IDENTITY"
        if station_hint.upper() == "HONG":
            # HONG was produced by the old generic four-letter word parser
            # reading "HONG KONG".  Keep the old value visible and reject it;
            # never turn it into HKO through a silent alias.
            issues.append("legacy_hong_word_token_rejected")
            identity_migration_status = "LEGACY_HONG_REQUIRES_EVENT_CONTRACT_MIGRATION"
        if not settlement_rows:
            issues.append("missing_settlement_audit_row")
        if statuses.count("event_missing"):
            issues.append("event_missing")
        if statuses.count("mismatch"):
            issues.append("settlement_source_mismatch")
        if statuses.count("needs_manual_review"):
            issues.append("needs_manual_review")
        exact_identity_rows = [
            row for row in settlement_rows
            if row.get("settlement_identity_ready") is True
            and row.get("resolution_source_url")
            and row.get("contract_hash")
        ]
        settlement_identity_ready = bool(exact_identity_rows and station_hint.upper() != "HONG")
        settlement_finalization_ready = bool(
            settlement_identity_ready
            and any(row.get("final_settlement_value") is not None for row in exact_identity_rows)
        )
        operational_ready = bool(quote_counts.get(code, 0))
        decision_ready = settlement_identity_ready
        if not settlement_identity_ready:
            issues.append("SETTLEMENT_IDENTITY_MISSING")
        next_action = "eligible for dispatcher source contract; runtime freshness still required"
        if grade == "C":
            next_action = "keep watch/shadow until manual source review"
        elif grade == "D":
            next_action = "block live until settlement source mismatch is repaired"
        elif grade == "U":
            next_action = "do not include in active dispatcher until market/source appears"
        output_rows.append(
            {
                "icao": code,
                "city": station_name(cfg, code),
                "city_slug": str(cfg.get("polymarket_city") or ""),
                "region": passport.region,
                "source_status": status,
                "source_grade": grade,
                "primary_fact_source": primary_fact_source(family, station_hint),
                "fastest_obs_source": primary_fact_source(family, station_hint),
                "settlement_source_family": family,
                "settlement_station": station_hint,
                "configured_station": configured_hints[0] if configured_hints else code,
                "settlement_match_status": "mixed" if len(set(statuses)) > 1 else (statuses[0] if statuses else "missing"),
                "settlement_rows": len(settlement_rows),
                "event_missing_count": statuses.count("event_missing"),
                "mismatch_count": statuses.count("mismatch"),
                "needs_review_count": statuses.count("needs_manual_review"),
                "hub_quote_rows": quote_counts.get(code, 0),
                "hub_accepting_rows": accepting_counts.get(code, 0),
                "actual_sources": passport.actual_sources,
                "source_policy": passport.source_policy,
                "operational_ready": operational_ready,
                "settlement_identity_ready": settlement_identity_ready,
                "settlement_finalization_ready": settlement_finalization_ready,
                "decision_ready": decision_ready,
                "source_readiness": "ready" if decision_ready else "not_ready",
                "settlement_status": "READY" if settlement_identity_ready else "SETTLEMENT_IDENTITY_MISSING",
                "identity_migration_status": identity_migration_status,
                "notes": [*passport.notes, *issues],
                "next_action": next_action,
            }
        )

    grade_counts = Counter(row["source_grade"] for row in output_rows)
    status_counts = Counter(row["source_status"] for row in output_rows)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "source_passport_backfill",
        "read_only": True,
        "real_polymarket_order_sent": False,
        "live_flags_changed": False,
        "source_paths": {
            "polymarket_settlement_source_audit": str(settlement_json),
            "polymarket_connection_hub": str(hub_json),
        },
        "summary": {
            "cities": len(output_rows),
            "by_source_grade": dict(grade_counts),
            "by_source_status": dict(status_counts),
            "unknown_source_grade": grade_counts.get("U", 0),
            "mismatches": sum(int(row["mismatch_count"]) for row in output_rows),
            "event_missing": sum(int(row["event_missing_count"]) for row in output_rows),
            "with_quotes": sum(1 for row in output_rows if int(row.get("hub_quote_rows") or 0) > 0),
        },
        "rows": output_rows,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Source Passport Backfill",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only source contract backfill. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Cities: **{summary.get('cities')}**",
        f"- Source grades: `{summary.get('by_source_grade')}`",
        f"- Source statuses: `{summary.get('by_source_status')}`",
        f"- Unknown source grade: **{summary.get('unknown_source_grade')}**",
        f"- Settlement mismatches: **{summary.get('mismatches')}**",
        f"- Event missing: **{summary.get('event_missing')}**",
        f"- With quote rows: **{summary.get('with_quotes')}**",
        "",
        "| Grade | ICAO | City | Source | Settlement | Quotes | Action |",
        "| --- | --- | --- | --- | --- | ---: | --- |",
    ]
    for row in payload.get("rows") or []:
        lines.append(
            f"| {row.get('source_grade')} | `{row.get('icao')}` | {row.get('city')} | "
            f"{row.get('primary_fact_source')} | {row.get('settlement_match_status')} "
            f"`{row.get('settlement_station')}` | {row.get('hub_quote_rows')} | {row.get('next_action')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, output_rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDNAMES, extrasaction="ignore")
        writer.writeheader()
        for row in output_rows:
            flat = dict(row)
            for key in ("actual_sources", "notes"):
                if isinstance(flat.get(key), list):
                    flat[key] = "|".join(str(item) for item in flat[key])
            writer.writerow(flat)


def run_source_passport_backfill(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> Dict[str, Any]:
    payload = build_payload()
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, payload.get("rows") if isinstance(payload.get("rows"), list) else [])
    return payload


def main() -> int:
    payload = run_source_passport_backfill()
    summary = payload.get("summary") or {}
    print(
        "source_passport_backfill "
        f"cities={summary.get('cities')} "
        f"grades={summary.get('by_source_grade')} "
        f"unknown={summary.get('unknown_source_grade')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
