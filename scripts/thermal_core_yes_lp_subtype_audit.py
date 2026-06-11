#!/usr/bin/env python3
"""Audit YES-LP subtypes so weak branches stay shadow-only.

Read-only.  This report slices the paper-only YES-LP exit monitor by strategy,
entry band, and duplicate health.  It is an operator diagnostic, not a live
promotion switch.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional, Sequence

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from project_paths import BASE_DIR, data_file  # noqa: E402
from scripts.thermal_core_yes_lp_subtype_policy import (  # noqa: E402
    ENTRY_BAND_SIZE,
    MAX_DEAD_WIN_RATE,
    MAX_MISSING_QUOTE_RATIO,
    MIN_CANDIDATE_MEDIAN_RETURN_PCT,
    MIN_CANDIDATE_WIN_RATE,
    MIN_CITIES_FOR_SUBTYPE_DECISION,
    MIN_CLOSED_FOR_SUBTYPE_DECISION,
    band_rows,
    confirmed_lag_city_tiers,
    confirmed_lag_validation_lanes,
    safe_float,
    safe_int,
    summarize_group,
    v2_filter_rows,
)


REPORT_DIR = BASE_DIR / "reports" / "analysis"
EXIT_JSON = REPORT_DIR / "thermal_core_yes_lp_exit_monitor.json"
SIMULATOR_JSON = REPORT_DIR / "thermal_core_yes_lp_repricing_simulator.json"
PLANS_JSONL = data_file("thermal_core_yes_lp_repricing_plans.jsonl")
OUTPUT_JSON = REPORT_DIR / "thermal_core_yes_lp_subtype_audit.json"
OUTPUT_MD = REPORT_DIR / "thermal_core_yes_lp_subtype_audit.md"
OUTPUT_CSV = REPORT_DIR / "thermal_core_yes_lp_subtype_audit.csv"
BAND_CSV = REPORT_DIR / "thermal_core_yes_lp_subtype_bands.csv"
CITY_TIER_CSV = REPORT_DIR / "thermal_core_yes_lp_confirmed_lag_city_tiers.csv"
LANE_CSV = REPORT_DIR / "thermal_core_yes_lp_confirmed_lag_validation_lanes.csv"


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


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return rows
    for line in lines:
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(item, dict):
            rows.append(item)
    return rows


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]], fieldnames: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(row))


def report_rows(payload: Any) -> list[Mapping[str, Any]]:
    if isinstance(payload, Mapping) and isinstance(payload.get("rows"), list):
        return [row for row in payload["rows"] if isinstance(row, Mapping)]
    return []


def duplicate_excess(values: Iterable[str]) -> tuple[int, int]:
    counts = Counter(value for value in values if value)
    duplicate_rows = sum(count - 1 for count in counts.values() if count > 1)
    max_group = max(counts.values(), default=0)
    return duplicate_rows, max_group


def build_payload(
    *,
    exit_json: Path = EXIT_JSON,
    simulator_json: Path = SIMULATOR_JSON,
    plans_jsonl: Path = PLANS_JSONL,
    generated_at_utc: Optional[str] = None,
) -> dict[str, Any]:
    exit_payload = read_json(exit_json, {})
    simulator_payload = read_json(simulator_json, {})
    rows = report_rows(exit_payload)
    plans = read_jsonl(plans_jsonl)
    duplicate_plan_keys, max_plan_key_group = duplicate_excess(str(row.get("plan_key") or "") for row in plans)
    duplicate_base_keys, max_base_key_group = duplicate_excess(str(row.get("base_plan_key") or "") for row in plans)

    duplicate_by_strategy: Counter[str] = Counter()
    plan_key_counts = Counter(str(row.get("plan_key") or "") for row in plans if row.get("plan_key"))
    for row in plans:
        if plan_key_counts.get(str(row.get("plan_key") or ""), 0) > 1:
            duplicate_by_strategy[str(row.get("strategy") or "unknown")] += 1

    by_strategy: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        by_strategy[str(row.get("strategy") or "unknown")].append(row)
    subtype_rows = [
        summarize_group(selected, strategy=strategy, duplicate_plan_keys=int(duplicate_by_strategy.get(strategy, 0)))
        for strategy, selected in sorted(by_strategy.items())
    ]
    bands = band_rows(rows)
    v2_filters = v2_filter_rows(rows)
    city_tiers = confirmed_lag_city_tiers(rows)
    validation_lanes = confirmed_lag_validation_lanes(rows)
    research_candidate_bands = [
        row
        for row in bands
        if row.get("band_verdict") in {"research_candidate_band", "tiny_sample_watch"}
    ]
    kill_bands = [row for row in bands if row.get("band_verdict") == "kill_band"]
    verdict_counts = Counter(str(row.get("subtype_verdict") or "unknown") for row in subtype_rows)
    band_verdict_counts = Counter(str(row.get("band_verdict") or "unknown") for row in bands)
    dead = [row for row in subtype_rows if row.get("subtype_verdict") == "dead_keep_shadow"]
    candidates = [row for row in subtype_rows if row.get("subtype_verdict") == "candidate_shadow_review"]
    settlement_status_counts = Counter(
        str(row.get("station_settlement_status") or "unknown") for row in city_tiers
    )
    core_lane = next((row for row in validation_lanes if row.get("lane") == "v2_forward_paper"), {})
    source_repair_lane = next((row for row in validation_lanes if row.get("lane") == "source_repair_watch"), {})
    simulator_summary = simulator_payload.get("summary") if isinstance(simulator_payload.get("summary"), Mapping) else {}
    duplicate_summary = {
        "plan_key_duplicate_rows": duplicate_plan_keys,
        "plan_key_max_group": max_plan_key_group,
        "base_plan_key_duplicate_rows": duplicate_base_keys,
        "base_plan_key_max_group": max_base_key_group,
        "current_cross_lane_duplicates": safe_int(simulator_summary.get("cross_lane_duplicates")),
    }
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "thermal_core_yes_lp_subtype_audit_read_only",
        "read_only": True,
        "policy": {
            "min_closed_for_subtype_decision": MIN_CLOSED_FOR_SUBTYPE_DECISION,
            "min_cities_for_subtype_decision": MIN_CITIES_FOR_SUBTYPE_DECISION,
            "max_missing_quote_ratio": MAX_MISSING_QUOTE_RATIO,
            "min_candidate_win_rate": MIN_CANDIDATE_WIN_RATE,
            "min_candidate_median_return_pct": MIN_CANDIDATE_MEDIAN_RETURN_PCT,
            "max_dead_win_rate": MAX_DEAD_WIN_RATE,
            "entry_band_size": ENTRY_BAND_SIZE,
            "orders_placed": False,
            "live_flags_changed": False,
        },
        "source_paths": {
            "thermal_core_yes_lp_exit_monitor": str(exit_json),
            "thermal_core_yes_lp_repricing_simulator": str(simulator_json),
            "thermal_core_yes_lp_repricing_plans": str(plans_jsonl),
        },
        "summary": {
            "strategies": len(subtype_rows),
            "rows": len(rows),
            "closed": sum(safe_int(row.get("closed")) for row in subtype_rows),
            "paper_pnl_usd": round(sum(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0 for row in subtype_rows), 4),
            "verdict_counts": dict(verdict_counts),
            "band_verdict_counts": dict(band_verdict_counts),
            "candidate_shadow_review": len(candidates),
            "research_candidate_bands": len(research_candidate_bands),
            "v2_candidate_filters": sum(
                1
                for row in v2_filters
                if row.get("v2_filter_verdict") in {"positive_tiny_v2_shadow_filter", "promising_v2_shadow_filter"}
            ),
            "confirmed_lag_v2_paper_cities": [
                row.get("icao") for row in city_tiers if row.get("v2_paper_allowed")
            ],
            "confirmed_lag_source_repair_cities": [
                row.get("icao") for row in city_tiers if row.get("city_tier") == "source_repair_watch"
            ],
            "confirmed_lag_hard_excluded_cities": [
                row.get("icao")
                for row in city_tiers
                if row.get("city_tier") in {"hard_exclude", "tiny_negative_exclude"}
            ],
            "confirmed_lag_station_settlement_status_counts": dict(settlement_status_counts),
            "confirmed_lag_core_strategy_lane": "v2_forward_paper",
            "confirmed_lag_core_strategy_pnl_usd": safe_float(core_lane.get("paper_pnl_usd"), 0.0) or 0.0,
            "confirmed_lag_core_strategy_closed": safe_int(core_lane.get("closed")),
            "confirmed_lag_source_repair_watch_pnl_usd": safe_float(source_repair_lane.get("paper_pnl_usd"), 0.0) or 0.0,
            "confirmed_lag_source_repair_watch_closed": safe_int(source_repair_lane.get("closed")),
            "kill_bands": len(kill_bands),
            "dead_keep_shadow": len(dead),
            "duplicate_health": duplicate_summary,
        },
        "rows": subtype_rows,
        "bands": bands,
        "v2_filters": v2_filters,
        "confirmed_lag_validation_lanes": validation_lanes,
        "confirmed_lag_city_tiers": city_tiers,
        "research_candidate_bands": research_candidate_bands,
        "kill_bands": kill_bands,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Thermal Core YES-LP Subtype Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only subtype audit**. YES-LP remains paper-only.",
        "",
        "## Summary",
        "",
        f"- Strategies: **{summary.get('strategies')}**",
        f"- Closed rows: **{summary.get('closed')}**",
        f"- Paper PnL: **{summary.get('paper_pnl_usd')}**",
        f"- Verdict counts: `{summary.get('verdict_counts')}`",
        f"- Band verdict counts: `{summary.get('band_verdict_counts')}`",
        f"- Research candidate bands: **{summary.get('research_candidate_bands')}**",
        f"- V2 candidate filters: **{summary.get('v2_candidate_filters')}**",
        f"- Confirmed-lag v2 paper cities: `{summary.get('confirmed_lag_v2_paper_cities')}`",
        f"- Confirmed-lag source-repair cities: `{summary.get('confirmed_lag_source_repair_cities')}`",
        f"- Confirmed-lag hard-excluded cities: `{summary.get('confirmed_lag_hard_excluded_cities')}`",
        f"- Confirmed-lag station/settlement statuses: `{summary.get('confirmed_lag_station_settlement_status_counts')}`",
        f"- Confirmed-lag core strategy lane: `{summary.get('confirmed_lag_core_strategy_lane')}`",
        f"- Confirmed-lag core strategy PnL: **{summary.get('confirmed_lag_core_strategy_pnl_usd')}** "
        f"over **{summary.get('confirmed_lag_core_strategy_closed')}** closed rows",
        f"- Confirmed-lag source-repair watch PnL: **{summary.get('confirmed_lag_source_repair_watch_pnl_usd')}** "
        f"over **{summary.get('confirmed_lag_source_repair_watch_closed')}** closed rows; not counted as core",
        f"- Kill bands: **{summary.get('kill_bands')}**",
        f"- Duplicate health: `{summary.get('duplicate_health')}`",
        "",
        "## Subtypes",
        "",
        "| Verdict | Strategy | Class | Closed | W/L/P | Win rate | PnL | Median return | Action |",
        "|---|---|---|---:|---:|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        win_rate = row.get("win_rate_closed")
        median_return = row.get("median_return_pct")
        lines.append(
            f"| {row.get('subtype_verdict')} | {row.get('strategy')} | {row.get('class')} | "
            f"{row.get('closed')} | {row.get('wins')}/{row.get('losses_or_flat')}/{row.get('pending')} | "
            f"{'' if win_rate is None else round(float(win_rate) * 100, 1)} | "
            f"{row.get('paper_pnl_usd')} | {'' if median_return is None else median_return} | "
            f"{row.get('operator_action')} |"
        )
    lines.extend(
        [
            "",
            "## Confirmed-Lag City Tiers",
            "",
            "| Tier | ICAO | City | Station/settlement | Closed | W/L/P | Win rate | PnL | Paper allowed | Re-admission rule |",
            "|---|---|---|---|---:|---:|---:|---:|---|---|",
        ]
    )
    city_tiers = (
        payload.get("confirmed_lag_city_tiers")
        if isinstance(payload.get("confirmed_lag_city_tiers"), list)
        else []
    )
    if not city_tiers:
        lines.append("| - | - | - | - | - | - | - | - | - | No confirmed-lag city evidence yet |")
    for row in city_tiers:
        win_rate = row.get("win_rate_closed")
        lines.append(
            f"| {row.get('city_tier')} | {row.get('icao')} | {row.get('city')} | "
            f"{row.get('station_settlement_status')} | {row.get('closed')} | "
            f"{row.get('wins')}/{row.get('losses_or_flat')}/{row.get('pending')} | "
            f"{'' if win_rate is None else round(float(win_rate) * 100, 1)} | "
            f"{row.get('paper_pnl_usd')} | {row.get('v2_paper_allowed')} | {row.get('next_action')} |"
        )
    lines.extend(
        [
            "",
            "## Confirmed-Lag Validation Lanes",
            "",
            "| Lane | Mode | Core PnL | Cities | Closed | W/L/P | Win rate | PnL | Verdict | Policy |",
            "|---|---|---|---|---:|---:|---:|---:|---|---|",
        ]
    )
    lanes = (
        payload.get("confirmed_lag_validation_lanes")
        if isinstance(payload.get("confirmed_lag_validation_lanes"), list)
        else []
    )
    if not lanes:
        lines.append("| - | - | - | - | - | - | - | - | - | No confirmed-lag lane evidence yet |")
    for row in lanes:
        win_rate = row.get("win_rate_closed")
        lines.append(
            f"| {row.get('lane')} | {row.get('collection_mode')} | "
            f"{row.get('counts_toward_core_strategy_pnl')} | `{row.get('cities')}` | "
            f"{row.get('closed')} | {row.get('wins')}/{row.get('losses_or_flat')}/{row.get('pending')} | "
            f"{'' if win_rate is None else round(float(win_rate) * 100, 1)} | "
            f"{row.get('paper_pnl_usd')} | {row.get('lane_verdict')} | {row.get('lane_policy')} |"
        )
    lines.extend(
        [
            "",
            "## V2 Filters",
            "",
            "| Filter verdict | Filter | Strategy | Closed | W/L/P | Win rate | PnL | Median return | Reason |",
            "|---|---|---|---:|---:|---:|---:|---:|---|",
        ]
    )
    v2_filters = payload.get("v2_filters") if isinstance(payload.get("v2_filters"), list) else []
    if not v2_filters:
        lines.append("| - | - | - | - | - | - | - | - | No v2 filters yet |")
    for row in v2_filters:
        win_rate = row.get("win_rate_closed")
        lines.append(
            f"| {row.get('v2_filter_verdict')} | {row.get('filter_name')} | {row.get('strategy')} | "
            f"{row.get('closed')} | {row.get('wins')}/{row.get('losses_or_flat')}/{row.get('pending')} | "
            f"{'' if win_rate is None else round(float(win_rate) * 100, 1)} | "
            f"{row.get('paper_pnl_usd')} | {row.get('median_return_pct')} | {row.get('v2_filter_reason')} |"
        )
    lines.extend(
        [
            "",
            "## Research Candidate Bands",
            "",
            "| Band verdict | Strategy | Band | Closed | W/L/P | Win rate | PnL | Median return | Reason |",
            "|---|---|---:|---:|---:|---:|---:|---:|---|",
        ]
    )
    candidates = payload.get("research_candidate_bands") if isinstance(payload.get("research_candidate_bands"), list) else []
    if not candidates:
        lines.append("| - | - | - | - | - | - | - | - | No v2 research bands yet |")
    for row in candidates:
        win_rate = row.get("win_rate_closed")
        lines.append(
            f"| {row.get('band_verdict')} | {row.get('strategy')} | {row.get('entry_price_band')} | "
            f"{row.get('closed')} | {row.get('wins')}/{row.get('losses_or_flat')}/{row.get('pending')} | "
            f"{'' if win_rate is None else round(float(win_rate) * 100, 1)} | "
            f"{row.get('paper_pnl_usd')} | {row.get('median_return_pct')} | {row.get('band_reason')} |"
        )
    lines.extend(
        [
            "",
            "## Kill Bands",
            "",
            "| Strategy | Band | Closed | W/L/P | Win rate | PnL | Reason |",
            "|---|---:|---:|---:|---:|---:|---|",
        ]
    )
    kill = payload.get("kill_bands") if isinstance(payload.get("kill_bands"), list) else []
    if not kill:
        lines.append("| - | - | - | - | - | - | No kill bands with large enough sample |")
    for row in kill:
        win_rate = row.get("win_rate_closed")
        lines.append(
            f"| {row.get('strategy')} | {row.get('entry_price_band')} | {row.get('closed')} | "
            f"{row.get('wins')}/{row.get('losses_or_flat')}/{row.get('pending')} | "
            f"{'' if win_rate is None else round(float(win_rate) * 100, 1)} | "
            f"{row.get('paper_pnl_usd')} | {row.get('band_reason')} |"
        )
    lines.extend(
        [
            "",
            "## Entry Bands",
            "",
            "| Strategy | Band | Closed | W/L/P | Win rate | PnL | Subtype verdict | Band verdict |",
            "|---|---:|---:|---:|---:|---:|---|---|",
        ]
    )
    for row in (payload.get("bands") or [])[:80]:
        win_rate = row.get("win_rate_closed")
        lines.append(
            f"| {row.get('strategy')} | {row.get('entry_price_band')} | {row.get('closed')} | "
            f"{row.get('wins')}/{row.get('losses_or_flat')}/{row.get('pending')} | "
            f"{'' if win_rate is None else round(float(win_rate) * 100, 1)} | "
            f"{row.get('paper_pnl_usd')} | {row.get('verdict')} | {row.get('band_verdict')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def run_thermal_core_yes_lp_subtype_audit(
    *,
    exit_json: Path = EXIT_JSON,
    simulator_json: Path = SIMULATOR_JSON,
    plans_jsonl: Path = PLANS_JSONL,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
    band_csv: Path = BAND_CSV,
    city_tier_csv: Path = CITY_TIER_CSV,
    lane_csv: Path = LANE_CSV,
) -> dict[str, Any]:
    payload = build_payload(exit_json=exit_json, simulator_json=simulator_json, plans_jsonl=plans_jsonl)
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(
        output_csv,
        payload.get("rows") if isinstance(payload.get("rows"), list) else [],
        [
            "subtype_verdict",
            "strategy",
            "class",
            "rows",
            "closed",
            "wins",
            "losses_or_flat",
            "pending",
            "missing_quotes",
            "city_count",
            "win_rate_closed",
            "paper_pnl_usd",
            "median_return_pct",
            "avg_entry_price",
            "duplicate_plan_key_rows",
            "subtype_reason",
            "operator_action",
        ],
    )
    write_csv(
        band_csv,
        payload.get("bands") if isinstance(payload.get("bands"), list) else [],
        [
            "strategy",
            "class",
            "entry_price_band",
            "rows",
            "closed",
            "wins",
            "losses_or_flat",
            "pending",
            "win_rate_closed",
            "paper_pnl_usd",
            "median_return_pct",
            "verdict",
            "band_verdict",
            "band_reason",
        ],
    )
    write_csv(
        city_tier_csv,
        payload.get("confirmed_lag_city_tiers")
        if isinstance(payload.get("confirmed_lag_city_tiers"), list)
        else [],
        [
            "city_tier",
            "icao",
            "city",
            "v2_paper_allowed",
            "settlement_source_family",
            "station_settlement_status",
            "station_settlement_reason",
            "re_admission_requirement",
            "rows",
            "closed",
            "wins",
            "losses_or_flat",
            "pending",
            "missing_quotes",
            "win_rate_closed",
            "paper_pnl_usd",
            "median_return_pct",
            "avg_entry_price",
            "city_tier_reason",
            "next_action",
        ],
    )
    write_csv(
        lane_csv,
        payload.get("confirmed_lag_validation_lanes")
        if isinstance(payload.get("confirmed_lag_validation_lanes"), list)
        else [],
        [
            "lane",
            "collection_mode",
            "counts_toward_core_strategy_pnl",
            "cities",
            "city_count",
            "rows",
            "closed",
            "wins",
            "losses_or_flat",
            "pending",
            "missing_quotes",
            "win_rate_closed",
            "paper_pnl_usd",
            "median_return_pct",
            "avg_entry_price",
            "lane_verdict",
            "lane_reason",
            "lane_policy",
        ],
    )
    return payload


def main() -> int:
    payload = run_thermal_core_yes_lp_subtype_audit()
    summary = payload.get("summary") or {}
    print(
        "thermal_core_yes_lp_subtype_audit "
        f"strategies={summary.get('strategies')} "
        f"dead={summary.get('dead_keep_shadow')} "
        f"candidate={summary.get('candidate_shadow_review')} "
        f"pnl={summary.get('paper_pnl_usd')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
