#!/usr/bin/env python3
from __future__ import annotations

"""Build the canonical read-only board for city cleanup work.

The board is an orchestration layer over existing reports. It refreshes the
base audit, maturity report, and promotion review first, then normalizes their
outputs into one queue of operator actions. It never changes alerts, execution
flags, station config, or trading permissions.
"""

import argparse
import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Mapping, Sequence

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from project_paths import BASE_DIR
from scripts.build_city_maturity_report import build_outputs_for_maturity
from scripts.build_city_promotion_review import build_outputs as build_promotion_review_outputs


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
MATURITY_JSON = ANALYSIS_DIR / "city_maturity_report.json"
PROMOTION_JSON = ANALYSIS_DIR / "city_promotion_review.json"
TRADE_AUDIT_CSV = ANALYSIS_DIR / "city_trade_base_audit.csv"
OUTPUT_JSON = ANALYSIS_DIR / "city_status_board.json"
OUTPUT_CSV = ANALYSIS_DIR / "city_status_board.csv"
OUTPUT_MD = ANALYSIS_DIR / "city_status_board.md"
EXTERNAL_PROOF_CSV = ANALYSIS_DIR / "hard_source_external_proof.csv"

BOARD_LANE_ORDER = {
    "trade_ready": 0,
    "promotion_review": 1,
    "closeout_blocked": 2,
    "weak_edge": 3,
    "thin_base": 4,
    "support_only": 5,
    "blocked_unknown": 9,
}

CSV_FIELDS = [
    "lane",
    "rank",
    "icao",
    "city",
    "decision",
    "maturity_stage",
    "trade_readiness",
    "base_status",
    "forward_snapshot_days",
    "remaining_forward_days",
    "source_proof_status",
    "forward_status",
    "edge_status",
    "liquidity_status",
    "micro_live_status",
    "block_reason",
    "next_action",
]


def read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    try:
        with path.open("r", encoding="utf-8", newline="") as handle:
            return [dict(row) for row in csv.DictReader(handle)]
    except OSError:
        return []


def normalize_rows_by_icao(rows: Any) -> dict[str, Mapping[str, Any]]:
    if not isinstance(rows, list):
        return {}
    output: dict[str, Mapping[str, Any]] = {}
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        icao = str(row.get("icao") or "").strip().upper()
        if icao:
            output[icao] = row
    return output


def external_proof_by_icao() -> dict[str, Mapping[str, Any]]:
    return {
        str(row.get("icao") or "").strip().upper(): row
        for row in read_csv(EXTERNAL_PROOF_CSV)
        if str(row.get("icao") or "").strip()
    }


def as_int(value: Any) -> int:
    try:
        return int(float(value or 0))
    except (TypeError, ValueError):
        return 0


def board_lane(review: Mapping[str, Any], maturity: Mapping[str, Any]) -> str:
    decision = str(review.get("decision") or "")
    stage = str(maturity.get("maturity_stage") or review.get("maturity_stage") or "")
    readiness = str(maturity.get("trade_readiness") or review.get("trade_readiness") or "")

    if decision == "KEEP_LIVE_BASE" or readiness == "live_micro_allowed_by_current_guardrails":
        return "trade_ready"
    if decision == "PROMOTION_REVIEW":
        return "promotion_review"
    if decision == "BLOCK_CLOSEOUT_REVIEW" or stage == "shadow_closeout_review":
        return "closeout_blocked"
    if decision == "HOLD_WEAK_EDGE":
        return "weak_edge"
    if decision == "BLOCK_SOURCE_PROOF" or stage == "shadow_needs_closeout_proof":
        return "thin_base"
    if decision == "HOLD_SUPPORT_ONLY" or stage == "support_only":
        return "support_only"
    if decision == "HOLD_FORWARD" or stage == "shadow_collecting_forward":
        return "weak_edge"
    return "blocked_unknown"


def forward_status(row: Mapping[str, Any]) -> str:
    remaining = as_int(row.get("remaining_forward_days"))
    days = as_int(row.get("forward_snapshot_days"))
    if remaining > 0:
        return f"needs_{remaining}_more_day(s)"
    if days > 0:
        return f"met:{days}_day(s)"
    return "missing"


def source_status_for(lane: str, audit: Mapping[str, Any]) -> str:
    closeout = str(audit.get("closeout_evidence_status") or "")
    if lane == "thin_base":
        return "missing_closeout_proof"
    if lane == "closeout_blocked":
        return closeout or "source_review_required"
    if closeout and closeout != "not_required_for_current_audit":
        return closeout
    return "not_required_or_support"


def edge_status_for(lane: str, review: Mapping[str, Any]) -> str:
    decision = str(review.get("decision") or "")
    if lane == "trade_ready":
        return "accepted_by_current_guardrails"
    if lane == "promotion_review":
        return "positive_shadow_signal"
    if decision == "HOLD_WEAK_EDGE":
        return "weak_or_insufficient"
    if lane in {"closeout_blocked", "thin_base"}:
        return "not_scored_until_source_ready"
    if lane == "support_only":
        return "not_trade_scored"
    return "unknown"


def liquidity_status_for(lane: str) -> str:
    if lane == "promotion_review":
        return "manual_check_required"
    if lane == "trade_ready":
        return "use_existing_live_limits"
    return "not_ready_for_liquidity_review"


def micro_live_status_for(lane: str) -> str:
    if lane == "trade_ready":
        return "allowed_by_current_guardrails"
    if lane == "promotion_review":
        return "manual_decision_required"
    return "not_allowed"


def block_reason_for(
    lane: str,
    *,
    review: Mapping[str, Any],
    maturity: Mapping[str, Any],
    audit: Mapping[str, Any],
) -> str:
    if lane in {"trade_ready", "promotion_review"}:
        return ""
    reason = str(review.get("reason") or maturity.get("blocking_reason") or audit.get("issues") or "")
    if reason:
        return reason
    return {
        "weak_edge": "forward/source base exists, but strategy edge is not strong enough yet",
        "closeout_blocked": "settlement/source alignment needs review",
        "thin_base": "closeout proof and market-vs-source match-rate are insufficient",
        "support_only": "city is intentionally alert-gated as support-only",
    }.get(lane, "unknown blocker")


def build_board_rows(
    *,
    maturity_payload: Mapping[str, Any],
    promotion_payload: Mapping[str, Any],
    audit_rows: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    maturity_by_icao = normalize_rows_by_icao(maturity_payload.get("rows"))
    review_by_icao = normalize_rows_by_icao(promotion_payload.get("rows"))
    audit_by_icao = normalize_rows_by_icao(list(audit_rows))
    external_by_icao = external_proof_by_icao()
    icaos = sorted(set(maturity_by_icao) | set(review_by_icao) | set(audit_by_icao))
    rows: list[dict[str, Any]] = []

    for icao in icaos:
        maturity = maturity_by_icao.get(icao, {})
        review = review_by_icao.get(icao, {})
        audit = audit_by_icao.get(icao, {})
        lane = board_lane(review, maturity)
        external = external_by_icao.get(icao, {})
        external_lifts_source = (
            lane == "closeout_blocked"
            and str(external.get("proof_verdict") or "") == "resolve_to_yellow"
            and str(external.get("can_downgrade_to_yellow") or "") == "true"
        )
        if external_lifts_source:
            lane = "weak_edge"
        rank = BOARD_LANE_ORDER.get(lane, BOARD_LANE_ORDER["blocked_unknown"])
        city = (
            str(review.get("city") or "")
            or str(maturity.get("name") or "")
            or str(audit.get("name") or "")
            or str(maturity.get("city") or audit.get("polymarket_city") or icao)
        )
        row = {
            "lane": lane,
            "rank": rank,
            "icao": icao,
            "city": city,
            "decision": str(review.get("decision") or ""),
            "maturity_stage": str(maturity.get("maturity_stage") or review.get("maturity_stage") or ""),
            "trade_readiness": str(maturity.get("trade_readiness") or review.get("trade_readiness") or ""),
            "base_status": str(maturity.get("base_status") or audit.get("base_status") or ""),
            "forward_snapshot_days": as_int(
                maturity.get("forward_snapshot_days", review.get("forward_snapshot_days"))
            ),
            "remaining_forward_days": as_int(
                maturity.get("remaining_forward_days", review.get("remaining_forward_days"))
            ),
            "source_proof_status": (
                f"external_proof_aligned:{external.get('evidence_status')}"
                if external_lifts_source
                else source_status_for(lane, audit)
            ),
            "forward_status": forward_status(maturity or review),
            "edge_status": edge_status_for(lane, review),
            "liquidity_status": liquidity_status_for(lane),
            "micro_live_status": micro_live_status_for(lane),
            "block_reason": (
                "source block lifted by external proof; edge/forward still not ready"
                if external_lifts_source
                else block_reason_for(lane, review=review, maturity=maturity, audit=audit)
            ),
            "next_action": (
                str(external.get("next_action") or "")
                if external_lifts_source
                else str(review.get("next_action") or maturity.get("next_action") or audit.get("next_action") or "")
            ),
        }
        rows.append(row)

    return sorted(rows, key=lambda row: (int(row["rank"]), str(row["icao"])))


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in CSV_FIELDS})


def render_markdown(rows: Sequence[Mapping[str, Any]], *, generated_at: str) -> str:
    counts = Counter(str(row.get("lane") or "blocked_unknown") for row in rows)

    def lane_rows(lane: str) -> list[Mapping[str, Any]]:
        return [row for row in rows if row.get("lane") == lane]

    lines = [
        "# City Status Board",
        "",
        f"Generated: `{generated_at}`",
        "",
        "Read-only board. This file is an operator queue; it does not change runtime config, alert gates, or execution permissions.",
        "",
        f"- Total cities: `{len(rows)}`.",
        f"- Lane counts: `{json.dumps(dict(sorted(counts.items())), ensure_ascii=False, sort_keys=True)}`.",
        "",
        "## Queue",
        "",
    ]
    for lane in BOARD_LANE_ORDER:
        items = lane_rows(lane)
        if not items:
            continue
        lines.extend(
            [
                f"### {lane}",
                "",
                "| ICAO | City | Decision | Forward | Source | Edge | Micro-live | Next action |",
                "|---|---|---|---|---|---|---|---|",
            ]
        )
        for row in items:
            lines.append(
                "| {icao} | {city} | `{decision}` | `{forward}` | `{source}` | `{edge}` | `{micro}` | {action} |".format(
                    icao=row.get("icao"),
                    city=str(row.get("city") or "").replace("|", "/"),
                    decision=row.get("decision") or row.get("maturity_stage") or "",
                    forward=row.get("forward_status"),
                    source=str(row.get("source_proof_status") or "").replace("|", "/"),
                    edge=row.get("edge_status"),
                    micro=row.get("micro_live_status"),
                    action=str(row.get("next_action") or row.get("block_reason") or "").replace("|", "/"),
                )
            )
        lines.append("")

    lines.extend(
        [
            "## Promotion Review Checklist",
            "",
            "For every `promotion_review` city, verify these manually before any config change:",
            "",
            "- Settlement/source proof is still aligned with the current market rules.",
            "- Forward days are accurate, recent, and not just present.",
            "- Shadow edge is explained by repeatable behavior, not one lucky closeout.",
            "- Market liquidity and spread are acceptable at micro size.",
            "- The promotion decision is micro-live only and does not widen risk limits.",
            "",
            "## Source Block Checklist",
            "",
            "- `closeout_blocked`: explain the market-vs-source mismatch before promotion.",
            "- `thin_base`: build market history refresh, WU/source probe, shadow journal, readiness passport, forward snapshots, and closeout proof.",
            "- `support_only`: make a separate product/risk decision before opening a promotion track.",
            "",
        ]
    )
    return "\n".join(lines).rstrip() + "\n"


def build_outputs(
    *,
    output_json: Path = OUTPUT_JSON,
    output_csv: Path = OUTPUT_CSV,
    output_md: Path = OUTPUT_MD,
) -> dict[str, Any]:
    build_outputs_for_maturity()
    promotion_payload = build_promotion_review_outputs()
    maturity_payload = read_json(MATURITY_JSON, {})
    audit_rows = read_csv(TRADE_AUDIT_CSV)
    rows = build_board_rows(
        maturity_payload=maturity_payload,
        promotion_payload=promotion_payload,
        audit_rows=audit_rows,
    )
    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    counts = Counter(str(row.get("lane") or "blocked_unknown") for row in rows)
    payload = {
        "generated_at_utc": generated_at,
        "mode": "read_only_city_status_board",
        "schema_version": 1,
        "source_paths": {
            "trade_base_audit": str(TRADE_AUDIT_CSV),
            "maturity": str(MATURITY_JSON),
            "promotion_review": str(PROMOTION_JSON),
        },
        "summary": {
            "rows": len(rows),
            "lane_counts": dict(sorted(counts.items())),
            "promotion_review_icaos": [row["icao"] for row in rows if row.get("lane") == "promotion_review"],
            "closeout_blocked_icaos": [row["icao"] for row in rows if row.get("lane") == "closeout_blocked"],
            "thin_base_icaos": [row["icao"] for row in rows if row.get("lane") == "thin_base"],
            "support_only_icaos": [row["icao"] for row in rows if row.get("lane") == "support_only"],
        },
        "rows": rows,
    }
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    write_csv(output_csv, rows)
    output_md.write_text(render_markdown(rows, generated_at=generated_at), encoding="utf-8")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Build canonical read-only city status board.")
    parser.add_argument("--json", action="store_true", help="Print generated JSON.")
    args = parser.parse_args()
    payload = build_outputs()
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        summary = payload.get("summary") or {}
        print(
            "city_status_board "
            f"rows={summary.get('rows')} "
            f"lanes={json.dumps(summary.get('lane_counts'), ensure_ascii=False, sort_keys=True)} "
            f"report={OUTPUT_MD}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
