#!/usr/bin/env python3
"""Build a concrete upgrade worklist for C-rated cities.

Read-only. This report converts city passports into queues that can move
watch cities toward B/A: closeout proof, source repair, quote coverage, timing
window, and strategy fit.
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
from scripts.live_pool_builder import market_ok, read_json, rows, safe_float, source_ok, split_codes  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
PASSPORT_JSON = ANALYSIS_DIR / "city_passport_matrix.json"
UPGRADE_JSON = ANALYSIS_DIR / "city_upgrade_path.json"
LIVE_POOL_JSON = ANALYSIS_DIR / "live_pool_builder.json"
OUTPUT_JSON = ANALYSIS_DIR / "c_group_upgrade_worklist.json"
OUTPUT_MD = ANALYSIS_DIR / "c_group_upgrade_worklist.md"
OUTPUT_CSV = ANALYSIS_DIR / "c_group_upgrade_worklist.csv"

UPPER_NO = "post_peak_upper_NO"
PROVEN_NON_LIVE_STRATEGIES = {"yes_ladder_hot", "printed_bucket_market_lag", "confirmed_bucket_lag"}


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def keyed(rows_: Sequence[Mapping[str, Any]], key: str = "icao") -> dict[str, Mapping[str, Any]]:
    return {str(row.get(key) or "").upper(): row for row in rows_ if row.get(key)}


def has_closeout_need(passport_row: Mapping[str, Any], upgrade_row: Optional[Mapping[str, Any]]) -> bool:
    strategy = str(passport_row.get("router_strategy") or "")
    blockers = split_codes(upgrade_row.get("upgrade_blockers") if upgrade_row else None)
    strategy_blockers = split_codes(passport_row.get("strategy_blockers"))
    if "collect_closeout_evidence" in blockers:
        return True
    if any("closeout" in code for code in blockers + strategy_blockers):
        return True
    return strategy == UPPER_NO and str(passport_row.get("plateau_proof") or "") == "strong_plateau_proof"


def has_quote_need(passport_row: Mapping[str, Any], live_pool_row: Optional[Mapping[str, Any]]) -> bool:
    blockers = split_codes(live_pool_row.get("blockers") if live_pool_row else None)
    return (not market_ok(passport_row)) or any(
        code in blockers
        for code in ("market_quotes_not_clean", "upper_no_corridor_not_allowed", "token_bridge_not_ready")
    )


def has_timing_need(passport_row: Mapping[str, Any], upgrade_row: Optional[Mapping[str, Any]]) -> bool:
    blockers = split_codes(upgrade_row.get("upgrade_blockers") if upgrade_row else None)
    phase = str(passport_row.get("thermal_phase") or passport_row.get("router_phase") or "")
    permission = str(passport_row.get("router_permission") or "")
    if "wait_for_corridor_or_shadow_pass" in blockers:
        return True
    return permission in {"blocked", "none"} and phase not in {"spent_or_plateau", "post_peak_stall"}


def has_strategy_need(passport_row: Mapping[str, Any], upgrade_row: Optional[Mapping[str, Any]]) -> bool:
    strategy = str(passport_row.get("router_strategy") or "none")
    blockers = split_codes(upgrade_row.get("upgrade_blockers") if upgrade_row else None)
    if strategy == "none":
        return True
    if strategy in PROVEN_NON_LIVE_STRATEGIES:
        return True
    return "keep_yes_lag_shadow_until_exit_proof" in blockers


def primary_lane(
    passport_row: Mapping[str, Any],
    upgrade_row: Optional[Mapping[str, Any]],
    live_pool_row: Optional[Mapping[str, Any]],
) -> str:
    if not source_ok(passport_row):
        return "source_repair"
    if has_quote_need(passport_row, live_pool_row):
        return "quote_coverage"
    if has_closeout_need(passport_row, upgrade_row):
        return "closeout_proof"
    if has_strategy_need(passport_row, upgrade_row):
        return "strategy_fit"
    if has_timing_need(passport_row, upgrade_row):
        return "wait_phase"
    return "ready_for_shadow_review"


def lane_reasons(
    passport_row: Mapping[str, Any],
    upgrade_row: Optional[Mapping[str, Any]],
    live_pool_row: Optional[Mapping[str, Any]],
) -> list[str]:
    reasons: list[str] = []
    if not source_ok(passport_row):
        reasons.append("source_not_clean")
    if has_quote_need(passport_row, live_pool_row):
        reasons.append("quote_or_corridor_coverage_needed")
    if has_closeout_need(passport_row, upgrade_row):
        reasons.append("closeout_proof_needed")
    if has_strategy_need(passport_row, upgrade_row):
        reasons.append("strategy_not_live_proven")
    if has_timing_need(passport_row, upgrade_row):
        reasons.append("wait_for_correct_phase_or_corridor")
    return reasons or ["review_ready"]


def next_action_for(lane: str, passport_row: Mapping[str, Any]) -> str:
    strategy = str(passport_row.get("router_strategy") or "none")
    if lane == "closeout_proof":
        return f"keep {strategy} in paper/shadow and collect closed outcome for this city"
    if lane == "source_repair":
        return "repair source flags until source is clean for repeated cycles"
    if lane == "quote_coverage":
        return "restore token/quote/corridor coverage from Polymarket hub"
    if lane == "strategy_fit":
        return "keep out of live until strategy has exit/closeout proof for this city"
    if lane == "wait_phase":
        return "wait for the city local day to reach the strategy window"
    return "review for B promotion after one clean repeated cycle"


def priority_for(lane: str, passport_row: Mapping[str, Any], live_pool_row: Optional[Mapping[str, Any]]) -> int:
    score = {
        "closeout_proof": 90,
        "quote_coverage": 80,
        "strategy_fit": 65,
        "wait_phase": 50,
        "source_repair": 45,
        "ready_for_shadow_review": 95,
    }.get(lane, 0)
    if str(passport_row.get("router_strategy") or "") == UPPER_NO:
        score += 20
    price = safe_float(passport_row.get("router_price"))
    if price is not None and price <= 0.18:
        score += 15
    if live_pool_row and str(live_pool_row.get("permission") or "") == "shadow_only":
        score += 10
    if str(passport_row.get("plateau_proof") or "") == "strong_plateau_proof":
        score += 10
    return score


def build_row(
    passport_row: Mapping[str, Any],
    upgrade_row: Optional[Mapping[str, Any]],
    live_pool_row: Optional[Mapping[str, Any]],
) -> Dict[str, Any]:
    lane = primary_lane(passport_row, upgrade_row, live_pool_row)
    return {
        "icao": passport_row.get("icao"),
        "city": passport_row.get("city"),
        "rating": passport_row.get("rating"),
        "target_rating": "B",
        "profile": passport_row.get("profile"),
        "thermal_phase": passport_row.get("thermal_phase"),
        "plateau_proof": passport_row.get("plateau_proof"),
        "source_grade": passport_row.get("source_grade"),
        "source_status": passport_row.get("source_status"),
        "strategy": passport_row.get("router_strategy"),
        "router_permission": passport_row.get("router_permission"),
        "entry_price": passport_row.get("router_price"),
        "live_pool_permission": live_pool_row.get("permission") if live_pool_row else None,
        "upgrade_lane": lane,
        "upgrade_reasons": lane_reasons(passport_row, upgrade_row, live_pool_row),
        "next_action": next_action_for(lane, passport_row),
        "priority": priority_for(lane, passport_row, live_pool_row),
        "upgrade_action": upgrade_row.get("upgrade_action") if upgrade_row else None,
        "upgrade_blockers": upgrade_row.get("upgrade_blockers") if upgrade_row else [],
    }


def build_payload(
    *,
    passport_json: Path = PASSPORT_JSON,
    upgrade_json: Path = UPGRADE_JSON,
    live_pool_json: Path = LIVE_POOL_JSON,
    generated_at_utc: Optional[str] = None,
) -> Dict[str, Any]:
    passport_payload = read_json(passport_json, {})
    upgrade_payload = read_json(upgrade_json, {})
    live_pool_payload = read_json(live_pool_json, {})
    upgrade_by_icao = keyed(rows(upgrade_payload))
    pool_by_icao = keyed(rows(live_pool_payload))
    c_rows = [
        build_row(row, upgrade_by_icao.get(str(row.get("icao") or "").upper()), pool_by_icao.get(str(row.get("icao") or "").upper()))
        for row in rows(passport_payload)
        if str(row.get("rating") or "") == "C"
    ]
    c_rows.sort(key=lambda row: (-int(row.get("priority") or 0), str(row.get("icao") or "")))
    lanes = Counter(str(row.get("upgrade_lane")) for row in c_rows)
    strategies = Counter(str(row.get("strategy") or "none") for row in c_rows)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "c_group_upgrade_worklist",
        "read_only": True,
        "real_polymarket_order_sent": False,
        "live_flags_changed": False,
        "source_paths": {
            "city_passport_matrix": str(passport_json),
            "city_upgrade_path": str(upgrade_json),
            "live_pool_builder": str(live_pool_json),
        },
        "summary": {
            "c_cities": len(c_rows),
            "by_upgrade_lane": dict(lanes),
            "by_strategy": dict(strategies),
            "top_closeout_candidates": [
                row.get("icao") for row in c_rows if row.get("upgrade_lane") == "closeout_proof"
            ][:10],
            "top_quote_candidates": [
                row.get("icao") for row in c_rows if row.get("upgrade_lane") == "quote_coverage"
            ][:10],
            "top_source_candidates": [
                row.get("icao") for row in c_rows if row.get("upgrade_lane") == "source_repair"
            ][:10],
            "ready_for_shadow_review": [
                row.get("icao") for row in c_rows if row.get("upgrade_lane") == "ready_for_shadow_review"
            ][:10],
        },
        "rows": c_rows,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# C Group Upgrade Worklist",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only worklist for moving C-rated cities toward B/A. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- C cities: **{summary.get('c_cities')}**",
        f"- Lanes: `{summary.get('by_upgrade_lane')}`",
        f"- Strategies: `{summary.get('by_strategy')}`",
        f"- Closeout candidates: `{summary.get('top_closeout_candidates')}`",
        f"- Quote candidates: `{summary.get('top_quote_candidates')}`",
        f"- Source candidates: `{summary.get('top_source_candidates')}`",
        "",
        "| Priority | Lane | ICAO | Strategy | Price | Source | Live pool | Reasons | Next action |",
        "| ---: | --- | --- | --- | ---: | --- | --- | --- | --- |",
    ]
    for row in payload.get("rows") or []:
        reasons = ",".join(str(item) for item in row.get("upgrade_reasons") or [])
        lines.append(
            f"| {row.get('priority')} | {row.get('upgrade_lane')} | `{row.get('icao')}` | "
            f"{row.get('strategy')} | {row.get('entry_price')} | {row.get('source_grade')}/{row.get('source_status')} | "
            f"{row.get('live_pool_permission')} | {reasons} | {row.get('next_action')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


FIELDNAMES = [
    "priority",
    "upgrade_lane",
    "icao",
    "city",
    "target_rating",
    "profile",
    "thermal_phase",
    "plateau_proof",
    "source_grade",
    "source_status",
    "strategy",
    "router_permission",
    "entry_price",
    "live_pool_permission",
    "upgrade_reasons",
    "next_action",
    "upgrade_action",
    "upgrade_blockers",
]


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, work_rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDNAMES, extrasaction="ignore")
        writer.writeheader()
        for row in work_rows:
            flat = dict(row)
            for key in ("upgrade_reasons", "upgrade_blockers"):
                if isinstance(flat.get(key), list):
                    flat[key] = "|".join(str(item) for item in flat[key])
            writer.writerow(flat)


def run_c_group_upgrade_worklist(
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
    payload = run_c_group_upgrade_worklist()
    summary = payload.get("summary") or {}
    print(
        "c_group_upgrade_worklist "
        f"c_cities={summary.get('c_cities')} "
        f"lanes={summary.get('by_upgrade_lane')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
