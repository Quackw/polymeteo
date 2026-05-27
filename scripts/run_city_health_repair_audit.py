#!/usr/bin/env python3
from __future__ import annotations

"""Build a canonical health matrix and repair plan for all city bases.

The report is read-only. It refreshes existing city audits, joins their outputs,
and turns the result into a gate-by-gate repair program. It does not change
runtime config, alert allowlists, execution flags, or strategy thresholds.
"""

import argparse
import csv
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from forecast.source_passports import source_passport_for_station  # noqa: E402
from project_paths import BASE_DIR  # noqa: E402
from scripts.build_city_status_board import build_outputs as build_city_status_board_outputs  # noqa: E402
from scripts.source_response_integrity_audit import run_source_response_integrity_audit  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
BOARD_CSV = ANALYSIS_DIR / "city_status_board.csv"
TRADE_AUDIT_CSV = ANALYSIS_DIR / "city_trade_base_audit.csv"
PROMOTION_CSV = ANALYSIS_DIR / "city_promotion_review.csv"
SOURCE_INTEGRITY_CSV = ANALYSIS_DIR / "source_response_integrity_audit.csv"

OUTPUT_JSON = ANALYSIS_DIR / "city_health_matrix.json"
OUTPUT_CSV = ANALYSIS_DIR / "city_health_matrix.csv"
OUTPUT_MD = ANALYSIS_DIR / "city_health_matrix.md"
REPAIR_PLAN_MD = ANALYSIS_DIR / "city_health_repair_plan.md"

GATES = [
    "config_ok",
    "source_passport_ok",
    "history_ok",
    "market_history_ok",
    "closeout_proof_ok",
    "forward_snapshots_ok",
    "shadow_journal_ok",
    "readiness_passport_ok",
    "strategy_edge_reviewed",
    "liquidity_reviewed",
    "trade_gate_correct",
]

CSV_FIELDS = [
    "priority",
    "lane",
    "icao",
    "city",
    "health_status",
    "repair_track",
    *GATES,
    "missing_gates",
    "blockers",
    "next_action",
    "evidence_summary",
]

LANE_PRIORITY = {
    "closeout_blocked": 0,
    "thin_base": 1,
    "promotion_review": 2,
    "weak_edge": 3,
    "trade_ready": 4,
    "support_only": 5,
    "blocked_unknown": 9,
}

CITY_ARTIFACT_SLUGS = {
    "HKO": "hong_kong",
    "KAUS": "austin",
    "KDAL": "dallas",
    "KLAX": "los_angeles",
    "KLGA": "nyc",
    "KSEA": "seattle",
    "LIMC": "milan",
    "NZWN": "wellington",
    "RCSS": "taipei",
    "RKPK": "busan",
    "RKSI": "seoul",
    "ZGSZ": "shenzhen",
}

THIN_BASE_SLUGS = {
    "KATL": "atlanta",
    "KHOU": "houston",
    "KMIA": "miami",
    "KORD": "chicago",
    "ZUUU": "chengdu",
}

SUPPORT_ONLY_SLUGS = {
    "EDDM": "munich",
    "EFHK": "helsinki",
    "EGLC": "london",
    "EHAM": "amsterdam",
    "LFPB": "paris",
    "LTAC": "ankara",
}


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]], fields: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(fields))
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def by_icao(rows: Sequence[Mapping[str, Any]]) -> dict[str, Mapping[str, Any]]:
    return {str(row.get("icao") or "").upper(): row for row in rows if row.get("icao")}


def as_int(value: Any) -> int:
    try:
        return int(float(value or 0))
    except (TypeError, ValueError):
        return 0


def status_bool(value: bool, *, warn: bool = False) -> str:
    if value:
        return "ok"
    return "warn" if warn else "fail"


def path_exists(path: Path) -> bool:
    return path.exists() and path.stat().st_size > 0


def city_slug_for(icao: str, audit: Mapping[str, Any]) -> str:
    return (
        CITY_ARTIFACT_SLUGS.get(icao)
        or THIN_BASE_SLUGS.get(icao)
        or SUPPORT_ONLY_SLUGS.get(icao)
        or str(audit.get("polymarket_city") or "").replace("-", "_")
    )


def artifact_paths_for(icao: str, slug: str) -> dict[str, Path]:
    return {
        "market_history": ANALYSIS_DIR / f"{slug}_market_history_refresh.csv",
        "shadow_journal": ANALYSIS_DIR / f"{slug}_shadow_journal.csv",
        "readiness_passport": (
            ANALYSIS_DIR / "paris_dual_readiness_passport.md"
            if icao == "LFPB"
            else ANALYSIS_DIR / "ankara_unified_readiness_passport.md"
            if icao == "LTAC"
            else ANALYSIS_DIR / f"{slug}_readiness_passport.md"
        ),
    }


def source_passport_status(icao: str) -> str:
    try:
        passport = source_passport_for_station(icao)
    except Exception:
        return "fail"
    actual_sources = getattr(passport, "actual_sources", []) or []
    return "ok" if actual_sources else "fail"


def config_gate(audit: Mapping[str, Any]) -> str:
    critical_issue_tokens = {
        "alert_enabled_but_not_ui_active",
        "shadow_station_has_trade_alerts",
        "missing_polymarket_city",
        "source_url_missing_icao",
        "wu_location_icao_mismatch",
        "missing_hourly_archive",
        "missing_daily_archive",
    }
    issues = set(str(audit.get("issues") or "").split("|")) if audit.get("issues") else set()
    basics = (
        str(audit.get("in_station_config")) == "true"
        and str(audit.get("in_ui_active")) == "true"
        and bool(str(audit.get("polymarket_city") or ""))
        and str(audit.get("source_url_has_icao")) == "true"
        and str(audit.get("wu_location_matches_icao") or "true") != "false"
    )
    return status_bool(basics and not (issues & critical_issue_tokens))


def history_gate(audit: Mapping[str, Any], lane: str) -> str:
    daily_rows = as_int(audit.get("daily_rows"))
    forecast_rows = as_int(audit.get("forecast_error_rows"))
    if lane == "thin_base":
        return "fail" if daily_rows < 30 or forecast_rows < 30 else "warn"
    return status_bool(daily_rows >= 30 and forecast_rows >= 30, warn=True)


def market_history_gate(icao: str, lane: str, artifacts: Mapping[str, Path]) -> str:
    if lane in {"trade_ready", "support_only"}:
        return "ok"
    return status_bool(path_exists(artifacts["market_history"]), warn=(icao in THIN_BASE_SLUGS))


def closeout_gate(lane: str, board: Mapping[str, Any]) -> str:
    status = str(board.get("source_proof_status") or "")
    if lane in {"trade_ready", "support_only"}:
        return "ok"
    if "aligned" in status or status.startswith("hko_aligned"):
        return "ok"
    if "review_required" in status or "source_conflict" in status or lane == "closeout_blocked":
        return "fail"
    if "missing" in status or lane == "thin_base":
        return "fail"
    return "warn"


def forward_gate(lane: str, board: Mapping[str, Any]) -> str:
    days = as_int(board.get("forward_snapshot_days"))
    remaining = as_int(board.get("remaining_forward_days"))
    if lane == "support_only":
        return "ok" if days > 0 else "warn"
    if lane == "trade_ready":
        return status_bool(days >= 7, warn=True)
    return status_bool(days >= 7 and remaining == 0, warn=True)


def shadow_journal_gate(lane: str, artifacts: Mapping[str, Path]) -> str:
    if lane in {"trade_ready", "support_only"}:
        return "ok"
    return status_bool(path_exists(artifacts["shadow_journal"]))


def readiness_passport_gate(artifacts: Mapping[str, Path], lane: str) -> str:
    if lane == "trade_ready":
        return "ok"
    return status_bool(path_exists(artifacts["readiness_passport"]), warn=(lane == "support_only"))


def strategy_gate(lane: str, board: Mapping[str, Any], promo: Mapping[str, Any]) -> str:
    if lane == "trade_ready":
        return "ok"
    if lane == "promotion_review":
        return "ok"
    if lane == "weak_edge":
        return "warn"
    if lane in {"closeout_blocked", "thin_base"}:
        return "fail"
    if lane == "support_only":
        return "ok"
    return "warn"


def liquidity_gate(lane: str, source: Mapping[str, Any]) -> str:
    topology = str(source.get("topology_status") or "")
    open_count = as_int(source.get("open_child_market_count"))
    if lane == "promotion_review":
        return "warn" if topology or open_count else "fail"
    if lane == "trade_ready":
        return "ok" if topology or open_count else "warn"
    if lane == "weak_edge":
        return "warn"
    if lane == "support_only":
        return "ok"
    return "warn" if topology or open_count else "fail"


def trade_gate(lane: str, board: Mapping[str, Any], audit: Mapping[str, Any]) -> str:
    micro = str(board.get("micro_live_status") or "")
    alert_enabled = str(audit.get("trade_alert_enabled") or "")
    if lane == "trade_ready":
        return status_bool(micro == "allowed_by_current_guardrails" and alert_enabled == "true")
    return status_bool(micro == "not_allowed" and alert_enabled == "false" or lane == "promotion_review")


def repair_track_for(lane: str, icao: str, gates: Mapping[str, str]) -> str:
    if lane == "trade_ready":
        return "stabilize_live_base"
    if lane == "promotion_review":
        return "manual_promotion_review"
    if lane == "closeout_blocked":
        return "source_closeout_rca"
    if lane == "thin_base":
        return "thin_base_onboarding_pack"
    if lane == "weak_edge":
        return "edge_quality_review"
    if lane == "support_only":
        return "product_risk_decision"
    return "investigate_unknown_lane"


def next_action_for(
    *,
    lane: str,
    icao: str,
    gates: Mapping[str, str],
    board: Mapping[str, Any],
    promo: Mapping[str, Any],
) -> str:
    failing = [gate for gate, value in gates.items() if value == "fail"]
    warning = [gate for gate, value in gates.items() if value == "warn"]
    if lane == "trade_ready":
        return "Keep live micro guardrails; fix source-integrity warnings before any risk expansion."
    if lane == "promotion_review":
        return "Run manual promotion sheet: source proof, recent misses, liquidity/spread, then decide promote_micro_live or keep_shadow."
    if lane == "closeout_blocked":
        if icao == "RCSS":
            return "Continue Taipei forward snapshots and close the 16 WU-vs-market mismatch RCA before promotion."
        if icao == "RKSI":
            return "Explain Seoul IEM/market closeout gap and document the settlement source before promotion."
        if icao == "ZGSZ":
            return "Resolve Shenzhen WU endpoint identity/source-id conflict before any edge review."
        return "Resolve settlement/source alignment before strategy or liquidity review."
    if lane == "thin_base":
        return "Build onboarding pack: market history refresh, WU/source probe, closeout journal, readiness passport, forward capture."
    if lane == "weak_edge":
        return "Decompose closed NO/YES/avoid outcomes; retire negative regimes and keep only guarded candidates."
    if lane == "support_only":
        return "Make product/risk decision: keep support-only, open promotion track, or mark archive-only."
    return str(board.get("next_action") or promo.get("next_action") or "Investigate lane and missing gates.")


def health_status_for(gates: Mapping[str, str], lane: str) -> str:
    fails = sum(1 for value in gates.values() if value == "fail")
    warns = sum(1 for value in gates.values() if value == "warn")
    if fails:
        return "red"
    if lane in {"promotion_review", "weak_edge", "support_only"} or warns:
        return "yellow"
    return "green"


def build_health_rows(
    *,
    board_rows: Sequence[Mapping[str, Any]],
    audit_rows: Sequence[Mapping[str, Any]],
    promotion_rows: Sequence[Mapping[str, Any]],
    source_rows: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    audit_by = by_icao(audit_rows)
    promo_by = by_icao(promotion_rows)
    source_by = by_icao(source_rows)
    rows: list[dict[str, Any]] = []
    for board in board_rows:
        icao = str(board.get("icao") or "").upper()
        lane = str(board.get("lane") or "blocked_unknown")
        audit = audit_by.get(icao, {})
        promo = promo_by.get(icao, {})
        source = source_by.get(icao, {})
        slug = city_slug_for(icao, audit)
        artifacts = artifact_paths_for(icao, slug)
        gates = {
            "config_ok": config_gate(audit),
            "source_passport_ok": source_passport_status(icao),
            "history_ok": history_gate(audit, lane),
            "market_history_ok": market_history_gate(icao, lane, artifacts),
            "closeout_proof_ok": closeout_gate(lane, board),
            "forward_snapshots_ok": forward_gate(lane, board),
            "shadow_journal_ok": shadow_journal_gate(lane, artifacts),
            "readiness_passport_ok": readiness_passport_gate(artifacts, lane),
            "strategy_edge_reviewed": strategy_gate(lane, board, promo),
            "liquidity_reviewed": liquidity_gate(lane, source),
            "trade_gate_correct": trade_gate(lane, board, audit),
        }
        missing = [gate for gate, value in gates.items() if value != "ok"]
        blockers = [
            str(board.get("block_reason") or ""),
            str(audit.get("issues") or ""),
            str(source.get("issues") or ""),
        ]
        blockers = [item for item in blockers if item]
        evidence = (
            f"base={board.get('base_status')}; "
            f"forward={board.get('forward_snapshot_days')}/{board.get('remaining_forward_days')}; "
            f"source={board.get('source_proof_status')}; "
            f"integrity={source.get('status') or 'n/a'}"
        )
        rows.append(
            {
                "priority": LANE_PRIORITY.get(lane, 9),
                "lane": lane,
                "icao": icao,
                "city": board.get("city") or audit.get("name") or icao,
                "health_status": health_status_for(gates, lane),
                "repair_track": repair_track_for(lane, icao, gates),
                **gates,
                "missing_gates": "|".join(missing),
                "blockers": " || ".join(blockers),
                "next_action": next_action_for(lane=lane, icao=icao, gates=gates, board=board, promo=promo),
                "evidence_summary": evidence,
            }
        )
    return sorted(rows, key=lambda row: (int(row["priority"]), str(row["health_status"]), str(row["icao"])))


def render_matrix(rows: Sequence[Mapping[str, Any]], *, generated_at: str) -> str:
    counts = Counter(str(row.get("health_status")) for row in rows)
    lanes = Counter(str(row.get("lane")) for row in rows)
    lines = [
        "# City Health Matrix",
        "",
        f"- Generated: `{generated_at}`.",
        "- Scope: read-only city health contract; no runtime flags or alerts changed.",
        f"- Health counts: `{dict(sorted(counts.items()))}`.",
        f"- Lane counts: `{dict(sorted(lanes.items()))}`.",
        "",
        "| Health | Lane | ICAO | City | Missing gates | Next action |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            f"| `{row.get('health_status')}` | `{row.get('lane')}` | `{row.get('icao')}` | "
            f"{row.get('city')} | `{row.get('missing_gates') or '-'}` | {row.get('next_action')} |"
        )
    return "\n".join(lines) + "\n"


def render_repair_plan(rows: Sequence[Mapping[str, Any]], *, generated_at: str) -> str:
    grouped: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[str(row.get("repair_track"))].append(row)
    order = [
        "source_closeout_rca",
        "thin_base_onboarding_pack",
        "manual_promotion_review",
        "edge_quality_review",
        "stabilize_live_base",
        "product_risk_decision",
        "investigate_unknown_lane",
    ]
    lines = [
        "# City Health Repair Plan",
        "",
        f"- Generated: `{generated_at}`.",
        "- Rule: no city promotion without readiness passport, closeout proof, forward floor, non-critical source integrity, usable topology/quotes, and manual `promote_micro_live` decision.",
        "",
        "## Execution Order",
        "",
        "1. Close source/settlement blockers.",
        "2. Build missing thin-base onboarding packs.",
        "3. Review promotion candidates manually.",
        "4. Review weak-edge strategy evidence.",
        "5. Stabilize live bases without widening risk.",
        "6. Make product/risk decisions for support-only cities.",
        "",
    ]
    for track in order:
        items = grouped.get(track) or []
        if not items:
            continue
        title = track.replace("_", " ").title()
        lines.extend([f"## {title}", ""])
        for row in items:
            lines.append(
                f"- `{row.get('icao')}` {row.get('city')}: `{row.get('health_status')}`; "
                f"missing `{row.get('missing_gates') or '-'}`. {row.get('next_action')}"
            )
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def build_outputs(*, refresh: bool = True) -> dict[str, Any]:
    if refresh:
        build_city_status_board_outputs()
        run_source_response_integrity_audit()
    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    board_rows = read_csv(BOARD_CSV)
    audit_rows = read_csv(TRADE_AUDIT_CSV)
    promotion_rows = read_csv(PROMOTION_CSV)
    source_rows = read_csv(SOURCE_INTEGRITY_CSV)
    rows = build_health_rows(
        board_rows=board_rows,
        audit_rows=audit_rows,
        promotion_rows=promotion_rows,
        source_rows=source_rows,
    )
    summary = {
        "rows": len(rows),
        "health_counts": dict(sorted(Counter(str(row.get("health_status")) for row in rows).items())),
        "lane_counts": dict(sorted(Counter(str(row.get("lane")) for row in rows).items())),
        "repair_track_counts": dict(sorted(Counter(str(row.get("repair_track")) for row in rows).items())),
        "red_icaos": [row["icao"] for row in rows if row.get("health_status") == "red"],
        "yellow_icaos": [row["icao"] for row in rows if row.get("health_status") == "yellow"],
        "green_icaos": [row["icao"] for row in rows if row.get("health_status") == "green"],
    }
    payload = {
        "generated_at_utc": generated_at,
        "mode": "read_only_city_health_repair_audit",
        "schema_version": 1,
        "source_paths": {
            "city_status_board": str(BOARD_CSV),
            "city_trade_base_audit": str(TRADE_AUDIT_CSV),
            "city_promotion_review": str(PROMOTION_CSV),
            "source_response_integrity_audit": str(SOURCE_INTEGRITY_CSV),
        },
        "gates": GATES,
        "summary": summary,
        "rows": rows,
    }
    write_json(OUTPUT_JSON, payload)
    write_csv(OUTPUT_CSV, rows, CSV_FIELDS)
    OUTPUT_MD.write_text(render_matrix(rows, generated_at=generated_at), encoding="utf-8")
    REPAIR_PLAN_MD.write_text(render_repair_plan(rows, generated_at=generated_at), encoding="utf-8")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Build city health matrix and repair plan.")
    parser.add_argument("--no-refresh", action="store_true", help="Use existing upstream reports without rebuilding them.")
    parser.add_argument("--json", action="store_true", help="Print generated payload JSON.")
    args = parser.parse_args()
    payload = build_outputs(refresh=not args.no_refresh)
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        summary = payload["summary"]
        print(
            "city_health_repair_audit "
            f"rows={summary['rows']} "
            f"health={json.dumps(summary['health_counts'], ensure_ascii=False, sort_keys=True)} "
            f"tracks={json.dumps(summary['repair_track_counts'], ensure_ascii=False, sort_keys=True)} "
            f"plan={REPAIR_PLAN_MD}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
