#!/usr/bin/env python3
"""Registry of weather and market data sources by role and current health.

Read-only. This report explains which source is trusted for which job:
current observed fact, settlement/history, forecast/model context, and
Polymarket market data. It is intentionally descriptive and never changes
live flags or sends orders.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
SOURCE_JSON = ANALYSIS_DIR / "source_response_integrity_audit.json"
SOURCE_BACKFILL_JSON = ANALYSIS_DIR / "source_passport_backfill.json"
HUB_JSON = ANALYSIS_DIR / "polymarket_connection_hub.json"
OUTPUT_JSON = ANALYSIS_DIR / "source_registry_status.json"
OUTPUT_MD = ANALYSIS_DIR / "source_registry_status.md"
OUTPUT_CSV = ANALYSIS_DIR / "source_registry_status.csv"


REGISTRY = [
    {
        "source": "metar_noaa_spine",
        "family": "observed_weather",
        "role": "primary_current_fact",
        "trust_tier": "primary",
        "usage": "live/shadow/paper",
        "description": "Observed airport temperature spine; NOAA/AviationWeather/METAR pipeline is the current-fact authority.",
    },
    {
        "source": "aviationweather_standby",
        "family": "observed_weather",
        "role": "primary_standby",
        "trust_tier": "primary_standby",
        "usage": "live/shadow/paper",
        "description": "Standby official aviation feed behind the METAR spine.",
    },
    {
        "source": "weather_underground_wu",
        "family": "history_settlement",
        "role": "history_closeout_support",
        "trust_tier": "support",
        "usage": "history/closeout/support",
        "description": "Useful for settlement/history confirmation and WU-referenced market checks, not the only live fact source.",
    },
    {
        "source": "pws_nearby_support",
        "family": "observed_weather",
        "role": "nearby_support",
        "trust_tier": "support",
        "usage": "support/advisory",
        "description": "Nearby personal/weather stations; helpful as support but weak when sparse or stale.",
    },
    {
        "source": "taf_forecast_context",
        "family": "forecast_context",
        "role": "aviation_forecast_context",
        "trust_tier": "advisory",
        "usage": "advisory/blocker_when_conflicting",
        "description": "Aviation forecast context; not final temperature truth, but conflicts can lower source trust.",
    },
    {
        "source": "forecast_model_stack",
        "family": "model_forecast",
        "role": "thermal_core_forecast",
        "trust_tier": "model",
        "usage": "forecast/thermal-core",
        "description": "Meteoblue/Open-Meteo/model inputs for warming, peak timing, and thermal-core context.",
    },
    {
        "source": "source_consensus_grade",
        "family": "quality_control",
        "role": "trust_router",
        "trust_tier": "control",
        "usage": "live/shadow/paper gate",
        "description": "Internal source grade and conflict flags that decide whether source quality is clean, advisory, or blocked.",
    },
    {
        "source": "polymarket_topology",
        "family": "market",
        "role": "market_structure",
        "trust_tier": "market_required",
        "usage": "paper/live gate",
        "description": "Event/child market/token topology; required before quotes or orders can be trusted.",
    },
    {
        "source": "polymarket_clob_quotes",
        "family": "market",
        "role": "price_truth",
        "trust_tier": "market_required",
        "usage": "paper/live gate",
        "description": "CLOB side quotes from the connection hub; price gate must use fresh side quotes.",
    },
    {
        "source": "runtime_state_cache",
        "family": "runtime",
        "role": "freshness_contract",
        "trust_tier": "control",
        "usage": "cycle health",
        "description": "Runtime/cache freshness; tells us whether the current cycle is fresh or fallback/stale.",
    },
]


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default
    return payload if isinstance(payload, type(default)) else default


def rows(payload: Any) -> list[Mapping[str, Any]]:
    if isinstance(payload, Mapping) and isinstance(payload.get("rows"), list):
        return [row for row in payload["rows"] if isinstance(row, Mapping)]
    return []


def summary(payload: Any) -> Mapping[str, Any]:
    if isinstance(payload, Mapping) and isinstance(payload.get("summary"), Mapping):
        return payload["summary"]
    return {}


def health(payload: Any) -> Mapping[str, Any]:
    if isinstance(payload, Mapping) and isinstance(payload.get("health"), Mapping):
        return payload["health"]
    return {}


def split_flags(value: Any) -> set[str]:
    return {item for item in str(value or "").split("|") if item}


def safe_float(value: Any) -> float | None:
    if value in (None, "", "n/a"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def first_present(*values: Any) -> Any:
    for value in values:
        if value is not None:
            return value
    return None


def merge_source_backfill(
    source_rows: Sequence[Mapping[str, Any]],
    backfill_rows: Sequence[Mapping[str, Any]],
) -> list[Dict[str, Any]]:
    merged: dict[str, Dict[str, Any]] = {}
    for row in source_rows:
        icao = str(row.get("icao") or "").upper().strip()
        if icao:
            merged[icao] = dict(row)
    for row in backfill_rows:
        icao = str(row.get("icao") or "").upper().strip()
        if not icao:
            continue
        target = merged.setdefault(icao, {"icao": icao})
        for key in (
            "city",
            "source_grade",
            "fastest_obs_source",
            "primary_fact_source",
            "settlement_source_family",
            "settlement_station",
            "source_policy",
            "hub_quote_rows",
            "hub_accepting_rows",
        ):
            current = target.get(key)
            if current in (None, "", "unknown", "UNKNOWN", [], {}):
                target[key] = row.get(key)
        if str(target.get("status") or "").lower() in {"", "critical", "unknown"} and row.get("source_status"):
            target["status"] = row.get("source_status")
        if str(target.get("issues") or "").strip() in {"", "missing_city_qc_cycle|missing_obs_age", "missing_city_qc_cycle"}:
            target["issues"] = ""
        target["source_passport_backfill_status"] = row.get("source_status")
        target["source_passport_backfill_grade"] = row.get("source_grade")
    return list(merged.values())


def status_from_counts(*, blockers: int = 0, warnings: int = 0, active: bool = True) -> str:
    if not active:
        return "missing"
    if blockers:
        return "blocked"
    if warnings:
        return "advisory"
    return "ok"


def cities_with_flag(source_rows: Sequence[Mapping[str, Any]], flag: str) -> list[str]:
    return sorted(
        str(row.get("icao") or "").upper()
        for row in source_rows
        if str(row.get("icao") or "").strip() and flag in split_flags(row.get("source_flags"))
    )


def cities_with_issue(source_rows: Sequence[Mapping[str, Any]], issue: str) -> list[str]:
    return sorted(
        str(row.get("icao") or "").upper()
        for row in source_rows
        if str(row.get("icao") or "").strip() and issue in split_flags(row.get("issues"))
    )


def build_registry_row(
    item: Mapping[str, Any],
    *,
    source_rows: Sequence[Mapping[str, Any]],
    source_summary: Mapping[str, Any],
    hub_summary: Mapping[str, Any],
    hub_health: Mapping[str, Any],
) -> Dict[str, Any]:
    source = str(item["source"])
    city_count = len({str(row.get("icao") or "").upper() for row in source_rows if str(row.get("icao") or "").strip()})
    fastest_counts = Counter(str(row.get("fastest_obs_source") or "unknown") for row in source_rows)
    source_grade_counts = Counter(str(row.get("source_grade") or "unknown") for row in source_rows)
    issues_counter = Counter()
    for row in source_rows:
        issues_counter.update(split_flags(row.get("issues")))

    active_cities: list[str] = []
    weak_cities: list[str] = []
    blockers: list[str] = []
    warning_parts: list[str] = []
    coverage_count = city_count
    freshness = ""
    observed_status = "ok"

    if source == "metar_noaa_spine":
        active_cities = sorted(str(row.get("icao") or "").upper() for row in source_rows if str(row.get("fastest_obs_source") or "") == "metar")
        stale = [
            str(row.get("icao") or "").upper()
            for row in source_rows
            if (safe_float(row.get("fastest_obs_age_min")) is None or (safe_float(row.get("fastest_obs_age_min")) or 999) > 25)
        ]
        weak_cities = sorted(city for city in stale if city)
        coverage_count = len(active_cities)
        observed_status = status_from_counts(warnings=len(weak_cities), active=bool(source_rows))
        freshness = "fastest_obs_age_min<=25 required for live confidence"
        if weak_cities:
            warning_parts.append(f"stale_or_unknown_obs={len(weak_cities)}")
    elif source == "aviationweather_standby":
        active_cities = sorted(str(row.get("icao") or "").upper() for row in source_rows if str(row.get("fastest_obs_source") or "") == "metar")
        coverage_count = len(active_cities)
        observed_status = "ok" if active_cities else "missing"
        freshness = "standby behind METAR spine"
    elif source == "weather_underground_wu":
        active_cities = sorted(
            str(row.get("icao") or "").upper()
            for row in source_rows
            if safe_float(row.get("wu_age_min")) is not None
        )
        weak_cities = sorted(
            str(row.get("icao") or "").upper()
            for row in source_rows
            if safe_float(row.get("wu_age_min")) is None or (safe_float(row.get("wu_age_min")) or 999) > 45
        )
        coverage_count = len(active_cities)
        observed_status = status_from_counts(warnings=len(weak_cities), active=bool(source_rows))
        freshness = "wu_age_min visible; used mainly for history/closeout/support"
        if weak_cities:
            warning_parts.append(f"wu_sparse_or_stale={len(weak_cities)}")
    elif source == "pws_nearby_support":
        weak_cities = cities_with_flag(source_rows, "nearby_all_stale") + cities_with_flag(source_rows, "consensus_sparse_support")
        weak_cities = sorted(dict.fromkeys(weak_cities))
        coverage_count = max(0, city_count - len(weak_cities))
        observed_status = status_from_counts(warnings=len(weak_cities), active=bool(source_rows))
        freshness = "support only; sparse/stale PWS should not block clean METAR facts alone"
        if weak_cities:
            warning_parts.append(f"sparse_or_stale_support={len(weak_cities)}")
    elif source == "taf_forecast_context":
        weak_cities = sorted(dict.fromkeys(cities_with_flag(source_rows, "taf_missing") + cities_with_flag(source_rows, "taf_conflict")))
        coverage_count = max(0, city_count - len(weak_cities))
        observed_status = status_from_counts(warnings=len(weak_cities), active=bool(source_rows))
        freshness = "forecast context; conflicts are advisory unless paired with hard source pressure"
        if weak_cities:
            warning_parts.append(f"taf_missing_or_conflict={len(weak_cities)}")
    elif source == "forecast_model_stack":
        weak_cities = cities_with_flag(source_rows, "nowcast_conflict") + cities_with_flag(source_rows, "forecast_above_daymax_after_peak")
        weak_cities = sorted(dict.fromkeys(weak_cities))
        coverage_count = city_count
        observed_status = status_from_counts(warnings=len(weak_cities), active=bool(source_rows))
        freshness = "model side is advisory; thermal-core uses it with observed fact gates"
        if weak_cities:
            warning_parts.append(f"model_fact_tension={len(weak_cities)}")
    elif source == "source_consensus_grade":
        weak_cities = sorted(str(row.get("icao") or "").upper() for row in source_rows if str(row.get("source_grade") or "").upper() not in {"A", "B"})
        hard = cities_with_issue(source_rows, "source_conflict")
        coverage_count = city_count
        observed_status = status_from_counts(blockers=len(hard), warnings=max(0, len(weak_cities) - len(hard)), active=bool(source_rows))
        freshness = f"source grades {dict(source_grade_counts)}"
        if weak_cities:
            warning_parts.append(f"grade_below_B={len(weak_cities)}")
        if hard:
            blockers.append(f"source_conflict={','.join(hard[:8])}")
    elif source == "polymarket_topology":
        open_markets = int(first_present(hub_summary.get("open_child_markets"), hub_health.get("open_child_markets"), 0))
        tokenized = int(first_present(hub_summary.get("tokenized_child_markets"), hub_health.get("tokenized_child_markets"), 0))
        quote_cities = int(first_present(hub_summary.get("quote_city_count"), hub_health.get("quote_city_count"), 0))
        coverage_count = quote_cities
        observed_status = status_from_counts(blockers=0 if open_markets and tokenized else 1, active=True)
        freshness = f"open_child_markets={open_markets}; tokenized_child_markets={tokenized}"
        if quote_cities < city_count:
            warning_parts.append(f"quote_city_count={quote_cities}/{city_count}")
    elif source == "polymarket_clob_quotes":
        quote_rows = int(first_present(hub_summary.get("quote_rows"), hub_health.get("quote_rows"), 0))
        quote_cities = int(first_present(hub_summary.get("quote_city_count"), hub_health.get("quote_city_count"), 0))
        issues = first_present(hub_summary.get("issues"), hub_health.get("issues"), [])
        coverage_count = quote_cities
        observed_status = status_from_counts(blockers=0 if quote_rows else 1, warnings=len(issues) if isinstance(issues, list) else 0, active=True)
        freshness = f"quote_rows={quote_rows}; quote_city_count={quote_cities}"
        if issues:
            warning_parts.append(f"hub_issues={issues}")
    elif source == "runtime_state_cache":
        runtime_status = str(source_summary.get("runtime_cycle_status") or "")
        runtime_age = safe_float(source_summary.get("runtime_age_min"))
        coverage_count = city_count
        stale = runtime_age is None or runtime_age > 20 or runtime_status not in {"success", "running"}
        observed_status = status_from_counts(warnings=1 if stale else 0, active=bool(runtime_status))
        freshness = f"runtime_cycle_status={runtime_status}; runtime_age_min={runtime_age}"
        if stale:
            warning_parts.append("runtime_stale_or_not_running")

    if not active_cities and source in {"pws_nearby_support", "taf_forecast_context", "forecast_model_stack", "source_consensus_grade", "polymarket_topology", "polymarket_clob_quotes", "runtime_state_cache"}:
        active_cities = sorted(str(row.get("icao") or "").upper() for row in source_rows if str(row.get("icao") or "").strip())

    weak_cities = sorted(dict.fromkeys(city for city in weak_cities if city))
    weak_sample = ",".join(weak_cities[:10])
    blocker_text = "; ".join(blockers)
    warnings_text = "; ".join(warning_parts)
    next_action = "keep as-is"
    if observed_status == "blocked":
        next_action = "repair before live/manual review depends on this source"
    elif observed_status == "advisory":
        next_action = "keep visible in city rating; repair if it blocks upgrade candidates"
    if source in {"weather_underground_wu", "pws_nearby_support", "taf_forecast_context"} and observed_status == "advisory":
        next_action = "do not treat as sole live truth; use as support and source-grade pressure"

    return {
        "source": source,
        "family": item.get("family"),
        "role": item.get("role"),
        "trust_tier": item.get("trust_tier"),
        "usage": item.get("usage"),
        "status": observed_status,
        "coverage_cities": coverage_count,
        "total_cities": city_count,
        "fastest_obs_counts": dict(fastest_counts),
        "source_grade_counts": dict(source_grade_counts),
        "weak_city_count": len(weak_cities),
        "weak_city_sample": weak_sample,
        "blockers": blocker_text,
        "warnings": warnings_text,
        "freshness": freshness,
        "description": item.get("description"),
        "next_action": next_action,
    }


def build_payload(
    *,
    source_json: Path = SOURCE_JSON,
    source_backfill_json: Path = SOURCE_BACKFILL_JSON,
    hub_json: Path = HUB_JSON,
    generated_at_utc: Optional[str] = None,
) -> Dict[str, Any]:
    source_payload = read_json(source_json, {})
    source_backfill_payload = read_json(source_backfill_json, {})
    hub_payload = read_json(hub_json, {})
    source_rows = merge_source_backfill(rows(source_payload), rows(source_backfill_payload))
    source_summary = summary(source_payload)
    hub_summary = summary(hub_payload)
    hub_health = health(hub_payload)

    output_rows = [
        build_registry_row(
            item,
            source_rows=source_rows,
            source_summary=source_summary,
            hub_summary=hub_summary,
            hub_health=hub_health,
        )
        for item in REGISTRY
    ]
    status_counts = Counter(str(row["status"]) for row in output_rows)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "source_registry_status",
        "read_only": True,
        "real_polymarket_order_sent": False,
        "live_flags_changed": False,
        "source_paths": {
            "source_response_integrity_audit": str(source_json),
            "source_passport_backfill": str(source_backfill_json),
            "polymarket_connection_hub": str(hub_json),
        },
        "context": {
            "source_summary": source_summary,
            "hub_summary": hub_summary,
            "hub_health": hub_health,
        },
        "summary": {
            "sources": len(output_rows),
            "cities": len({str(row.get("icao") or "").upper() for row in source_rows if str(row.get("icao") or "").strip()}),
            "by_status": dict(status_counts),
            "primary_fact_fastest_obs_counts": dict(Counter(str(row.get("fastest_obs_source") or "unknown") for row in source_rows)),
            "source_grade_counts": dict(Counter(str(row.get("source_grade") or "unknown") for row in source_rows)),
            "market_quote_rows": first_present(hub_summary.get("quote_rows"), hub_health.get("quote_rows")),
            "market_quote_city_count": first_present(hub_summary.get("quote_city_count"), hub_health.get("quote_city_count")),
        },
        "rows": output_rows,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary_value = summary(payload)
    lines = [
        "# Source Registry Status",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only source registry. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Sources: **{summary_value.get('sources')}**",
        f"- Cities: **{summary_value.get('cities')}**",
        f"- By status: `{summary_value.get('by_status')}`",
        f"- Primary fact fastest obs: `{summary_value.get('primary_fact_fastest_obs_counts')}`",
        f"- Source grades: `{summary_value.get('source_grade_counts')}`",
        f"- Market quotes: **{summary_value.get('market_quote_rows')}** rows across **{summary_value.get('market_quote_city_count')}** cities",
        "",
        "| Status | Source | Role | Trust | Usage | Coverage | Weak | Warnings / Blockers | Next Action |",
        "| --- | --- | --- | --- | --- | ---: | ---: | --- | --- |",
    ]
    for row in payload.get("rows") or []:
        issue_text = "; ".join(part for part in [row.get("warnings"), row.get("blockers")] if part)
        lines.append(
            f"| {row.get('status')} | `{row.get('source')}` | {row.get('role')} | {row.get('trust_tier')} | "
            f"{row.get('usage')} | {row.get('coverage_cities')}/{row.get('total_cities')} | "
            f"{row.get('weak_city_count')} | {issue_text} | {row.get('next_action')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


FIELDNAMES = [
    "source",
    "family",
    "role",
    "trust_tier",
    "usage",
    "status",
    "coverage_cities",
    "total_cities",
    "weak_city_count",
    "weak_city_sample",
    "blockers",
    "warnings",
    "freshness",
    "description",
    "next_action",
]


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, output_rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDNAMES, extrasaction="ignore")
        writer.writeheader()
        for row in output_rows:
            writer.writerow(dict(row))


def run_source_registry_status(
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
    payload = run_source_registry_status()
    summary_value = payload.get("summary") or {}
    print(
        "source_registry_status "
        f"sources={summary_value.get('sources')} "
        f"statuses={summary_value.get('by_status')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
