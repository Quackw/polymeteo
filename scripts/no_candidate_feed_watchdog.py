#!/usr/bin/env python3
"""Explain why NO candidates did or did not reach the live candidate queue.

Read-only: no orders, no live flag changes, no kill-switch changes. This report
is the missing "why is the bot silent?" layer between raw preview/scanner data
and the final live gate.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from trading.project_auto_paper_executor import read_json, shortlist_rows, write_json  # noqa: E402
from project_paths import BASE_DIR  # noqa: E402
from trading.project_trade_tickets import safe_float  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
PREVIEW_GATE_CSV = ANALYSIS_DIR / "preview_gate_log.csv"
CITY_TRUST_JSON = ANALYSIS_DIR / "polymeteo_2_0_city_trust_radar.json"
TODAY_DESK_JSON = ANALYSIS_DIR / "polymeteo_2_0_today_strategy_desk.json"
ALL_CITY_NO_PROBE_JSON = ANALYSIS_DIR / "all_city_no_probe_scanner.json"
DAILY_SHORTLIST_JSON = ANALYSIS_DIR / "polymeteo_2_0_daily_shortlist.json"
PROMOTION_AUDIT_JSON = ANALYSIS_DIR / "promotion_matrix_live_gate_audit.json"
TOPOLOGY_WATCHDOG_JSON = ANALYSIS_DIR / "polymarket_weather_topology_watchdog.json"
SOURCE_THERMAL_CSV = ANALYSIS_DIR / "source_thermal_movement_audit.csv"
OUTPUT_JSON = ANALYSIS_DIR / "no_candidate_feed_watchdog.json"
OUTPUT_MD = ANALYSIS_DIR / "no_candidate_feed_watchdog.md"

NO_EDGE_THRESHOLD_PP = -18.0
STRONG_NO_EDGE_THRESHOLD_PP = -40.0
ICAO_ALIASES = {
    "LFPG": "LFPB",
}


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def rows_from(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, Mapping) and isinstance(payload.get("rows"), list):
        return [row for row in payload["rows"] if isinstance(row, dict)]
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    return []


def read_csv_rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    try:
        with path.open("r", encoding="utf-8", newline="") as handle:
            return [dict(row) for row in csv.DictReader(handle)]
    except OSError:
        return []


def normalize_icao(value: Any) -> str:
    code = str(value or "").strip().upper()
    return ICAO_ALIASES.get(code, code)


def edge_to_pp(value: Any) -> Optional[float]:
    parsed = safe_float(value)
    if parsed is None:
        return None
    return parsed * 100.0 if abs(parsed) <= 1.0 else parsed


def latest_by_icao(rows: Sequence[Mapping[str, Any]], *, time_keys: Sequence[str]) -> dict[str, Mapping[str, Any]]:
    latest: dict[str, Mapping[str, Any]] = {}
    for row in rows:
        icao = normalize_icao(row.get("icao"))
        if not icao:
            continue
        previous = latest.get(icao)
        if previous is None:
            latest[icao] = row
            continue
        row_time = first_time(row, time_keys)
        prev_time = first_time(previous, time_keys)
        if row_time >= prev_time:
            latest[icao] = row
    return latest


def grouped_by_icao(rows: Iterable[Mapping[str, Any]]) -> dict[str, list[Mapping[str, Any]]]:
    grouped: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        icao = normalize_icao(row.get("icao"))
        if icao:
            grouped[icao].append(row)
    return grouped


def city_rows_with_source_scan(
    city_rows: Sequence[Mapping[str, Any]],
    source_thermal_rows: Sequence[Mapping[str, Any]],
) -> list[Mapping[str, Any]]:
    merged: list[Mapping[str, Any]] = [row for row in city_rows]
    seen = {normalize_icao(row.get("icao")) for row in merged if normalize_icao(row.get("icao"))}
    for row in source_thermal_rows:
        icao = normalize_icao(row.get("icao"))
        if not icao or icao in seen:
            continue
        merged.append(
            {
                "icao": icao,
                "city": row.get("city") or icao,
                "city_status": "source_scan_only",
                "trust_level": row.get("source_grade") or "unknown",
                "default_side": "WAIT",
                "no_wins": None,
                "no_losses": None,
                "no_candidates": None,
            }
        )
        seen.add(icao)
    return merged


def first_time(row: Mapping[str, Any], keys: Sequence[str]) -> str:
    for key in keys:
        value = str(row.get(key) or "").strip()
        if value:
            return value
    return ""


def quote_scan_coverage(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    by_icao = {
        normalize_icao(row.get("icao"))
        for row in rows
        if normalize_icao(row.get("icao"))
        and (
            str(row.get("scanned_strikes") or "").strip()
            or str(row.get("actual_bucket_scanned") or "").strip().lower() in {"1", "true", "yes"}
        )
    }
    return {
        "rows": len(rows),
        "covered_cities": len(by_icao),
        "covered_icaos": sorted(by_icao),
    }


def topology_status(payload: Mapping[str, Any], *, source_thermal_rows: Sequence[Mapping[str, Any]] = ()) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    visible = int(summary.get("visible_slugs") or 0)
    hidden = int(summary.get("hidden_api_slugs") or 0)
    open_child = int(summary.get("open_child_markets") or 0)
    if visible or hidden or open_child:
        return "available"
    coverage = quote_scan_coverage(source_thermal_rows)
    if coverage["covered_cities"]:
        return "quote_rows_present_topology_degraded"
    generated = int(summary.get("generated_station_slugs") or 0)
    validated = int(summary.get("generated_validated") or 0)
    if generated or validated:
        return "generated_probe_failed"
    if summary.get("visible_page_status") == "fetch_failed" or summary.get("hidden_api_errors"):
        return "fetch_failed"
    return "unknown"


def scanner_state(scanner_path: Path, scanner_payload: Mapping[str, Any]) -> str:
    if not scanner_path.exists():
        return "missing_report"
    rows = rows_from(scanner_payload)
    if rows:
        return "has_rows"
    return "empty"


def shortlist_state(rows: Sequence[Mapping[str, Any]]) -> str:
    if not rows:
        return "not_in_shortlist"
    sides = {str(row.get("side") or "").upper() for row in rows}
    if "NO" in sides:
        return "shortlist_no"
    if "YES" in sides:
        return "shortlist_yes_only"
    if "DO_NOT_TOUCH" in sides:
        return "shortlist_do_not_touch"
    return "shortlist_wait"


def queue_state(rows: Sequence[Mapping[str, Any]]) -> str:
    if not rows:
        return "not_in_candidate_queue"
    statuses = {str(row.get("status") or "") for row in rows}
    if "ready_to_send" in statuses:
        return "ready_to_send"
    if any(status.startswith("quality_pass") for status in statuses):
        return "quality_pass_live_blocked"
    if "quality_blocked" in statuses:
        return "quality_blocked"
    return "candidate_queue_other"


def no_setup_from_preview(row: Optional[Mapping[str, Any]]) -> tuple[bool, bool, Optional[float]]:
    if not row:
        return False, False, None
    edge = edge_to_pp(row.get("edge_pct"))
    if edge is None:
        return False, False, None
    return edge <= NO_EDGE_THRESHOLD_PP, edge <= STRONG_NO_EDGE_THRESHOLD_PP, edge


def classify_city(
    *,
    city: Mapping[str, Any],
    preview: Optional[Mapping[str, Any]],
    scanner_rows: Sequence[Mapping[str, Any]],
    desk_rows: Sequence[Mapping[str, Any]],
    shortlist_rows_for_city: Sequence[Mapping[str, Any]],
    queue_rows: Sequence[Mapping[str, Any]],
    topology: str,
    scanner: str,
) -> tuple[str, str, str]:
    q_state = queue_state(queue_rows)
    if q_state == "ready_to_send":
        return "ready_to_trade", "NO upper candidate passed quality and live gates", "Let auto-bot execute within limits."
    if q_state in {"quality_pass_live_blocked", "quality_blocked"}:
        reason = queue_rows[0].get("primary_reason") if queue_rows else q_state
        return q_state, str(reason or q_state), "Inspect live/quality blockers in Promotion Matrix."

    if scanner == "missing_report":
        return (
            "scanner_missing",
            "all_city_no_probe_scanner report is missing",
            "Run all_city_no_probe_scanner before daily_shortlist so quote-level NO probes can enter the feed.",
        )
    if topology in {"fetch_failed", "generated_probe_failed"}:
        return (
            "market_topology_unavailable",
            "topology watchdog could not fetch visible/API weather markets",
            "Refresh topology/market discovery; without market structure the bot cannot reliably find tradable tokens.",
        )

    has_no_edge, has_strong_no_edge, edge = no_setup_from_preview(preview)
    s_state = shortlist_state(shortlist_rows_for_city)
    if s_state == "shortlist_no":
        return (
            "shortlist_no_not_in_queue",
            "city has NO in shortlist but no NO upper candidate queue row",
            "Check good_trade_detector classification and live gate audit for this row.",
        )

    live_eligible_scanner = [row for row in scanner_rows if row.get("scanner_live_eligible")]
    blocked_scanner = [row for row in scanner_rows if row.get("scanner_block_reason")]
    if live_eligible_scanner:
        return (
            "scanner_live_eligible_not_shortlisted",
            "scanner produced live-eligible NO row but shortlist did not carry it",
            "Check daily_shortlist seen_trade_keys/current_only handling.",
        )
    if blocked_scanner:
        return (
            "scanner_price_blocked",
            str(blocked_scanner[0].get("scanner_block_reason") or "scanner price block"),
            "Wait for price to enter allowed NO band or adjust policy only after evidence review.",
        )

    if has_strong_no_edge:
        gates = str((preview or {}).get("blocking_gates") or "")
        return (
            "strong_no_edge_but_no_quote_candidate",
            f"preview edge {edge:.1f}pp but scanner/quote layer did not produce a tradable NO",
            f"Inspect quote availability and blocking gates: {gates or 'none'}",
        )
    if has_no_edge:
        return (
            "weak_no_edge_collect",
            f"preview edge {edge:.1f}pp is negative but below strong probe threshold",
            "Keep in shadow unless market price becomes attractive or edge strengthens.",
        )
    if preview is None:
        return (
            "no_preview_signal",
            "city is in trust radar but has no current preview_gate row",
            "Check card/runtime publication for this city.",
        )
    if s_state == "shortlist_do_not_touch":
        return (
            "do_not_touch_policy",
            "daily shortlist marks city DO_NOT_TOUCH",
            "Do not trade; wait for Herbie/source/maturity repair.",
        )
    if s_state == "shortlist_wait":
        return (
            "wait_no_no_condition",
            "city is visible but no NO condition passed",
            "Wait for market overpricing, stronger negative edge, or better maturity.",
        )
    if desk_rows:
        return (
            "desk_rows_not_no",
            "strategy desk has rows but none became a NO live candidate",
            "Inspect desk priority/strategy classification.",
        )
    return (
        "no_trade_setup",
        "no current NO setup detected",
        "Continue monitoring.",
    )


def build_rows(
    *,
    city_rows: Sequence[Mapping[str, Any]],
    preview_rows: Sequence[Mapping[str, Any]],
    scanner_rows: Sequence[Mapping[str, Any]],
    desk_rows: Sequence[Mapping[str, Any]],
    shortlist_rows_source: Sequence[Mapping[str, Any]],
    queue_rows: Sequence[Mapping[str, Any]],
    topology: str,
    scanner: str,
) -> list[dict[str, Any]]:
    latest_preview = latest_by_icao(
        preview_rows,
        time_keys=("updated_at_utc", "preview_last_seen_at_utc", "signal_time_utc"),
    )
    scanner_by_city = grouped_by_icao(scanner_rows)
    desk_by_city = grouped_by_icao(desk_rows)
    shortlist_by_city = grouped_by_icao(shortlist_rows_source)
    queue_by_city = grouped_by_icao(queue_rows)
    output: list[dict[str, Any]] = []
    for city in sorted(city_rows, key=lambda row: normalize_icao(row.get("icao"))):
        icao = normalize_icao(city.get("icao"))
        if not icao:
            continue
        preview = latest_preview.get(icao)
        has_no_edge, has_strong_no_edge, edge = no_setup_from_preview(preview)
        status, reason, next_action = classify_city(
            city=city,
            preview=preview,
            scanner_rows=scanner_by_city.get(icao, []),
            desk_rows=desk_by_city.get(icao, []),
            shortlist_rows_for_city=shortlist_by_city.get(icao, []),
            queue_rows=queue_by_city.get(icao, []),
            topology=topology,
            scanner=scanner,
        )
        srows = shortlist_by_city.get(icao, [])
        qrows = queue_by_city.get(icao, [])
        output.append(
            {
                "icao": icao,
                "city": city.get("city") or icao,
                "status": status,
                "reason": reason,
                "next_action": next_action,
                "city_status": city.get("city_status"),
                "trust_level": city.get("trust_level"),
                "default_side": city.get("default_side"),
                "no_wins": city.get("no_wins"),
                "no_losses": city.get("no_losses"),
                "no_candidates": city.get("no_candidates"),
                "preview_present": preview is not None,
                "preview_decision": preview.get("decision") if preview else None,
                "contract_label": preview.get("contract_label") if preview else None,
                "preview_edge_pp": round(edge, 4) if edge is not None else None,
                "has_no_edge": has_no_edge,
                "has_strong_no_edge": has_strong_no_edge,
                "preview_verdict": preview.get("preview_verdict") if preview else None,
                "preview_status": preview.get("preview_status") if preview else None,
                "blocking_gates": preview.get("blocking_gates") if preview else None,
                "blocking_reason": preview.get("blocking_reason") if preview else None,
                "scanner_rows": len(scanner_by_city.get(icao, [])),
                "scanner_live_eligible": sum(1 for row in scanner_by_city.get(icao, []) if row.get("scanner_live_eligible")),
                "scanner_block_reasons": sorted({str(row.get("scanner_block_reason") or "") for row in scanner_by_city.get(icao, []) if row.get("scanner_block_reason")}),
                "desk_rows": len(desk_by_city.get(icao, [])),
                "shortlist_state": shortlist_state(srows),
                "shortlist_sides": sorted({str(row.get("side") or "") for row in srows}),
                "queue_state": queue_state(qrows),
                "queue_rows": len(qrows),
                "queue_statuses": sorted({str(row.get("status") or "") for row in qrows}),
            }
        )
    status_rank = {
        "ready_to_trade": 0,
        "quality_pass_live_blocked": 1,
        "quality_blocked": 2,
        "shortlist_no_not_in_queue": 3,
        "scanner_live_eligible_not_shortlisted": 4,
        "strong_no_edge_but_no_quote_candidate": 5,
        "scanner_missing": 6,
        "market_topology_unavailable": 7,
        "scanner_price_blocked": 8,
    }
    output.sort(key=lambda row: (status_rank.get(str(row.get("status")), 20), row.get("icao") or ""))
    return output


def summarize(rows: Sequence[Mapping[str, Any]], *, topology: str, scanner: str) -> dict[str, Any]:
    return {
        "cities": len(rows),
        "topology_status": topology,
        "scanner_status": scanner,
        "by_status": dict(Counter(str(row.get("status") or "unknown") for row in rows)),
        "ready_to_trade": sum(1 for row in rows if row.get("status") == "ready_to_trade"),
        "quality_blocked_or_live_blocked": sum(
            1
            for row in rows
            if str(row.get("status") or "").startswith("quality")
        ),
        "strong_no_edge_without_candidate": sum(
            1
            for row in rows
            if row.get("status") == "strong_no_edge_but_no_quote_candidate"
        ),
        "negative_edge_cities": sum(1 for row in rows if row.get("has_no_edge")),
        "strong_negative_edge_cities": sum(1 for row in rows if row.get("has_strong_no_edge")),
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# NO Candidate Feed Watchdog",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        f"Mode: `{payload.get('mode')}`",
        "",
        "Read-only: explains candidate feed gaps; no orders and no live flag changes.",
        "",
        "## Summary",
        "",
        f"- Cities: **{summary.get('cities')}**",
        f"- Topology status: **{summary.get('topology_status')}**",
        f"- Scanner status: **{summary.get('scanner_status')}**",
        f"- Ready to trade: **{summary.get('ready_to_trade')}**",
        f"- Negative-edge cities: **{summary.get('negative_edge_cities')}**",
        f"- Strong negative-edge cities: **{summary.get('strong_negative_edge_cities')}**",
        f"- By status: `{summary.get('by_status')}`",
        "",
        "## City Feed",
        "",
        "| ICAO | City | Status | Edge | Preview | Shortlist | Queue | Reason | Next |",
        "|---|---|---|---:|---|---|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        lines.append(
            "| {icao} | {city} | `{status}` | {edge} | {preview} | {shortlist} | {queue} | {reason} | {next_action} |".format(
                icao=row.get("icao"),
                city=str(row.get("city") or "").replace("|", "/"),
                status=row.get("status"),
                edge=row.get("preview_edge_pp") if row.get("preview_edge_pp") is not None else "",
                preview=str(row.get("preview_verdict") or "").replace("|", "/"),
                shortlist=str(row.get("shortlist_state") or "").replace("|", "/"),
                queue=str(row.get("queue_state") or "").replace("|", "/"),
                reason=str(row.get("reason") or "").replace("|", "/"),
                next_action=str(row.get("next_action") or "").replace("|", "/"),
            )
        )
    return "\n".join(lines).rstrip() + "\n"


def build_payload(
    *,
    city_trust_json: Path = CITY_TRUST_JSON,
    preview_gate_csv: Path = PREVIEW_GATE_CSV,
    today_desk_json: Path = TODAY_DESK_JSON,
    all_city_no_probe_json: Path = ALL_CITY_NO_PROBE_JSON,
    daily_shortlist_json: Path = DAILY_SHORTLIST_JSON,
    promotion_audit_json: Path = PROMOTION_AUDIT_JSON,
    topology_watchdog_json: Path = TOPOLOGY_WATCHDOG_JSON,
    source_thermal_csv: Path = SOURCE_THERMAL_CSV,
) -> dict[str, Any]:
    city_payload = read_json(city_trust_json, {})
    scanner_payload = read_json(all_city_no_probe_json, {})
    topology_payload = read_json(topology_watchdog_json, {})
    audit_payload = read_json(promotion_audit_json, {})
    source_thermal_rows = read_csv_rows(source_thermal_csv)
    source_quote_coverage = quote_scan_coverage(source_thermal_rows)
    topology = topology_status(
        topology_payload if isinstance(topology_payload, Mapping) else {},
        source_thermal_rows=source_thermal_rows,
    )
    scanner = scanner_state(all_city_no_probe_json, scanner_payload if isinstance(scanner_payload, Mapping) else {})
    rows = build_rows(
        city_rows=city_rows_with_source_scan(rows_from(city_payload), source_thermal_rows),
        preview_rows=read_csv_rows(preview_gate_csv),
        scanner_rows=rows_from(scanner_payload),
        desk_rows=rows_from(read_json(today_desk_json, {})),
        shortlist_rows_source=shortlist_rows(read_json(daily_shortlist_json, {})),
        queue_rows=rows_from(audit_payload.get("live_candidate_queue") if isinstance(audit_payload, Mapping) else []),
        topology=topology,
        scanner=scanner,
    )
    return {
        "schema_version": 1,
        "generated_at_utc": now_utc(),
        "mode": "analysis_only_no_live_changes",
        "source_paths": {
            "city_trust": str(city_trust_json),
            "preview_gate": str(preview_gate_csv),
            "today_strategy_desk": str(today_desk_json),
            "all_city_no_probe_scanner": str(all_city_no_probe_json),
            "daily_shortlist": str(daily_shortlist_json),
            "promotion_matrix_live_gate_audit": str(promotion_audit_json),
            "topology_watchdog": str(topology_watchdog_json),
            "source_thermal_movement_audit": str(source_thermal_csv),
        },
        "summary": {
            **summarize(rows, topology=topology, scanner=scanner),
            "source_quote_scan_rows": source_quote_coverage["rows"],
            "source_quote_scan_covered_cities": source_quote_coverage["covered_cities"],
            "source_quote_scan_covered_icaos": source_quote_coverage["covered_icaos"],
        },
        "rows": rows,
    }


def run_no_candidate_feed_watchdog(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    **kwargs: Any,
) -> dict[str, Any]:
    payload = build_payload(**kwargs)
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_no_candidate_feed_watchdog()
    summary = payload.get("summary") or {}
    print(
        "no_candidate_feed_watchdog "
        f"cities={summary.get('cities')} ready={summary.get('ready_to_trade')} "
        f"topology={summary.get('topology_status')} scanner={summary.get('scanner_status')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
