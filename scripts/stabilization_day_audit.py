#!/usr/bin/env python3
"""Build the 24-May stabilization release audit.

Read-only.  This consolidates the source, topology, quote, corridor, and paper
coverage reports into one operator table: live-ready / shadow / degraded /
blocked.  It is intentionally stricter about transport/mechanics than about
strategy promotion: a city can be mechanically healthy and still remain shadow.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
SOURCE_JSON = ANALYSIS_DIR / "source_response_integrity_audit.json"
THERMAL_JSON = ANALYSIS_DIR / "source_thermal_movement_audit.json"
TOPOLOGY_JSON = ANALYSIS_DIR / "polymarket_weather_topology_watchdog.json"
QUOTE_JSON = ANALYSIS_DIR / "thermal_core_quote_enricher.json"
CORRIDOR_JSON = ANALYSIS_DIR / "thermal_core_live_corridor.json"
PAPER_JSON = ANALYSIS_DIR / "thermal_core_paper_order_simulator.json"
AUTO_BOT_JSON = ANALYSIS_DIR / "polymeteo_2_0_auto_bot.json"

OUTPUT_JSON = ANALYSIS_DIR / "stabilization_day_audit.json"
OUTPUT_MD = ANALYSIS_DIR / "stabilization_day_audit.md"
OUTPUT_CSV = ANALYSIS_DIR / "stabilization_day_audit.csv"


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


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, audit_rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "status",
        "icao",
        "city",
        "source_status",
        "source_issues",
        "actual_bucket",
        "actual_bucket_scanned",
        "candidate_labels",
        "live_pass_rows",
        "shadow_rows",
        "quote_rows",
        "token_quote_rows",
        "market_units",
        "paper_coverage",
        "next_action",
        "reasons",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in audit_rows:
            writer.writerow(dict(row))


def icao_of(row: Mapping[str, Any]) -> str:
    return str(row.get("icao") or "").upper()


def split_flags(value: Any) -> set[str]:
    if isinstance(value, list):
        return {str(item) for item in value if str(item)}
    return {item for item in str(value or "").split("|") if item}


def first_text(*values: Any) -> str:
    for value in values:
        text = str(value or "").strip()
        if text:
            return text
    return ""


def grouped_by_icao(report_rows: Sequence[Mapping[str, Any]]) -> dict[str, list[Mapping[str, Any]]]:
    grouped: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in report_rows:
        icao = icao_of(row)
        if icao:
            grouped[icao].append(row)
    return grouped


def summarize_city(
    *,
    icao: str,
    source: Mapping[str, Any] | None,
    thermal_rows: Sequence[Mapping[str, Any]],
    topology_rows: Sequence[Mapping[str, Any]],
    quote_rows: Sequence[Mapping[str, Any]],
    corridor_rows: Sequence[Mapping[str, Any]],
    paper_rows: Sequence[Mapping[str, Any]],
    paper_missing_icaos: set[str],
) -> dict[str, Any]:
    source = source or {}
    source_issues = split_flags(source.get("issues"))
    quote_statuses = {str(row.get("quote_status") or "") for row in quote_rows if row.get("quote_status")}
    token_statuses = {str(row.get("token_bridge_status") or "") for row in quote_rows if row.get("token_bridge_status")}
    market_units = {
        str(row.get("market_unit") or row.get("bucket_unit") or "").upper()
        for row in [*quote_rows, *corridor_rows]
        if str(row.get("market_unit") or row.get("bucket_unit") or "").strip()
    }
    candidate_labels = sorted(
        {
            str(row.get("thermal_core_label") or "")
            for row in [*quote_rows, *corridor_rows]
            if str(row.get("thermal_core_label") or "")
        }
    )
    live_pass_rows = [
        row for row in corridor_rows if str(row.get("thermal_core_corridor_decision") or "") == "pass_live_corridor"
    ]
    shadow_rows = [
        row for row in corridor_rows if str(row.get("thermal_core_corridor_decision") or "") == "pass_shadow_corridor"
    ]
    actual_bucket_scanned = source.get("actual_bucket_scanned")
    actual_bucket = source.get("actual_bucket")
    quote_scan_present = bool(str(source.get("scanned_strikes") or "").strip())
    canonical_date = str(source.get("canonical_date") or "").strip()
    current_topology_rows = [
        row for row in topology_rows if not canonical_date or str(row.get("local_date") or "") == canonical_date
    ]
    if not current_topology_rows:
        current_topology_rows = list(topology_rows)
    open_child_count = max(
        [
            int(row.get("open_child_market_count") or 0)
            for row in current_topology_rows
            if str(row.get("open_child_market_count") or "0").isdigit()
        ]
        or [0]
    )

    blockers: list[str] = []
    degraded: list[str] = []
    reasons: list[str] = []

    if icao in paper_missing_icaos:
        blockers.append("missing_paper_city_coverage")
    if "runtime_snapshot_stale" in source_issues:
        blockers.append("runtime_stale")
    if "actual_bucket_not_scanned" in source_issues:
        blockers.append("actual_bucket_not_scanned")
    if not quote_rows and open_child_count == 0 and not quote_scan_present:
        blockers.append("no_quote_or_open_child_market_coverage")
    if icao.startswith("K") and market_units and market_units != {"F"}:
        blockers.append(f"us_unit_mismatch:{','.join(sorted(market_units))}")
    if "missing_market_topology" in source_issues:
        blockers.append("missing_market_topology")

    if str(source.get("status") or "") == "critical":
        degraded.append("source_audit_critical")
    if "actual_bucket_missing" in source_issues:
        degraded.append("actual_bucket_missing")
    if "source_conflict" in source_issues:
        degraded.append("source_conflict")
    if "nowcast_conflict_advisory" in source_issues:
        reasons.append("nowcast_conflict_advisory")
    if "forecast_above_daymax_post_peak_edge" in source_issues:
        reasons.append("forecast_above_daymax_post_peak_edge")
    if "closeout_mode_active" in source_issues:
        reasons.append("closeout_mode_active")
    if any(item.startswith("weak_source_grade") for item in source_issues):
        degraded.append("weak_source_grade")
    if "preview_blocked" in source_issues:
        reasons.append("preview_blocked")
    if "medium_source_grade_C" in source_issues:
        reasons.append("medium_source_grade_C")
    if "medium_source_grade_C_advisory" in source_issues:
        reasons.append("medium_source_grade_C_advisory")

    if live_pass_rows and not blockers and not degraded:
        status = "live-ready"
        next_action = "auto-bot may act only through existing live corridor safeguards"
    elif blockers:
        status = "blocked"
        next_action = "fix mechanics before any promotion"
    elif degraded:
        status = "degraded"
        next_action = "keep shadow-only until source/actual-bucket flapping is resolved"
    else:
        status = "shadow"
        next_action = "mechanically covered; collect class proof or wait for clean live corridor"

    city = first_text(
        source.get("city"),
        *(row.get("city") for row in [*thermal_rows, *quote_rows, *corridor_rows, *paper_rows]),
        icao,
    )
    return {
        "status": status,
        "icao": icao,
        "city": city,
        "source_status": source.get("status"),
        "source_issues": "|".join(sorted(source_issues)),
        "actual_bucket": actual_bucket,
        "actual_bucket_scanned": actual_bucket_scanned,
        "candidate_labels": "|".join(candidate_labels),
        "live_pass_rows": len(live_pass_rows),
        "shadow_rows": len(shadow_rows),
        "quote_rows": len(quote_rows),
        "token_quote_rows": sum(
            1
            for row in quote_rows
            if str(row.get("token_bridge_status") or "") in {"quote_tokens_present", "tokens_present"}
        ),
        "market_units": "|".join(sorted(market_units)),
        "paper_coverage": "missing" if icao in paper_missing_icaos else "covered",
        "next_action": next_action,
        "reasons": "|".join([*blockers, *degraded, *reasons]),
        "quote_statuses": "|".join(sorted(quote_statuses)),
    }


def build_payload(
    *,
    source_json: Path = SOURCE_JSON,
    thermal_json: Path = THERMAL_JSON,
    topology_json: Path = TOPOLOGY_JSON,
    quote_json: Path = QUOTE_JSON,
    corridor_json: Path = CORRIDOR_JSON,
    paper_json: Path = PAPER_JSON,
    auto_bot_json: Path = AUTO_BOT_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    source = read_json(source_json, {})
    thermal = read_json(thermal_json, {})
    topology = read_json(topology_json, {})
    quote = read_json(quote_json, {})
    corridor = read_json(corridor_json, {})
    paper = read_json(paper_json, {})
    auto_bot = read_json(auto_bot_json, {})

    source_by_icao = {icao_of(row): row for row in rows(source) if icao_of(row)}
    thermal_by_icao = grouped_by_icao(rows(thermal))
    topology_by_icao = grouped_by_icao(rows(topology))
    quote_by_icao = grouped_by_icao(rows(quote))
    corridor_by_icao = grouped_by_icao(rows(corridor))
    paper_by_icao = grouped_by_icao(rows(paper))
    paper_summary = paper.get("summary") if isinstance(paper.get("summary"), Mapping) else {}
    paper_missing_icaos = {str(item).upper() for item in (paper_summary.get("missing_icaos") or [])}

    all_icaos = sorted(
        {
            *source_by_icao.keys(),
            *thermal_by_icao.keys(),
            *topology_by_icao.keys(),
            *quote_by_icao.keys(),
            *corridor_by_icao.keys(),
            *paper_by_icao.keys(),
        }
    )
    audit_rows = [
        summarize_city(
            icao=icao,
            source=source_by_icao.get(icao),
            thermal_rows=thermal_by_icao.get(icao, []),
            topology_rows=topology_by_icao.get(icao, []),
            quote_rows=quote_by_icao.get(icao, []),
            corridor_rows=corridor_by_icao.get(icao, []),
            paper_rows=paper_by_icao.get(icao, []),
            paper_missing_icaos=paper_missing_icaos,
        )
        for icao in all_icaos
    ]

    status_counts = Counter(str(row.get("status")) for row in audit_rows)
    us_unit_mismatches = [row for row in audit_rows if "us_unit_mismatch" in str(row.get("reasons") or "")]
    source_summary = source.get("summary") if isinstance(source.get("summary"), Mapping) else {}
    corridor_summary = corridor.get("summary") if isinstance(corridor.get("summary"), Mapping) else {}
    auto_summary = auto_bot.get("summary") if isinstance(auto_bot.get("summary"), Mapping) else {}
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "stabilization_day_audit",
        "read_only": True,
        "source_paths": {
            "source_response_integrity_audit": str(source_json),
            "source_thermal_movement_audit": str(thermal_json),
            "polymarket_weather_topology_watchdog": str(topology_json),
            "thermal_core_quote_enricher": str(quote_json),
            "thermal_core_live_corridor": str(corridor_json),
            "thermal_core_paper_order_simulator": str(paper_json),
            "polymeteo_2_0_auto_bot": str(auto_bot_json),
        },
        "summary": {
            "cities": len(audit_rows),
            "status_counts": dict(status_counts),
            "runtime_age_min": source_summary.get("runtime_age_min"),
            "runtime_cycle_status": source_summary.get("runtime_cycle_status"),
            "actual_bucket_not_scanned": source_summary.get("actual_bucket_not_scanned"),
            "source_status_counts": source_summary.get("status_counts"),
            "paper_runtime_city_count": paper_summary.get("runtime_city_count"),
            "paper_covered_city_count": paper_summary.get("covered_city_count"),
            "paper_missing_icaos": sorted(paper_missing_icaos),
            "pass_live_corridor": corridor_summary.get("pass_live_corridor"),
            "pass_shadow_corridor": corridor_summary.get("pass_shadow_corridor"),
            "auto_bot_selected": auto_summary.get("selected"),
            "auto_bot_live_orders": auto_summary.get("live_orders"),
            "us_unit_mismatch_count": len(us_unit_mismatches),
            "problem_cities": [
                {"icao": row.get("icao"), "city": row.get("city"), "status": row.get("status"), "reasons": row.get("reasons")}
                for row in audit_rows
                if row.get("status") in {"blocked", "degraded"}
            ],
        },
        "rows": audit_rows,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Stabilization Day Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only release-day checklist for source/runtime/topology/quote/corridor coverage.",
        "",
        "## Summary",
        "",
        f"- Cities: **{summary.get('cities')}**",
        f"- Status counts: `{summary.get('status_counts')}`",
        f"- Runtime: **{summary.get('runtime_age_min')} min** / `{summary.get('runtime_cycle_status')}`",
        f"- Actual bucket not scanned: **{summary.get('actual_bucket_not_scanned')}**",
        f"- Paper coverage: **{summary.get('paper_covered_city_count')}/{summary.get('paper_runtime_city_count')}**; missing `{summary.get('paper_missing_icaos')}`",
        f"- US unit mismatches: **{summary.get('us_unit_mismatch_count')}**",
        f"- Live corridor pass: **{summary.get('pass_live_corridor')}**; shadow pass: **{summary.get('pass_shadow_corridor')}**",
        f"- Auto-bot selected/live orders: **{summary.get('auto_bot_selected')} / {summary.get('auto_bot_live_orders')}**",
        "",
        "## City Status",
        "",
        "| Status | City | Actual bucket | Labels | Live | Shadow | Quotes | Units | Paper | Reasons | Next action |",
        "|---|---|---:|---|---:|---:|---:|---|---|---|---|",
    ]
    rank = {"blocked": 0, "degraded": 1, "live-ready": 2, "shadow": 3}
    for row in sorted(payload.get("rows") or [], key=lambda item: (rank.get(str(item.get("status")), 9), str(item.get("icao")))):
        lines.append(
            f"| `{row.get('status')}` | {row.get('city')} `{row.get('icao')}` | "
            f"{row.get('actual_bucket') or ''} | {row.get('candidate_labels') or ''} | "
            f"{row.get('live_pass_rows')} | {row.get('shadow_rows')} | {row.get('quote_rows')} | "
            f"{row.get('market_units') or ''} | {row.get('paper_coverage')} | "
            f"{row.get('reasons') or ''} | {row.get('next_action') or ''} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def run_stabilization_day_audit(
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
    payload = run_stabilization_day_audit()
    summary = payload["summary"]
    print(
        "stabilization_day_audit "
        f"cities={summary.get('cities')} "
        f"status_counts={summary.get('status_counts')} "
        f"actual_bucket_not_scanned={summary.get('actual_bucket_not_scanned')} "
        f"us_unit_mismatch={summary.get('us_unit_mismatch_count')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
