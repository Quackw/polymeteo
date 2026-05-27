#!/usr/bin/env python3
from __future__ import annotations

"""Build an A-class upgrade program for all city bases.

The runner is read-only. It refreshes local city health reports, joins the
current source RCA/proof artifacts, and emits one queue that explains what each
city needs before it can be treated as A-class for its intended role.
"""

import argparse
import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from project_paths import BASE_DIR, DATA_DIR  # noqa: E402
from scripts.run_city_health_repair_audit import build_outputs as build_health_outputs  # noqa: E402
from scripts.run_source_closeout_rca_batch import build_outputs as build_source_rca_outputs  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
HEALTH_CSV = ANALYSIS_DIR / "city_health_matrix.csv"
BOARD_CSV = ANALYSIS_DIR / "city_status_board.csv"
SOURCE_RCA_CSV = ANALYSIS_DIR / "source_closeout_rca_batch.csv"
EXTERNAL_PROOF_CSV = ANALYSIS_DIR / "hard_source_external_proof.csv"

OUTPUT_CSV = ANALYSIS_DIR / "city_a_class_program.csv"
OUTPUT_JSON = ANALYSIS_DIR / "city_a_class_program.json"
OUTPUT_MD = ANALYSIS_DIR / "city_a_class_program.md"

PROGRAM_FIELDS = [
    "program_priority",
    "program_lane",
    "rating",
    "target_rating",
    "icao",
    "city",
    "health_status",
    "city_lane",
    "repair_track",
    "a_class_blocker",
    "missing_gates",
    "forward_snapshot_days",
    "remaining_forward_days",
    "source_rca_verdict",
    "external_proof_verdict",
    "next_command",
    "operator_decision",
    "notes",
]

PROMOTION_ORDER = {"KLAX": 0, "KSEA": 1, "KLGA": 2, "RKPK": 3, "HKO": 4}
SOURCE_ORDER = {"ZUUU": 0, "RCSS": 1, "RKSI": 2, "ZGSZ": 3}
WEAK_EDGE_ORDER = {"KATL": 0, "KHOU": 1, "KMIA": 2, "KORD": 3, "ZUUU": 4, "KAUS": 5, "KDAL": 6, "LIMC": 7, "NZWN": 8}

PROGRAM_PRIORITY = {
    "SOURCE_TO_C": 0,
    "B_TO_A_NOW": 1,
    "FORWARD_TO_B": 2,
    "EDGE_TO_B": 3,
    "SUPPORT_DECISION": 4,
    "A_STABILIZE": 5,
    "INVESTIGATE": 9,
}

SNAPSHOT_REQUIRED_REPORTS = [HEALTH_CSV, BOARD_CSV, SOURCE_RCA_CSV, EXTERNAL_PROOF_CSV]
DATA_SENTINELS = [
    DATA_DIR / "source_closeout_audit.jsonl",
    DATA_DIR / "dry_run_signal_audit.jsonl",
    DATA_DIR / "backtest_snapshots",
]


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


def path_has_content(path: Path) -> bool:
    if path.is_dir():
        try:
            return any(path.iterdir())
        except OSError:
            return False
    return path.exists() and path.stat().st_size > 0


def should_use_snapshot_mode() -> bool:
    """Protect detached city worktrees from refreshing against an empty data dir."""

    reports_ready = all(path_has_content(path) for path in SNAPSHOT_REQUIRED_REPORTS)
    data_ready = any(path_has_content(path) for path in DATA_SENTINELS)
    return reports_ready and not data_ready


def by_icao(rows: Sequence[Mapping[str, Any]]) -> dict[str, Mapping[str, Any]]:
    return {str(row.get("icao") or "").upper(): row for row in rows if row.get("icao")}


def as_int(value: Any) -> int:
    try:
        return int(float(value or 0))
    except (TypeError, ValueError):
        return 0


def rating_for(health: Mapping[str, Any], board: Mapping[str, Any] | None = None) -> str:
    lane = str((board or {}).get("lane") or health.get("lane") or "")
    health_status = str(health.get("health_status") or "")
    if health_status == "red" or lane == "closeout_blocked":
        return "D"
    if lane == "trade_ready" and health_status == "green":
        return "A"
    if lane == "promotion_review":
        return "B"
    if lane == "support_only":
        return "S"
    if lane == "weak_edge":
        return "C"
    return "C" if health_status == "yellow" else "D"


def program_lane_for(health: Mapping[str, Any], board: Mapping[str, Any] | None = None) -> str:
    lane = str((board or {}).get("lane") or health.get("lane") or "")
    health_status = str(health.get("health_status") or "")
    remaining = as_int((board or {}).get("remaining_forward_days") or health.get("remaining_forward_days"))
    if health_status == "red" or lane == "closeout_blocked":
        return "SOURCE_TO_C"
    if lane == "promotion_review":
        return "B_TO_A_NOW"
    if lane == "weak_edge" and remaining > 0:
        return "FORWARD_TO_B"
    if lane == "weak_edge":
        return "EDGE_TO_B"
    if lane == "support_only":
        return "SUPPORT_DECISION"
    if lane == "trade_ready":
        return "A_STABILIZE"
    return "INVESTIGATE"


def target_rating_for(program_lane: str) -> str:
    if program_lane == "A_STABILIZE":
        return "A"
    if program_lane == "SUPPORT_DECISION":
        return "A_SUPPORT_OR_PROMOTION_TRACK"
    if program_lane == "SOURCE_TO_C":
        return "C_AFTER_SOURCE_PROOF"
    if program_lane == "B_TO_A_NOW":
        return "A_AFTER_MANUAL_REVIEW"
    if program_lane in {"FORWARD_TO_B", "EDGE_TO_B"}:
        return "B_AFTER_EVIDENCE"
    return "NEEDS_TRIAGE"


def blocker_for(health: Mapping[str, Any], board: Mapping[str, Any] | None, source_rca: Mapping[str, Any] | None) -> str:
    lane = str((board or {}).get("lane") or health.get("lane") or "")
    missing = set(str(health.get("missing_gates") or "").split("|")) if health.get("missing_gates") else set()
    if lane == "closeout_blocked":
        verdict = str((source_rca or {}).get("verdict") or "hard_source_block")
        return f"source_closeout_proof:{verdict}"
    if lane == "promotion_review":
        return "manual_liquidity_promotion_review"
    if "forward_snapshots_ok" in missing:
        return "forward_snapshot_floor"
    if lane == "weak_edge":
        return "strategy_edge_review"
    if lane == "support_only":
        return "product_risk_decision"
    if lane == "trade_ready":
        return "stabilize_no_risk_expansion"
    return "unknown_city_health_gap"


def command_for(icao: str, program_lane: str) -> str:
    if program_lane == "SOURCE_TO_C":
        if icao == "RCSS":
            return "python3 scripts/probe_taipei_cwa_historyapi_connector.py --fetch"
        if icao == "RKSI":
            return "python3 scripts/build_seoul_rounding_drilldown.py"
        if icao == "ZGSZ":
            return "python3 scripts/run_source_closeout_rca_batch.py"
        return "python3 scripts/run_source_closeout_rca_batch.py"
    if program_lane == "B_TO_A_NOW":
        return "python3 scripts/build_city_promotion_review.py"
    if program_lane == "FORWARD_TO_B":
        return f"python3 scripts/capture_thin_base_forward_snapshots.py --city {icao}"
    if program_lane == "EDGE_TO_B":
        return "python3 scripts/build_city_promotion_review.py"
    if program_lane == "SUPPORT_DECISION":
        return "manual product/risk decision: support-only, promotion-track, or archive-only"
    if program_lane == "A_STABILIZE":
        return "python3 scripts/run_city_health_repair_audit.py --no-refresh"
    return "python3 scripts/run_city_a_class_program.py --no-refresh"


def operator_decision_for(program_lane: str, icao: str) -> str:
    if program_lane == "SOURCE_TO_C":
        if icao == "RCSS":
            return "Fetch CWA 46692 archived values for the CWA subset and rendered WU finality proof for the remaining WU/RCSS subset."
        if icao == "RKSI":
            return "Prove WU/alternate station mapping for the mixed one-degree Seoul gap, or keep hard blocked."
        if icao == "ZGSZ":
            return "Prove a Shenzhen Bao'an WU endpoint; Lau Fau Shan identity is not acceptable."
        return "Resolve source closeout proof before strategy review."
    if program_lane == "B_TO_A_NOW":
        return "Choose promote_micro_live, keep_shadow, or block_source/block_edge."
    if program_lane == "FORWARD_TO_B":
        return "Collect the remaining forward days, then re-run edge review."
    if program_lane == "EDGE_TO_B":
        return "Retire negative regimes; keep only guarded candidates with positive closed evidence."
    if program_lane == "SUPPORT_DECISION":
        return "Do not call it unfinished: decide support-only vs promotion track."
    if program_lane == "A_STABILIZE":
        return "Keep current micro-live limits; no risk expansion from this runner."
    return "Investigate missing health contract fields."


def queue_sort_key(row: Mapping[str, Any]) -> tuple[int, int, str]:
    program_lane = str(row.get("program_lane") or "")
    icao = str(row.get("icao") or "")
    if program_lane == "B_TO_A_NOW":
        local_order = PROMOTION_ORDER.get(icao, 99)
    elif program_lane == "SOURCE_TO_C":
        local_order = SOURCE_ORDER.get(icao, 99)
    elif program_lane in {"FORWARD_TO_B", "EDGE_TO_B"}:
        local_order = WEAK_EDGE_ORDER.get(icao, 99)
    else:
        local_order = 99
    return (PROGRAM_PRIORITY.get(program_lane, 9), local_order, icao)


def build_program_rows(
    *,
    health_rows: Sequence[Mapping[str, Any]],
    board_rows: Sequence[Mapping[str, Any]],
    source_rca_rows: Sequence[Mapping[str, Any]],
    external_proof_rows: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    board_by = by_icao(board_rows)
    rca_by = by_icao(source_rca_rows)
    proof_by = by_icao(external_proof_rows)
    rows: list[dict[str, Any]] = []
    for health in health_rows:
        icao = str(health.get("icao") or "").upper()
        board = board_by.get(icao, {})
        source_rca = rca_by.get(icao, {})
        external_proof = proof_by.get(icao, {})
        program_lane = program_lane_for(health, board)
        rating = rating_for(health, board)
        rows.append(
            {
                "program_priority": PROGRAM_PRIORITY.get(program_lane, 9),
                "program_lane": program_lane,
                "rating": rating,
                "target_rating": target_rating_for(program_lane),
                "icao": icao,
                "city": health.get("city") or board.get("city") or icao,
                "health_status": health.get("health_status") or "",
                "city_lane": board.get("lane") or health.get("lane") or "",
                "repair_track": health.get("repair_track") or "",
                "a_class_blocker": blocker_for(health, board, source_rca),
                "missing_gates": health.get("missing_gates") or "",
                "forward_snapshot_days": board.get("forward_snapshot_days") or "",
                "remaining_forward_days": board.get("remaining_forward_days") or "",
                "source_rca_verdict": source_rca.get("verdict") or "",
                "external_proof_verdict": external_proof.get("proof_verdict") or "",
                "next_command": command_for(icao, program_lane),
                "operator_decision": operator_decision_for(program_lane, icao),
                "notes": health.get("next_action") or board.get("next_action") or "",
            }
        )
    return sorted(rows, key=queue_sort_key)


def render_report(rows: Sequence[Mapping[str, Any]], *, generated_at: str, summary: Mapping[str, Any]) -> str:
    lines = [
        "# City A-Class Program",
        "",
        f"- Generated: `{generated_at}`.",
        "- Scope: read-only runner; no runtime flags, alert allowlists, sizing, or trade gates changed.",
        f"- Ratings: `{summary.get('rating_counts')}`.",
        f"- Program lanes: `{summary.get('program_lane_counts')}`.",
        "",
        "## A-Class Contract",
        "",
        "A trade city must have clean config/source passport, enough history and market history, closeout proof, forward snapshots, shadow journal, readiness passport, reviewed edge, reviewed liquidity, and correct trade gate.",
        "Support-only cities can be A-class only for support if that product/risk decision is explicit.",
        "",
        "## Execution Queue",
        "",
        "| Lane | Rating | ICAO | City | Blocker | Next command | Operator decision |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            f"| `{row.get('program_lane')}` | `{row.get('rating')} -> {row.get('target_rating')}` | "
            f"`{row.get('icao')}` | {row.get('city')} | `{row.get('a_class_blocker')}` | "
            f"`{row.get('next_command')}` | {row.get('operator_decision')} |"
        )
    lines.extend(
        [
            "",
            "## Fastest Path",
            "",
            "1. Source blocks first: RCSS, RKSI, ZGSZ stay out of promotion until proof changes.",
            "2. Promotion candidates next: KLAX, KSEA, KLGA, RKPK, HKO need manual liquidity/edge decision.",
            "3. Forward-floor weak edge: finish remaining forward days, then re-run review.",
            "4. Support-only: make explicit product/risk decisions instead of treating them as broken.",
            "5. Trade-ready: stabilize only; no risk expansion from this program.",
        ]
    )
    return "\n".join(lines) + "\n"


def build_outputs(*, refresh: bool = True, refresh_rca: bool = True) -> dict[str, Any]:
    snapshot_mode = refresh and should_use_snapshot_mode()
    if refresh_rca and not snapshot_mode:
        build_source_rca_outputs()
    if refresh and not snapshot_mode:
        build_health_outputs(refresh=True)
    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    rows = build_program_rows(
        health_rows=read_csv(HEALTH_CSV),
        board_rows=read_csv(BOARD_CSV),
        source_rca_rows=read_csv(SOURCE_RCA_CSV),
        external_proof_rows=read_csv(EXTERNAL_PROOF_CSV),
    )
    summary = {
        "rows": len(rows),
        "rating_counts": dict(sorted(Counter(str(row.get("rating")) for row in rows).items())),
        "program_lane_counts": dict(sorted(Counter(str(row.get("program_lane")) for row in rows).items())),
        "source_blocked_icaos": [row["icao"] for row in rows if row.get("program_lane") == "SOURCE_TO_C"],
        "promotion_review_icaos": [row["icao"] for row in rows if row.get("program_lane") == "B_TO_A_NOW"],
        "forward_repair_icaos": [row["icao"] for row in rows if row.get("program_lane") == "FORWARD_TO_B"],
        "edge_review_icaos": [row["icao"] for row in rows if row.get("program_lane") == "EDGE_TO_B"],
        "support_decision_icaos": [row["icao"] for row in rows if row.get("program_lane") == "SUPPORT_DECISION"],
        "a_stabilize_icaos": [row["icao"] for row in rows if row.get("program_lane") == "A_STABILIZE"],
    }
    payload = {
        "generated_at_utc": generated_at,
        "mode": "read_only_city_a_class_program",
        "schema_version": 1,
        "refresh_mode": "snapshot_existing_reports" if snapshot_mode else "refreshed_upstream_reports" if refresh else "no_refresh",
        "source_paths": {
            "health_matrix": str(HEALTH_CSV),
            "city_status_board": str(BOARD_CSV),
            "source_closeout_rca_batch": str(SOURCE_RCA_CSV),
            "hard_source_external_proof": str(EXTERNAL_PROOF_CSV),
        },
        "summary": summary,
        "rows": rows,
    }
    write_csv(OUTPUT_CSV, rows, PROGRAM_FIELDS)
    write_json(OUTPUT_JSON, payload)
    OUTPUT_MD.write_text(render_report(rows, generated_at=generated_at, summary=summary), encoding="utf-8")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Build the city A-class upgrade program.")
    parser.add_argument("--no-refresh", action="store_true", help="Use existing upstream city reports.")
    parser.add_argument("--no-refresh-rca", action="store_true", help="Use existing source RCA batch.")
    parser.add_argument("--json", action="store_true", help="Print JSON summary.")
    args = parser.parse_args()
    payload = build_outputs(refresh=not args.no_refresh, refresh_rca=not args.no_refresh_rca)
    if args.json:
        print(json.dumps(payload["summary"], ensure_ascii=False, sort_keys=True))
    else:
        summary = payload["summary"]
        print(
            "city_a_class_program "
            f"mode={payload['refresh_mode']} "
            f"ratings={summary['rating_counts']} "
            f"lanes={summary['program_lane_counts']} "
            f"source_blocked={summary['source_blocked_icaos']} "
            f"report={OUTPUT_MD}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
