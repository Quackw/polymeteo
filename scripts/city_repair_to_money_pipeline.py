#!/usr/bin/env python3
"""City repair-to-money pipeline.

Read-only operator report. It joins the hard-source repair queue, D-to-C
repair worklist, high-confidence strategy assignments, ready-watch money
board, and excluded/garbage rows into one pipeline. It never changes live
flags, risk limits, or order state.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
PASSPORT_JSON = ANALYSIS_DIR / "city_passport_matrix.json"
CONSISTENCY_JSON = ANALYSIS_DIR / "city_consistency_repair_worklist.json"
D_GROUP_JSON = ANALYSIS_DIR / "d_group_repair_worklist.json"
ASSIGNMENT_JSON = ANALYSIS_DIR / "city_strategy_assignment_worklist.json"
MONEY_BOARD_JSON = ANALYSIS_DIR / "city_money_readiness_board.json"
MONEY_LADDER_JSON = ANALYSIS_DIR / "weather_core_money_promotion_ladder.json"
QUEUE_JSON = ANALYSIS_DIR / "weather_core_watch_evidence_queue.json"
PRE_JSON = ANALYSIS_DIR / "weather_core_pre_helicopter_detector.json"
TOPOLOGY_JSON = ANALYSIS_DIR / "polymarket_weather_topology_watchdog.json"
SOURCE_JSON = ANALYSIS_DIR / "source_passport_backfill.json"

OUTPUT_JSON = ANALYSIS_DIR / "city_repair_to_money_pipeline.json"
OUTPUT_MD = ANALYSIS_DIR / "city_repair_to_money_pipeline.md"
OUTPUT_CSV = ANALYSIS_DIR / "city_repair_to_money_pipeline.csv"

REMOVED_OR_NO_ACTIVE_CONTRACT = {"EDDB", "LIRF", "OMDB", "VTBS"}
KNOWN_REPAIR_ICAOS = {"RKPK", "OPKC", "SBGR", "SAEZ", "ZHHH", "ZSPD", "KBKF", "MMMX"}

LANE_ORDER = {
    "p0_hard_source": 0,
    "d_to_c_repair": 1,
    "high_confidence_evidence": 2,
    "ready_watch_money_shortlist": 3,
}
MONEY_ORDER = {
    "auto_micro_ready": 0,
    "manual_micro_ready": 1,
    "paper_live_rehearsal": 2,
    "watch_only": 3,
    "blocked_repair": 4,
    "missing": 5,
}


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path) -> Mapping[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


def rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    raw = payload.get("rows")
    return [row for row in raw if isinstance(row, Mapping)] if isinstance(raw, list) else []


def norm_icao(row: Mapping[str, Any]) -> str:
    return str(row.get("icao") or row.get("ICAO") or "").strip().upper()


def by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = norm_icao(row)
        if icao:
            out[icao] = row
    return out


def safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(float(str(value)))
    except (TypeError, ValueError):
        return default


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "n/a", "—"):
        return default
    try:
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default


def queue_counts(payload: Mapping[str, Any]) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}
    for row in rows(payload):
        icao = norm_icao(row)
        if not icao:
            continue
        bucket = out.setdefault(icao, {"helicopters": 0, "died": 0, "pending_or_developing": 0})
        outcome = str(row.get("outcome") or "")
        if outcome == "helicopter":
            bucket["helicopters"] += 1
        elif outcome == "died":
            bucket["died"] += 1
        else:
            bucket["pending_or_developing"] += 1
    return out


def best_pre(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = norm_icao(row)
        if not icao:
            continue
        if icao not in out or safe_int(row.get("score")) > safe_int(out[icao].get("score")):
            out[icao] = row
    return out


def best_ladder(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = norm_icao(row)
        if not icao:
            continue
        current = out.get(icao)
        row_key = (
            MONEY_ORDER.get(str(row.get("ladder") or "missing"), 9),
            -safe_int(row.get("score")),
        )
        cur_key = (
            MONEY_ORDER.get(str((current or {}).get("ladder") or "missing"), 9),
            -safe_int((current or {}).get("score")),
        )
        if current is None or row_key < cur_key:
            out[icao] = row
    return out


def topology_missing_icaos(payload: Mapping[str, Any]) -> set[str]:
    found: set[str] = set()
    for key in ("missing_market_icaos", "contract_missing_icaos", "stale_legacy_icaos"):
        raw = payload.get(key)
        if isinstance(raw, list):
            found.update(str(item).upper() for item in raw if str(item))
    for row in rows(payload):
        icao = norm_icao(row)
        status = str(row.get("status") or row.get("contract_status") or "")
        if icao and status in {"contract_missing", "missing_market", "stale_legacy"}:
            found.add(icao)
    return found


def source_status(source: Mapping[str, Any] | None, passport: Mapping[str, Any] | None) -> str:
    return str((source or {}).get("source_status") or (passport or {}).get("source_status") or "")


def source_grade(source: Mapping[str, Any] | None, passport: Mapping[str, Any] | None) -> str:
    return str((source or {}).get("source_grade") or (passport or {}).get("source_grade") or "")


def assignment_for(assignment: Mapping[str, Any] | None, passport: Mapping[str, Any] | None) -> tuple[str, str, int]:
    strategy = str((assignment or {}).get("suggested_strategy") or (passport or {}).get("router_strategy") or "none")
    confidence = str((assignment or {}).get("assignment_confidence") or (passport or {}).get("strategy_assignment_confidence") or "")
    score = safe_int((assignment or {}).get("assignment_score") or (passport or {}).get("strategy_assignment_score"))
    return strategy, confidence, score


def money_for(board: Mapping[str, Any] | None, ladder: Mapping[str, Any] | None) -> tuple[str, int, str, Any, Any]:
    status = str((board or {}).get("money_status") or (ladder or {}).get("ladder") or "missing")
    score = safe_int((board or {}).get("money_score") or (ladder or {}).get("score"))
    strategy = str((board or {}).get("money_strategy") or (ladder or {}).get("strategy") or "")
    bucket = (board or {}).get("money_bucket") if board else None
    if bucket is None:
        bucket = (ladder or {}).get("sample_bucket_c")
    entry = (board or {}).get("money_entry") if board else None
    if entry is None:
        entry = (ladder or {}).get("best_entry")
    return status, score, strategy, bucket, entry


def lane_for(
    icao: str,
    consistency: Mapping[str, Any] | None,
    d_group: Mapping[str, Any] | None,
    assignment: Mapping[str, Any] | None,
    board: Mapping[str, Any] | None,
    excluded: set[str],
) -> str:
    if icao in excluded:
        return "garbage_or_excluded"
    if str((consistency or {}).get("lane") or "") == "hard_source_repair":
        return "p0_hard_source"
    if str((consistency or {}).get("rating") or "") in {"D", "U"}:
        return "d_to_c_repair"
    if d_group or str((consistency or {}).get("lane") or "") == "d_group_repair":
        return "d_to_c_repair"
    if str((assignment or {}).get("assignment_confidence") or "") == "high":
        return "high_confidence_evidence"
    if str((board or {}).get("money_status") or "") in {"paper_live_rehearsal", "manual_micro_ready", "auto_micro_ready", "watch_only"}:
        return "ready_watch_money_shortlist"
    return "ready_watch_money_shortlist"


def next_action_for(lane: str, row: Mapping[str, Any]) -> str:
    if lane == "p0_hard_source":
        return "fix hard-source drilldown until source conflict clears; keep money blocked"
    if lane == "d_to_c_repair":
        return "finish D repair checklist and promote only to C/watch, not money"
    if lane == "high_confidence_evidence":
        return "track quote path, pre-signal timing, closeout, and source freshness for this strategy link"
    if lane == "ready_watch_money_shortlist":
        status = str(row.get("money_status") or "")
        if status in {"manual_micro_ready", "paper_live_rehearsal"}:
            return "review for top-3 manual/micro package; require fresh forward signal before money"
        return "keep watch; wait for clean pre-helicopter or money-ladder promotion"
    return "exclude from money path until an active contract and settlement source are confirmed"


def exit_criteria_for(lane: str) -> str:
    if lane == "p0_hard_source":
        return "city leaves hard_source_repair and source passport remains B+/contract_ok/match"
    if lane == "d_to_c_repair":
        return "rating becomes C/watch with router_strategy and no hard-source blocker"
    if lane == "high_confidence_evidence":
        return "forward_clean quote path exists and money ladder moves to paper_live_rehearsal or better"
    if lane == "ready_watch_money_shortlist":
        return "fresh pre-helicopter signal plus source/shape/price gate passes"
    return "not eligible; remove only after active Polymarket contract is verified"


def build_row(
    icao: str,
    passport: Mapping[str, Any] | None,
    consistency: Mapping[str, Any] | None,
    d_group: Mapping[str, Any] | None,
    assignment: Mapping[str, Any] | None,
    board: Mapping[str, Any] | None,
    ladder: Mapping[str, Any] | None,
    source: Mapping[str, Any] | None,
    queue: Mapping[str, int],
    pre: Mapping[str, Any] | None,
    excluded: set[str],
) -> dict[str, Any]:
    strategy, assignment_confidence, assignment_score = assignment_for(assignment, passport)
    money_status, money_score, money_strategy, money_bucket, money_entry = money_for(board, ladder)
    lane = lane_for(icao, consistency, d_group, assignment, board, excluded)
    blockers: list[str] = []
    blockers.extend(str(item) for item in (board or {}).get("blockers") or [])
    blockers.extend(str(item) for item in (consistency or {}).get("issues") or [])
    if lane != "p0_hard_source":
        blockers = [item for item in blockers if item != "hard_source_live_blocked"]
    if d_group and str(d_group.get("repair_lane") or ""):
        blockers.append(f"d_repair:{d_group.get('repair_lane')}")
    if lane == "p0_hard_source":
        blockers.append("hard_source_live_blocked")
    if icao in excluded:
        blockers.append("excluded_or_missing_active_contract")
    if lane in {"p0_hard_source", "d_to_c_repair", "garbage_or_excluded"}:
        money_allowed = False
    else:
        money_allowed = money_status in {"manual_micro_ready", "auto_micro_ready"}
    row = {
        "lane": lane,
        "icao": icao,
        "city": (passport or {}).get("city") or (source or {}).get("city") or (board or {}).get("city") or icao,
        "rating": (passport or {}).get("rating") or (board or {}).get("rating") or "U",
        "readiness": (passport or {}).get("readiness") or (board or {}).get("readiness"),
        "router_strategy": strategy,
        "assignment_confidence": assignment_confidence,
        "assignment_score": assignment_score,
        "money_status": money_status,
        "money_score": money_score,
        "money_strategy": money_strategy,
        "money_bucket": money_bucket,
        "money_entry": money_entry,
        "money_allowed": money_allowed,
        "source_grade": source_grade(source, passport),
        "source_status": source_status(source, passport),
        "settlement_match_status": (source or {}).get("settlement_match_status"),
        "helicopters": queue.get("helicopters", 0),
        "died": queue.get("died", 0),
        "pending_or_developing": queue.get("pending_or_developing", 0),
        "pre_signal_verdict": (pre or {}).get("verdict"),
        "pre_signal_score": (pre or {}).get("score"),
        "blockers": sorted(set(blockers)),
        "next_action": "",
        "exit_criteria": exit_criteria_for(lane),
    }
    row["next_action"] = next_action_for(lane, row)
    return row


def shortlist(rows_out: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    candidates = [
        row
        for row in rows_out
        if row.get("lane") == "ready_watch_money_shortlist"
        and str(row.get("money_status")) in {"paper_live_rehearsal", "manual_micro_ready", "auto_micro_ready"}
    ]
    candidates.sort(
        key=lambda row: (
            MONEY_ORDER.get(str(row.get("money_status")), 9),
            -safe_int(row.get("money_score")),
            -safe_int(row.get("helicopters")),
            str(row.get("icao")),
        )
    )
    return [
        {
            "icao": row.get("icao"),
            "city": row.get("city"),
            "status": row.get("money_status"),
            "strategy": row.get("money_strategy") or row.get("router_strategy"),
            "score": row.get("money_score"),
            "bucket": row.get("money_bucket"),
            "entry": row.get("money_entry"),
            "helicopters": row.get("helicopters"),
        }
        for row in candidates[:3]
    ]


def summarize(rows_out: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    by_lane = Counter(str(row.get("lane")) for row in rows_out)
    by_money = Counter(str(row.get("money_status")) for row in rows_out)
    return {
        "rows": len(rows_out),
        "by_lane": dict(by_lane),
        "by_money_status": dict(by_money),
        "p0_hard_source_icaos": [row.get("icao") for row in rows_out if row.get("lane") == "p0_hard_source"],
        "d_to_c_repair_icaos": [row.get("icao") for row in rows_out if row.get("lane") == "d_to_c_repair"],
        "high_confidence_evidence_icaos": [
            row.get("icao") for row in rows_out if row.get("lane") == "high_confidence_evidence"
        ],
        "ready_watch_icaos": [row.get("icao") for row in rows_out if row.get("lane") == "ready_watch_money_shortlist"],
        "top3_manual_micro_review": shortlist(rows_out),
    }


def excluded_archive(excluded: set[str], source_map: Mapping[str, Mapping[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "icao": icao,
            "city": (source_map.get(icao) or {}).get("city") or icao,
            "reason": "missing_active_polymarket_contract_or_settlement_source",
            "next_action": "keep outside working boards until an active market and exact settlement contract are verified",
        }
        for icao in sorted(excluded)
    ]


def build_payload(
    *,
    passport_json: Path = PASSPORT_JSON,
    consistency_json: Path = CONSISTENCY_JSON,
    d_group_json: Path = D_GROUP_JSON,
    assignment_json: Path = ASSIGNMENT_JSON,
    money_board_json: Path = MONEY_BOARD_JSON,
    money_ladder_json: Path = MONEY_LADDER_JSON,
    queue_json: Path = QUEUE_JSON,
    pre_json: Path = PRE_JSON,
    topology_json: Path = TOPOLOGY_JSON,
    source_json: Path = SOURCE_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    passport_map = by_icao(read_json(passport_json))
    consistency_map = by_icao(read_json(consistency_json))
    d_group_map = by_icao(read_json(d_group_json))
    assignment_map = by_icao(read_json(assignment_json))
    board_map = by_icao(read_json(money_board_json))
    ladder_map = best_ladder(read_json(money_ladder_json))
    queue_map = queue_counts(read_json(queue_json))
    pre_map = best_pre(read_json(pre_json))
    source_map = by_icao(read_json(source_json))
    excluded = REMOVED_OR_NO_ACTIVE_CONTRACT | topology_missing_icaos(read_json(topology_json))

    icaos = (
        set(passport_map)
        | set(consistency_map)
        | set(d_group_map)
        | set(assignment_map)
        | set(board_map)
        | set(ladder_map)
        | KNOWN_REPAIR_ICAOS
    )
    icaos -= excluded
    rows_out = [
        build_row(
            icao,
            passport_map.get(icao),
            consistency_map.get(icao),
            d_group_map.get(icao),
            assignment_map.get(icao),
            board_map.get(icao),
            ladder_map.get(icao),
            source_map.get(icao),
            queue_map.get(icao, {}),
            pre_map.get(icao),
            excluded,
        )
        for icao in sorted(icaos)
    ]
    rows_out.sort(
        key=lambda row: (
            LANE_ORDER.get(str(row.get("lane")), 9),
            MONEY_ORDER.get(str(row.get("money_status")), 9),
            -safe_int(row.get("money_score")),
            -safe_int(row.get("helicopters")),
            str(row.get("icao")),
        )
    )
    summary = summarize(rows_out)
    summary["excluded_archive"] = excluded_archive(excluded, source_map)
    summary["excluded_archive_count"] = len(summary["excluded_archive"])
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "city_repair_to_money_pipeline",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": summary,
        "rows": rows_out,
        "source_paths": {
            "passport_json": str(passport_json),
            "consistency_json": str(consistency_json),
            "d_group_json": str(d_group_json),
            "assignment_json": str(assignment_json),
            "money_board_json": str(money_board_json),
            "money_ladder_json": str(money_ladder_json),
            "queue_json": str(queue_json),
            "pre_json": str(pre_json),
            "topology_json": str(topology_json),
            "source_json": str(source_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# City Repair To Money Pipeline",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only**. No live flags, no risk-limit changes, no manual orders.",
        "",
        "## Summary",
        "",
        f"- Rows: **{s.get('rows')}**",
        f"- Lanes: `{s.get('by_lane')}`",
        f"- Money status: `{s.get('by_money_status')}`",
        f"- P0 hard-source: `{s.get('p0_hard_source_icaos')}`",
        f"- D to C repair: `{s.get('d_to_c_repair_icaos')}`",
        f"- High-confidence evidence: `{s.get('high_confidence_evidence_icaos')}`",
        f"- Ready-watch: `{s.get('ready_watch_icaos')}`",
        f"- Excluded archive: `{s.get('excluded_archive')}`",
        f"- Top-3 manual/micro review: `{s.get('top3_manual_micro_review')}`",
        "",
        "| Lane | ICAO | City | Rating | Strategy | Confidence | Money | Score | Helicopters | Source | Allowed | Next Action |",
        "|---|---:|---|---:|---|---|---|---:|---:|---|---:|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        source = "/".join(str(item) for item in [row.get("source_grade"), row.get("source_status"), row.get("settlement_match_status")] if item) or "—"
        lines.append(
            "| {lane} | `{icao}` | {city} | {rating} | {strategy} | {confidence} | {money} | {score} | {helicopters} | {source} | {allowed} | {action} |".format(
                lane=row.get("lane"),
                icao=row.get("icao"),
                city=row.get("city"),
                rating=row.get("rating"),
                strategy=row.get("money_strategy") or row.get("router_strategy") or "—",
                confidence=row.get("assignment_confidence") or "—",
                money=row.get("money_status"),
                score=row.get("money_score"),
                helicopters=row.get("helicopters"),
                source=source,
                allowed=str(row.get("money_allowed")),
                action=row.get("next_action"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "lane",
    "icao",
    "city",
    "rating",
    "readiness",
    "router_strategy",
    "assignment_confidence",
    "assignment_score",
    "money_status",
    "money_score",
    "money_strategy",
    "money_bucket",
    "money_entry",
    "money_allowed",
    "source_grade",
    "source_status",
    "settlement_match_status",
    "helicopters",
    "died",
    "pending_or_developing",
    "pre_signal_verdict",
    "pre_signal_score",
    "blockers",
    "next_action",
    "exit_criteria",
]


def write_csv(payload: Mapping[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if not isinstance(row, Mapping):
                continue
            flat = dict(row)
            flat["blockers"] = ";".join(str(item) for item in row.get("blockers") or [])
            writer.writerow(flat)


def run_city_repair_to_money_pipeline(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload()
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(payload, output_csv)
    return payload


def main() -> None:
    payload = run_city_repair_to_money_pipeline()
    s = payload["summary"]
    print(
        "city_repair_to_money_pipeline "
        f"rows={s['rows']} lanes={s['by_lane']} top3={s['top3_manual_micro_review']}"
    )


if __name__ == "__main__":
    main()
