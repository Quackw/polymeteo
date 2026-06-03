#!/usr/bin/env python3
"""City-level money readiness board for Polymeteo.

Read-only. Joins city passport, source status, helicopter evidence, current
pre-helicopter signals, and money-promotion ladder into one operator board.
It never enables live trading, changes limits, or sends orders.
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
PASSPORT_JSON = ANALYSIS_DIR / "city_passport_matrix.json"
SOURCE_JSON = ANALYSIS_DIR / "source_passport_backfill.json"
QUEUE_JSON = ANALYSIS_DIR / "weather_core_watch_evidence_queue.json"
PRE_HELICOPTER_JSON = ANALYSIS_DIR / "weather_core_pre_helicopter_detector.json"
MONEY_LADDER_JSON = ANALYSIS_DIR / "weather_core_money_promotion_ladder.json"
FORWARD_JSON = ANALYSIS_DIR / "weather_core_forward_closeout_v2.json"
HARD_SOURCE_JSON = ANALYSIS_DIR / "thermal_core_hard_source_drilldown.json"
UNBLOCK_JSON = ANALYSIS_DIR / "degraded_city_live_unblock_audit.json"
REPAIR_PROGRESS_JSON = ANALYSIS_DIR / "source_runtime_repair_progress.json"
REPAIR_WORKLIST_JSON = ANALYSIS_DIR / "source_runtime_repair_worklist.json"
REPAIR_CLEARANCE_JSON = ANALYSIS_DIR / "source_runtime_repair_clearance_review.json"

OUTPUT_JSON = ANALYSIS_DIR / "city_money_readiness_board.json"
OUTPUT_MD = ANALYSIS_DIR / "city_money_readiness_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "city_money_readiness_board.csv"

D_GROUP_ICAOS: set[str] = set()
LADDER_ORDER = {
    "auto_micro_ready": 0,
    "manual_micro_ready": 1,
    "paper_live_rehearsal": 2,
    "blocked": 3,
    "missing": 4,
}
MONEY_RANK_ORDER = {
    "auto_micro_ready": 0,
    "manual_micro_ready": 1,
    "manual_review_candidate": 2,
    "paper_live_rehearsal": 2,
    "money_wait_forward": 3,
    "evidence_watch": 4,
    "session_wait": 5,
    "source_runtime_repair": 6,
    "blocked_repair": 7,
    "watch_only": 8,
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


def payload_rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    rows = payload.get("rows")
    return [row for row in rows if isinstance(row, Mapping)] if isinstance(rows, list) else []


def norm_icao(row: Mapping[str, Any]) -> str:
    return str(row.get("icao") or row.get("ICAO") or "").strip().upper()


def safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(float(str(value)))
    except (TypeError, ValueError):
        return default


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed


def by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in payload_rows(payload):
        icao = norm_icao(row)
        if icao:
            out[icao] = row
    return out


def best_ladder_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in payload_rows(payload):
        icao = norm_icao(row)
        if not icao:
            continue
        current = out.get(icao)
        row_key = (LADDER_ORDER.get(str(row.get("ladder") or "missing"), 9), -safe_int(row.get("score")), str(row.get("strategy") or ""))
        cur_key = (
            LADDER_ORDER.get(str((current or {}).get("ladder") or "missing"), 9),
            -safe_int((current or {}).get("score")),
            str((current or {}).get("strategy") or ""),
        )
        if current is None or row_key < cur_key:
            out[icao] = row
    return out


def count_queue(payload: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = defaultdict(lambda: {"helicopters": 0, "died": 0, "pending_or_developing": 0})
    for row in payload_rows(payload):
        icao = norm_icao(row)
        if not icao:
            continue
        outcome = str(row.get("outcome") or "")
        if outcome == "helicopter":
            out[icao]["helicopters"] += 1
        elif outcome == "died":
            out[icao]["died"] += 1
        else:
            out[icao]["pending_or_developing"] += 1
        max_price = safe_float(row.get("max_future_price"))
        entry = safe_float(row.get("entry_price_used") or row.get("entry_price"))
        if outcome == "helicopter" and max_price is not None and entry is not None:
            lift = round(max_price - entry, 4)
            if lift > safe_float(out[icao].get("best_lift"), -999.0):
                out[icao]["best_lift"] = lift
                out[icao]["best_helicopter"] = {
                    "strategy": row.get("strategy"),
                    "side": row.get("side"),
                    "bucket": row.get("bucket_c"),
                    "entry": entry,
                    "max": max_price,
                }
    return dict(out)


def best_pre_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in payload_rows(payload):
        icao = norm_icao(row)
        if not icao:
            continue
        current = out.get(icao)
        row_key = (-safe_int(row.get("score")), str(row.get("priority") or ""))
        cur_key = (-safe_int((current or {}).get("score")), str((current or {}).get("priority") or ""))
        if current is None or row_key < cur_key:
            out[icao] = row
    return out


def forward_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in payload_rows(payload):
        icao = norm_icao(row)
        if icao and (icao not in out or str(row.get("status") or "") == "forward_clean"):
            out[icao] = row
    return out


def hard_source_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for icao, row in by_icao(payload).items():
        if bool(row.get("hard_source_live_blocked")) or str(row.get("repair_lane") or "").lower() == "hard_source_repair":
            out[icao] = row
    return out


def repair_progress_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for icao, row in by_icao(payload).items():
        if str(row.get("repair_status") or "") == "still_blocked":
            out[icao] = row
    return out


def repair_worklist_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for icao, row in by_icao(payload).items():
        if str(row.get("money_policy") or "") == "money blocked until repair exit criteria pass":
            out[icao] = row
    return out


def repair_clearance_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for icao, row in by_icao(payload).items():
        if str(row.get("clearance_verdict") or "") == "clear_to_watch":
            out[icao] = row
    return out


def d_group_repair_action(
    *,
    icao: str,
    passport: Mapping[str, Any],
    source: Mapping[str, Any] | None,
    hard: Mapping[str, Any] | None,
    unblock: Mapping[str, Any] | None,
    ladder: Mapping[str, Any] | None,
) -> tuple[str, str]:
    if hard:
        return (
            "hard_source_repair",
            str(hard.get("operator_action") or "repair settlement/source proof before any money promotion"),
        )
    source_status = str((source or {}).get("source_status") or passport.get("source_status") or "")
    settlement = str((source or {}).get("settlement_match_status") or "")
    if source_status != "contract_ok" or settlement not in {"", "match"}:
        return ("source_contract_repair", "confirm exact Polymarket settlement source/station and refresh source passport")
    if unblock and str(unblock.get("mechanics_blockers") or ""):
        return ("mechanics_repair", str(unblock.get("mechanics_blockers")))
    if ladder and str(ladder.get("ladder") or "") == "blocked":
        blockers = ";".join(str(item) for item in ladder.get("blockers") or [])
        return ("evidence_repair", blockers or "collect clean closeout and quote-path evidence")
    return ("watch_repair", "collect closeout/market behavior evidence before money review")


def money_status_for(passport: Mapping[str, Any], ladder: Mapping[str, Any] | None, repair_lane: str) -> str:
    if ladder and str(ladder.get("ladder") or "") in {"auto_micro_ready", "manual_micro_ready", "paper_live_rehearsal"}:
        return str(ladder.get("ladder"))
    if str(passport.get("rating") or "") == "D" or repair_lane not in {"", "none"}:
        return "blocked_repair"
    return "watch_only"


def operational_status_for(
    *,
    money_status: str,
    repair_lane: str,
    repair_progress: Mapping[str, Any] | None,
    ladder: Mapping[str, Any] | None,
    forward: Mapping[str, Any] | None,
    queue: Mapping[str, Any],
    pre: Mapping[str, Any] | None,
) -> str:
    if repair_progress or repair_lane in {
        "weak_runtime_source_repair",
        "source_contract_repair",
        "hard_source_repair",
        "runtime_source_repair",
        "mechanics_repair",
        "advisory_conflict_validation",
    }:
        return "source_runtime_repair"
    if money_status in {"auto_micro_ready", "manual_micro_ready"}:
        return "manual_review_candidate"
    if money_status == "paper_live_rehearsal":
        return "evidence_watch"
    forward_status = str((forward or {}).get("status") or "")
    ladder_status = str((ladder or {}).get("ladder") or "")
    blockers = [str(item) for item in (ladder or {}).get("blockers") or []]
    if forward_status in {"late_after_fact", "missing_forward_signal"} or any("missing_current_pre_helicopter_signal" in item for item in blockers):
        return "money_wait_forward"
    if str((pre or {}).get("verdict") or "") in {"pre_helicopter_rehearsal_candidate", "pre_helicopter_watch"}:
        return "evidence_watch"
    if safe_int(queue.get("helicopters")) or safe_int(queue.get("pending_or_developing")):
        return "evidence_watch"
    if ladder_status == "blocked" or repair_lane in {"evidence_repair", "watch_repair"}:
        return "evidence_watch"
    return "session_wait"


def build_row(
    icao: str,
    passport: Mapping[str, Any],
    source: Mapping[str, Any] | None,
    queue: Mapping[str, Any],
    pre: Mapping[str, Any] | None,
    ladder: Mapping[str, Any] | None,
    forward: Mapping[str, Any] | None,
    hard: Mapping[str, Any] | None,
    unblock: Mapping[str, Any] | None,
    repair_progress: Mapping[str, Any] | None = None,
    repair_worklist: Mapping[str, Any] | None = None,
    repair_clearance: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    source_repair_cleared = str((repair_clearance or {}).get("clearance_verdict") or "") == "clear_to_watch"
    active_repair_progress = None if source_repair_cleared else repair_progress
    active_repair_worklist = None if source_repair_cleared else repair_worklist
    is_d_group = bool(hard) or (str(passport.get("rating") or "") == "D" and not source_repair_cleared) or bool(active_repair_progress) or bool(active_repair_worklist)
    needs_blocked_repair = is_d_group
    repair_lane = ""
    repair_action = ""
    if needs_blocked_repair:
        if active_repair_progress:
            repair_lane = str(active_repair_progress.get("repair_lane") or "runtime_source_repair")
            sample_blockers = active_repair_progress.get("sample_blockers") or []
            repair_action = ";".join(str(item) for item in sample_blockers) or str(
                active_repair_progress.get("next_action") or "collect clean runtime samples before money review"
            )
        elif active_repair_worklist:
            repair_lane = str(active_repair_worklist.get("repair_lane") or "source_runtime_repair")
            repair_action = str(active_repair_worklist.get("next_action") or "complete source/runtime repair worklist")
        else:
            repair_lane, repair_action = d_group_repair_action(
                icao=icao,
                passport=passport,
                source=source,
                hard=hard,
                unblock=unblock,
                ladder=ladder,
            )
    money_status = money_status_for(passport, ladder, repair_lane)
    if needs_blocked_repair:
        money_status = "blocked_repair"
    if source_repair_cleared and money_status == "blocked_repair":
        money_status = "watch_only"
    operational_status = operational_status_for(
        money_status=money_status,
        repair_lane=repair_lane,
        repair_progress=active_repair_progress,
        ladder=ladder,
        forward=forward,
        queue=queue,
        pre=pre,
    )
    if source_repair_cleared and operational_status == "session_wait":
        operational_status = "money_wait_forward"
    blockers = []
    if ladder:
        blockers.extend(str(item) for item in ladder.get("blockers") or [])
    if hard:
        blockers.append("hard_source_live_blocked")
    if needs_blocked_repair and not blockers:
        blockers.append(repair_lane or "blocked_repair_not_for_live")
    if active_repair_progress and active_repair_progress.get("sample_blockers"):
        blockers.extend(str(item) for item in active_repair_progress.get("sample_blockers") or [])
    if active_repair_worklist and active_repair_worklist.get("issues"):
        blockers.extend(str(item) for item in active_repair_worklist.get("issues") or [])
    if source_repair_cleared and not blockers:
        blockers.append("missing_current_pre_helicopter_signal")

    return {
        "icao": icao,
        "city": passport.get("city") or (source or {}).get("city") or icao,
        "rating": passport.get("rating") or "U",
        "readiness": passport.get("readiness") or "needs_data",
        "profile": passport.get("profile"),
        "thermal_phase": passport.get("thermal_phase"),
        "source_grade": (source or {}).get("source_grade") or passport.get("source_grade"),
        "source_status": (source or {}).get("source_status") or passport.get("source_status"),
        "settlement_match_status": (source or {}).get("settlement_match_status"),
        "hub_quote_rows": passport.get("hub_quote_rows") or passport.get("quote_rows"),
        "router_strategy": passport.get("router_strategy"),
        "router_permission": passport.get("router_permission"),
        "helicopters": safe_int(queue.get("helicopters")),
        "died": safe_int(queue.get("died")),
        "pending_or_developing": safe_int(queue.get("pending_or_developing")),
        "best_helicopter": queue.get("best_helicopter"),
        "money_status": money_status,
        "operational_status": operational_status,
        "money_score": (ladder or {}).get("score"),
        "money_strategy": (ladder or {}).get("strategy"),
        "money_side": (ladder or {}).get("side"),
        "money_bucket": (ladder or {}).get("sample_bucket_c"),
        "money_entry": (ladder or {}).get("best_entry"),
        "money_pnl": (ladder or {}).get("paper_pnl_usd"),
        "pre_signal_verdict": (pre or {}).get("verdict"),
        "pre_signal_priority": (pre or {}).get("priority"),
        "pre_signal_score": (pre or {}).get("score"),
        "forward_status": (forward or {}).get("status"),
        "d_group": is_d_group,
        "repair_lane": repair_lane,
        "repair_status": (active_repair_progress or {}).get("repair_status"),
        "repair_priority": (active_repair_worklist or {}).get("priority"),
        "repair_source_grade": (active_repair_worklist or {}).get("runtime_source_grade"),
        "repair_consecutive_pass": (active_repair_progress or repair_clearance or {}).get("consecutive_pass"),
        "repair_required_clean_samples": (active_repair_progress or repair_clearance or {}).get("required_clean_samples"),
        "repair_clearance_verdict": (repair_clearance or {}).get("clearance_verdict"),
        "repair_action": repair_action,
        "blockers": blockers,
        "next_action": repair_action
        or ("source repair cleared; wait for current forward signal" if source_repair_cleared else "")
        or (ladder or {}).get("next_action")
        or passport.get("next_action")
        or "keep collecting evidence",
    }


def summarize(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    by_money = Counter(str(row.get("money_status")) for row in rows)
    by_operational = Counter(str(row.get("operational_status")) for row in rows)
    by_rating = Counter(str(row.get("rating")) for row in rows)
    by_repair = Counter(str(row.get("repair_lane")) for row in rows if row.get("repair_lane"))
    top_money = [
        {
            "icao": row.get("icao"),
            "city": row.get("city"),
            "status": row.get("money_status"),
            "strategy": row.get("money_strategy"),
            "score": row.get("money_score"),
            "helicopters": row.get("helicopters"),
        }
        for row in rows
        if row.get("money_status") in {"auto_micro_ready", "manual_micro_ready", "paper_live_rehearsal"}
    ][:10]
    d_rows = [row for row in rows if row.get("d_group")]
    return {
        "cities": len(rows),
        "by_rating": dict(by_rating),
        "by_money_status": dict(by_money),
        "by_operational_status": dict(by_operational),
        "d_group_count": len(d_rows),
        "d_group_icaos": [row.get("icao") for row in d_rows],
        "d_group_repair_lanes": dict(by_repair),
        "source_runtime_repair_count": by_operational.get("source_runtime_repair", 0),
        "evidence_watch_count": by_operational.get("evidence_watch", 0),
        "session_wait_count": by_operational.get("session_wait", 0),
        "money_wait_forward_count": by_operational.get("money_wait_forward", 0),
        "manual_review_candidate_count": by_operational.get("manual_review_candidate", 0),
        "total_helicopters": sum(safe_int(row.get("helicopters")) for row in rows),
        "manual_or_better": by_money.get("auto_micro_ready", 0) + by_money.get("manual_micro_ready", 0),
        "top_money_candidates": top_money,
    }


def build_payload(
    *,
    passport_json: Path = PASSPORT_JSON,
    source_json: Path = SOURCE_JSON,
    queue_json: Path = QUEUE_JSON,
    pre_helicopter_json: Path = PRE_HELICOPTER_JSON,
    money_ladder_json: Path = MONEY_LADDER_JSON,
    forward_json: Path = FORWARD_JSON,
    hard_source_json: Path = HARD_SOURCE_JSON,
    unblock_json: Path = UNBLOCK_JSON,
    repair_progress_json: Path = REPAIR_PROGRESS_JSON,
    repair_worklist_json: Path = REPAIR_WORKLIST_JSON,
    repair_clearance_json: Path = REPAIR_CLEARANCE_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    passport_map = by_icao(read_json(passport_json))
    source_map = by_icao(read_json(source_json))
    queue_map = count_queue(read_json(queue_json))
    pre_map = best_pre_by_icao(read_json(pre_helicopter_json))
    ladder_map = best_ladder_by_icao(read_json(money_ladder_json))
    forward_map = forward_by_icao(read_json(forward_json))
    hard_map = hard_source_by_icao(read_json(hard_source_json))
    unblock_map = by_icao(read_json(unblock_json))
    repair_progress_map = repair_progress_by_icao(read_json(repair_progress_json))
    repair_worklist_map = repair_worklist_by_icao(read_json(repair_worklist_json))
    repair_clearance_map = repair_clearance_by_icao(read_json(repair_clearance_json))

    icaos = (
        set(passport_map)
        | set(source_map)
        | set(queue_map)
        | set(ladder_map)
        | set(hard_map)
        | set(repair_progress_map)
        | set(repair_worklist_map)
        | set(repair_clearance_map)
    )
    rows = [
        build_row(
            icao,
            passport_map.get(icao, {"icao": icao, "rating": "U"}),
            source_map.get(icao),
            queue_map.get(icao, {}),
            pre_map.get(icao),
            ladder_map.get(icao),
            forward_map.get(icao),
            hard_map.get(icao),
            unblock_map.get(icao),
            repair_progress_map.get(icao),
            repair_worklist_map.get(icao),
            repair_clearance_map.get(icao),
        )
        for icao in sorted(icaos)
    ]
    rows.sort(
        key=lambda row: (
            MONEY_RANK_ORDER.get(str(row.get("money_status")), 9),
            -safe_int(row.get("money_score")),
            -safe_int(row.get("helicopters")),
            str(row.get("icao")),
        )
    )
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "city_money_readiness_board",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": summarize(rows),
        "rows": rows,
        "source_paths": {
            "passport_json": str(passport_json),
            "source_json": str(source_json),
            "queue_json": str(queue_json),
            "pre_helicopter_json": str(pre_helicopter_json),
            "money_ladder_json": str(money_ladder_json),
            "forward_json": str(forward_json),
            "hard_source_json": str(hard_source_json),
            "unblock_json": str(unblock_json),
            "repair_progress_json": str(repair_progress_json),
            "repair_worklist_json": str(repair_worklist_json),
            "repair_clearance_json": str(repair_clearance_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# City Money Readiness Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only board**. No real orders, no live flags, no risk-limit changes.",
        "",
        "## Summary",
        "",
        f"- Cities: **{s.get('cities')}**",
        f"- Ratings: `{s.get('by_rating')}`",
        f"- Money status: `{s.get('by_money_status')}`",
        f"- Operational status: `{s.get('by_operational_status')}`",
        f"- Total helicopters: **{s.get('total_helicopters')}**",
        f"- Manual or better: **{s.get('manual_or_better')}**",
        f"- Source/runtime repair: **{s.get('source_runtime_repair_count')}**",
        f"- Evidence watch: **{s.get('evidence_watch_count')}**",
        f"- Session wait: **{s.get('session_wait_count')}**",
        f"- Money wait forward: **{s.get('money_wait_forward_count')}**",
        f"- Manual review candidates: **{s.get('manual_review_candidate_count')}**",
        f"- Legacy D/rating repair view: **{s.get('d_group_count')}** `{s.get('d_group_icaos')}`",
        f"- D-group repair lanes: `{s.get('d_group_repair_lanes')}`",
        "",
        "## Board",
        "",
        "| Operational | Money | Score | ICAO | City | Rating | Strategy | Side | Bucket | Entry | Helicopters | Pre signal | Repair | Next action |",
        "|---|---|---:|---|---|---:|---|---:|---:|---:|---:|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        pre = "/".join(str(item) for item in [row.get("pre_signal_verdict"), row.get("pre_signal_priority")] if item) or "—"
        repair = row.get("repair_lane") or "—"
        lines.append(
            "| {operational} | {money} | {score} | `{icao}` | {city} | {rating} | {strategy} | {side} | {bucket} | {entry} | {helicopters} | {pre} | {repair} | {action} |".format(
                operational=row.get("operational_status"),
                money=row.get("money_status"),
                score=row.get("money_score") if row.get("money_score") is not None else "—",
                icao=row.get("icao"),
                city=row.get("city"),
                rating=row.get("rating"),
                strategy=row.get("money_strategy") or row.get("router_strategy") or "—",
                side=row.get("money_side") or "—",
                bucket=row.get("money_bucket") if row.get("money_bucket") is not None else "—",
                entry=row.get("money_entry") if row.get("money_entry") is not None else "—",
                helicopters=row.get("helicopters"),
                pre=pre,
                repair=repair,
                action=row.get("next_action") or "—",
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "money_status",
    "operational_status",
    "money_score",
    "icao",
    "city",
    "rating",
    "readiness",
    "profile",
    "thermal_phase",
    "source_grade",
    "source_status",
    "settlement_match_status",
    "hub_quote_rows",
    "router_strategy",
    "router_permission",
    "helicopters",
    "died",
    "pending_or_developing",
    "money_strategy",
    "money_side",
    "money_bucket",
    "money_entry",
    "money_pnl",
    "pre_signal_verdict",
    "pre_signal_priority",
    "pre_signal_score",
    "forward_status",
    "d_group",
    "repair_lane",
    "repair_status",
    "repair_priority",
    "repair_source_grade",
    "repair_clearance_verdict",
    "repair_action",
    "blockers",
    "next_action",
]


def write_csv(payload: Mapping[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = [row for row in payload.get("rows") or [] if isinstance(row, Mapping)]
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            flat = dict(row)
            flat["blockers"] = ";".join(str(item) for item in row.get("blockers") or [])
            writer.writerow(flat)


def run_city_money_readiness_board(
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
    payload = run_city_money_readiness_board()
    s = payload["summary"]
    print(
        "city_money_readiness_board "
        f"cities={s['cities']} manual_or_better={s['manual_or_better']} "
        f"source_runtime={s['source_runtime_repair_count']} "
        f"wait_forward={s['money_wait_forward_count']} "
        f"evidence={s['evidence_watch_count']} "
        f"session_wait={s['session_wait_count']} "
        f"d_legacy={s['d_group_count']} helicopters={s['total_helicopters']}"
    )


if __name__ == "__main__":
    main()
