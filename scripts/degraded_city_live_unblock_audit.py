#!/usr/bin/env python3
"""Explain how degraded/shadow cities can move toward live readiness.

Read-only for trading.  The only state it writes is a tiny NZWN flap-watch log
so we can see whether Wellington repeatedly loses its actual bucket.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR, data_file  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
STABILIZATION_JSON = ANALYSIS_DIR / "stabilization_day_audit.json"
SOURCE_JSON = ANALYSIS_DIR / "source_response_integrity_audit.json"
CORRIDOR_JSON = ANALYSIS_DIR / "thermal_core_live_corridor.json"
NEAR_DEAL_JSON = ANALYSIS_DIR / "thermal_core_near_deal_watch.json"
YES_LP_EXIT_JSON = ANALYSIS_DIR / "thermal_core_yes_lp_exit_monitor.json"

OUTPUT_JSON = ANALYSIS_DIR / "degraded_city_live_unblock_audit.json"
OUTPUT_MD = ANALYSIS_DIR / "degraded_city_live_unblock_audit.md"
OUTPUT_CSV = ANALYSIS_DIR / "degraded_city_live_unblock_audit.csv"
NZWN_WATCH_JSONL = data_file("nzwn_actual_bucket_watch.jsonl")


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
        return []
    for line in lines:
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def append_jsonl(path: Path, row: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(dict(row), ensure_ascii=False, sort_keys=True) + "\n")


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def rows(payload: Any) -> list[Mapping[str, Any]]:
    if isinstance(payload, Mapping) and isinstance(payload.get("rows"), list):
        return [row for row in payload["rows"] if isinstance(row, Mapping)]
    return []


def flags(value: Any) -> set[str]:
    if isinstance(value, list):
        return {str(item) for item in value if str(item)}
    return {item for item in str(value or "").split("|") if item}


def group_by_icao(report_rows: Iterable[Mapping[str, Any]]) -> dict[str, list[Mapping[str, Any]]]:
    grouped: dict[str, list[Mapping[str, Any]]] = {}
    for row in report_rows:
        icao = str(row.get("icao") or "").upper()
        if icao:
            grouped.setdefault(icao, []).append(row)
    return grouped


def classify_unblock(row: Mapping[str, Any], corridor_rows: Sequence[Mapping[str, Any]], near_rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    reasons = flags(row.get("reasons"))
    labels = flags(row.get("candidate_labels"))
    quote_rows = int(row.get("quote_rows") or 0)
    shadow_rows = int(row.get("shadow_rows") or 0)
    live_rows = int(row.get("live_pass_rows") or 0)

    source_blockers: list[str] = []
    strategy_blockers: list[str] = []
    market_blockers: list[str] = []
    mechanics_blockers: list[str] = []

    if "actual_bucket_missing" in reasons:
        source_blockers.append("restore_actual_bucket")
    if "source_audit_critical" in reasons:
        source_blockers.append("clear_source_critical")
    if "source_conflict" in reasons or "source_conflict_or_closeout_flag" in reasons:
        source_blockers.append("clear_source_conflict")
    if "nowcast_conflict_advisory" in reasons:
        strategy_blockers.append("nowcast_advisory_collect_shadow")
    if "forecast_above_daymax_post_peak_edge" in reasons:
        strategy_blockers.append("forecast_above_post_peak_edge_review")
    if "closeout_mode_active" in reasons:
        strategy_blockers.append("closeout_mode_collect_settlement_evidence")
    if "medium_source_grade_C" in reasons or "weak_source_grade" in reasons:
        source_blockers.append("improve_source_grade")
    if "medium_source_grade_C_advisory" in reasons:
        strategy_blockers.append("grade_c_advisory_collect_shadow")
    if "actual_bucket_not_scanned" in reasons:
        mechanics_blockers.append("scan_actual_bucket")
    if "missing_market_topology" in reasons:
        mechanics_blockers.append("restore_topology")
    if "no_quote_or_open_child_market_coverage" in reasons or quote_rows == 0:
        market_blockers.append("wait_or_restore_current_quote_rows")
    if "us_unit_mismatch" in str(row.get("reasons") or ""):
        mechanics_blockers.append("fix_us_fahrenheit_unit")

    if "post_peak_upper_NO" in labels:
        strategy_blockers.append("post_peak_NO_wait_for_price_window_or_live_pass")
    if "pre_peak_stall_upper_NO" in labels:
        strategy_blockers.append("pre_peak_stall_collect_shadow_closeout")
    if "confirmed_bucket_lag" in labels:
        strategy_blockers.append("confirmed_lag_repricing_shadow_only")
    if "yes_ladder_hot" in labels:
        strategy_blockers.append("yes_ladder_exit_proof_required")
    if not labels:
        strategy_blockers.append("no_current_core_candidate")

    if live_rows:
        promotion_lane = "live_ready_now"
        next_action = "allow existing auto-bot safeguards to decide; no manual order"
    elif mechanics_blockers:
        promotion_lane = "mechanics_blocked"
        next_action = "fix mechanics before any live promotion"
    elif source_blockers:
        promotion_lane = "source_degraded"
        next_action = "keep shadow-only until source conflict/grade clears for repeated cycles"
    elif shadow_rows:
        promotion_lane = "shadow_collecting"
        next_action = "collect closeout/exit proof; do not promote to live yet"
    elif market_blockers:
        promotion_lane = "market_not_available_now"
        next_action = "keep city in coverage; wait for current quote/candidate instead of forcing a trade"
    else:
        promotion_lane = "watch"
        next_action = "covered but no live-class edge now"

    near_count = sum(1 for item in near_rows if str(item.get("icao") or "").upper() == str(row.get("icao") or "").upper())
    corridor_decisions = Counter(str(item.get("thermal_core_corridor_decision") or "") for item in corridor_rows)
    return {
        "icao": row.get("icao"),
        "city": row.get("city"),
        "stabilization_status": row.get("status"),
        "promotion_lane": promotion_lane,
        "candidate_labels": row.get("candidate_labels"),
        "quote_rows": quote_rows,
        "shadow_rows": shadow_rows,
        "live_pass_rows": live_rows,
        "near_deal_cards": near_count,
        "corridor_decisions": dict(corridor_decisions),
        "source_blockers": "|".join(source_blockers),
        "strategy_blockers": "|".join(strategy_blockers),
        "market_blockers": "|".join(market_blockers),
        "mechanics_blockers": "|".join(mechanics_blockers),
        "next_action": next_action,
        "reasons": row.get("reasons"),
    }


def update_nzwn_watch(source_rows: Sequence[Mapping[str, Any]], *, generated_at_utc: str, watch_jsonl: Path) -> dict[str, Any]:
    nzwn = next((row for row in source_rows if str(row.get("icao") or "").upper() == "NZWN"), {})
    source_issues = flags(nzwn.get("issues"))
    current = {
        "timestamp_utc": generated_at_utc,
        "icao": "NZWN",
        "city": nzwn.get("city") or "Wellington",
        "source_status": nzwn.get("status"),
        "actual_bucket": nzwn.get("actual_bucket"),
        "actual_bucket_missing": "actual_bucket_missing" in source_issues or nzwn.get("actual_bucket") in (None, ""),
        "actual_bucket_scanned": nzwn.get("actual_bucket_scanned"),
        "issues": nzwn.get("issues") or "",
    }
    previous = read_jsonl(watch_jsonl)
    if not previous or previous[-1].get("actual_bucket_missing") != current["actual_bucket_missing"] or previous[-1].get("actual_bucket") != current["actual_bucket"]:
        append_jsonl(watch_jsonl, current)
        previous.append(current)
    recent = previous[-24:]
    missing_count = sum(1 for row in recent if row.get("actual_bucket_missing"))
    return {
        "current": current,
        "recent_rows": len(recent),
        "recent_missing_count": missing_count,
        "recent_ok_count": len(recent) - missing_count,
        "flap_detected": 0 < missing_count < len(recent),
        "watch_path": str(watch_jsonl),
    }


def build_payload(
    *,
    stabilization_json: Path = STABILIZATION_JSON,
    source_json: Path = SOURCE_JSON,
    corridor_json: Path = CORRIDOR_JSON,
    near_deal_json: Path = NEAR_DEAL_JSON,
    yes_lp_exit_json: Path = YES_LP_EXIT_JSON,
    nzwn_watch_jsonl: Path = NZWN_WATCH_JSONL,
    generated_at_utc: str | None = None,
    update_watch: bool = True,
) -> dict[str, Any]:
    generated = generated_at_utc or now_utc()
    stabilization = read_json(stabilization_json, {})
    source = read_json(source_json, {})
    corridor = read_json(corridor_json, {})
    near_deal = read_json(near_deal_json, {})
    yes_lp_exit = read_json(yes_lp_exit_json, {})

    stabilization_rows = rows(stabilization)
    corridor_by_icao = group_by_icao(rows(corridor))
    near_rows = rows(near_deal)
    audit_rows = [
        classify_unblock(row, corridor_by_icao.get(str(row.get("icao") or "").upper(), []), near_rows)
        for row in stabilization_rows
        if row.get("status") in {"degraded", "blocked", "shadow", "live-ready"}
    ]
    lane_counts = Counter(str(row.get("promotion_lane")) for row in audit_rows)
    status_counts = Counter(str(row.get("stabilization_status")) for row in audit_rows)
    source_blocker_counts: Counter[str] = Counter()
    strategy_blocker_counts: Counter[str] = Counter()
    market_blocker_counts: Counter[str] = Counter()
    mechanics_blocker_counts: Counter[str] = Counter()
    for row in audit_rows:
        source_blocker_counts.update(flags(row.get("source_blockers")))
        strategy_blocker_counts.update(flags(row.get("strategy_blockers")))
        market_blocker_counts.update(flags(row.get("market_blockers")))
        mechanics_blocker_counts.update(flags(row.get("mechanics_blockers")))
    nzwn_watch = update_nzwn_watch(rows(source), generated_at_utc=generated, watch_jsonl=nzwn_watch_jsonl) if update_watch else {}
    yes_summary = yes_lp_exit.get("summary") if isinstance(yes_lp_exit.get("summary"), Mapping) else {}
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "degraded_city_live_unblock_audit",
        "read_only": True,
        "source_paths": {
            "stabilization_day_audit": str(stabilization_json),
            "source_response_integrity_audit": str(source_json),
            "thermal_core_live_corridor": str(corridor_json),
            "thermal_core_near_deal_watch": str(near_deal_json),
            "thermal_core_yes_lp_exit_monitor": str(yes_lp_exit_json),
        },
        "summary": {
            "cities": len(audit_rows),
            "status_counts": dict(status_counts),
            "promotion_lane_counts": dict(lane_counts),
            "ready_for_live_count": lane_counts.get("live_ready_now", 0),
            "source_degraded_count": lane_counts.get("source_degraded", 0),
            "mechanics_blocked_count": lane_counts.get("mechanics_blocked", 0),
            "shadow_collecting_count": lane_counts.get("shadow_collecting", 0),
            "market_not_available_now_count": lane_counts.get("market_not_available_now", 0),
            "source_blocker_counts": dict(source_blocker_counts),
            "strategy_blocker_counts": dict(strategy_blocker_counts),
            "market_blocker_counts": dict(market_blocker_counts),
            "mechanics_blocker_counts": dict(mechanics_blocker_counts),
            "nzwn_watch": nzwn_watch,
            "yes_lp_exit_summary": yes_summary,
        },
        "rows": audit_rows,
    }


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, audit_rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "promotion_lane",
        "stabilization_status",
        "icao",
        "city",
        "candidate_labels",
        "quote_rows",
        "shadow_rows",
        "live_pass_rows",
        "near_deal_cards",
        "source_blockers",
        "strategy_blockers",
        "market_blockers",
        "mechanics_blockers",
        "next_action",
        "reasons",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in audit_rows:
            writer.writerow(dict(row))


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    nzwn = summary.get("nzwn_watch") if isinstance(summary.get("nzwn_watch"), Mapping) else {}
    yes_lp = summary.get("yes_lp_exit_summary") if isinstance(summary.get("yes_lp_exit_summary"), Mapping) else {}
    lines = [
        "# Degraded City Live Unblock Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only audit: what each city needs before live promotion.",
        "",
        "## Summary",
        "",
        f"- Promotion lanes: `{summary.get('promotion_lane_counts')}`",
        f"- Ready for live now: **{summary.get('ready_for_live_count')}**",
        f"- Source degraded: **{summary.get('source_degraded_count')}**",
        f"- Mechanics blocked: **{summary.get('mechanics_blocked_count')}**",
        f"- Shadow collecting: **{summary.get('shadow_collecting_count')}**",
        f"- Market unavailable now: **{summary.get('market_not_available_now_count')}**",
        f"- Source blocker groups: `{summary.get('source_blocker_counts')}`",
        f"- Market blocker groups: `{summary.get('market_blocker_counts')}`",
        f"- Strategy blocker groups: `{summary.get('strategy_blocker_counts')}`",
        f"- Mechanics blocker groups: `{summary.get('mechanics_blocker_counts')}`",
        f"- NZWN watch: `{nzwn}`",
        f"- YES-LP exit summary: `{yes_lp}`",
        "",
        "## City Actions",
        "",
        "| Lane | City | Status | Labels | Quotes | Shadow | Near | Source blockers | Strategy blockers | Next action |",
        "|---|---|---|---|---:|---:|---:|---|---|---|",
    ]
    rank = {
        "live_ready_now": 0,
        "mechanics_blocked": 1,
        "source_degraded": 2,
        "shadow_collecting": 3,
        "market_not_available_now": 4,
        "watch": 5,
    }
    for row in sorted(payload.get("rows") or [], key=lambda item: (rank.get(str(item.get("promotion_lane")), 9), str(item.get("icao")))):
        lines.append(
            f"| `{row.get('promotion_lane')}` | {row.get('city')} `{row.get('icao')}` | "
            f"{row.get('stabilization_status')} | {row.get('candidate_labels') or ''} | "
            f"{row.get('quote_rows')} | {row.get('shadow_rows')} | {row.get('near_deal_cards')} | "
            f"{row.get('source_blockers') or ''} | {row.get('strategy_blockers') or ''} | "
            f"{row.get('next_action')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def run_degraded_city_live_unblock_audit(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload()
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, payload.get("rows") if isinstance(payload.get("rows"), list) else [])
    return payload


def main() -> int:
    payload = run_degraded_city_live_unblock_audit()
    summary = payload["summary"]
    print(
        "degraded_city_live_unblock_audit "
        f"lanes={summary.get('promotion_lane_counts')} "
        f"nzwn_missing={summary.get('nzwn_watch', {}).get('current', {}).get('actual_bucket_missing')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
