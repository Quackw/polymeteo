#!/usr/bin/env python3
"""Repair worklist for D-group cities.

Read-only. The goal of this report is to move explicit D-group cities back to
honest C/watch status by listing the exact blocker, repair checks, and exit
criteria for each city. It never enables live trading or places orders.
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
from scripts.city_money_readiness_board import D_GROUP_ICAOS  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
BOARD_JSON = ANALYSIS_DIR / "city_money_readiness_board.json"
SOURCE_JSON = ANALYSIS_DIR / "source_passport_backfill.json"
HARD_SOURCE_JSON = ANALYSIS_DIR / "thermal_core_hard_source_drilldown.json"
QUEUE_JSON = ANALYSIS_DIR / "weather_core_watch_evidence_queue.json"
PRE_HELICOPTER_JSON = ANALYSIS_DIR / "weather_core_pre_helicopter_detector.json"
MONEY_LADDER_JSON = ANALYSIS_DIR / "weather_core_money_promotion_ladder.json"

OUTPUT_JSON = ANALYSIS_DIR / "d_group_repair_worklist.json"
OUTPUT_MD = ANALYSIS_DIR / "d_group_repair_worklist.md"
OUTPUT_CSV = ANALYSIS_DIR / "d_group_repair_worklist.csv"

PRIORITY_BY_LANE = {
    "hard_source_repair": "P0",
    "source_contract_repair": "P0",
    "mechanics_repair": "P0",
    "evidence_repair": "P1",
    "watch_repair": "P2",
}
DEFAULT_D_GROUP_ICAOS = {"RKPK", "OPKC", "SBGR", "SAEZ", "ZHHH", "ZSPD", "KBKF", "MMMX"}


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


def pre_status(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = norm_icao(row)
        if not icao:
            continue
        current = out.get(icao)
        if current is None or safe_int(row.get("score")) > safe_int(current.get("score")):
            out[icao] = row
    return out


def ladder_status(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = norm_icao(row)
        if not icao:
            continue
        current = out.get(icao)
        if current is None or safe_int(row.get("score")) > safe_int(current.get("score")):
            out[icao] = row
    return out


def is_active_hard_source_row(row: Mapping[str, Any] | None) -> bool:
    if not row:
        return False
    return row.get("live_verdict") == "live_blocked" or str(row.get("repair_lane") or "").startswith("taf_")


def checks_for_lane(lane: str) -> list[str]:
    if lane in {"hard_source_repair", "source_contract_repair"}:
        return [
            "confirm exact Polymarket settlement source and station",
            "verify source passport is contract_ok and settlement_match_status=match",
            "run hard-source drilldown until city disappears from hard_source_icaos",
            "keep money blocked while source repair is active",
        ]
    if lane == "mechanics_repair":
        return [
            "restore actual bucket scan",
            "confirm topology/open child markets and token ids",
            "rerun city passport and live pool",
        ]
    if lane == "evidence_repair":
        return [
            "collect quote path with buyable rows",
            "collect closeout outcome for the same city/strategy/side",
            "require no missing win rate and positive paper PnL",
            "recheck pre-helicopter signal before promotion",
        ]
    return [
        "keep city in watch",
        "collect market behavior and closeout proof",
        "wait for repeatable strategy/side/bucket evidence",
    ]


def exit_criteria_for_lane(lane: str) -> list[str]:
    if lane in {"hard_source_repair", "source_contract_repair"}:
        return [
            "source_grade is A/B",
            "source_status is contract_ok",
            "settlement_match_status is match",
            "not present in thermal_core_hard_source_drilldown rows",
        ]
    if lane == "mechanics_repair":
        return [
            "actual bucket scanned",
            "quote rows present",
            "open child markets present",
        ]
    if lane == "evidence_repair":
        return [
            "at least one buyable quote-path case",
            "closed or forward-clean outcome is available",
            "money ladder no longer blocked by missing win rate / missing entry",
        ]
    return [
        "city has active market and quote rows",
        "source passport remains contract_ok",
        "at least one clean watch/paper case is collected",
    ]


def target_level(row: Mapping[str, Any], source_row: Mapping[str, Any] | None, hard_row: Mapping[str, Any] | None) -> str:
    lane = str(row.get("repair_lane") or "")
    source_grade = str((source_row or {}).get("source_grade") or row.get("source_grade") or "")
    source_status = str((source_row or {}).get("source_status") or row.get("source_status") or "")
    settlement = str((source_row or {}).get("settlement_match_status") or row.get("settlement_match_status") or "")
    if not hard_row and source_grade in {"A", "B"} and source_status == "contract_ok" and settlement in {"", "match"}:
        if lane in {"watch_repair", "evidence_repair"}:
            return "C/watch after evidence check"
    return "stay D until repair criteria pass"


def build_row(
    icao: str,
    board_row: Mapping[str, Any] | None,
    source_row: Mapping[str, Any] | None,
    hard_row: Mapping[str, Any] | None,
    queue: Mapping[str, int],
    pre_row: Mapping[str, Any] | None,
    ladder_row: Mapping[str, Any] | None,
) -> dict[str, Any]:
    base = board_row or {"icao": icao}
    hard_source_active = is_active_hard_source_row(hard_row)
    lane = "hard_source_repair" if hard_source_active else str(base.get("repair_lane") or "watch_repair")
    if not hard_source_active and lane == "hard_source_repair":
        lane = "watch_repair"
    target_base = dict(base)
    target_base["repair_lane"] = lane
    checks = checks_for_lane(lane)
    criteria = exit_criteria_for_lane(lane)
    return {
        "icao": icao,
        "city": base.get("city") or (source_row or {}).get("city") or (hard_row or {}).get("city") or icao,
        "current_rating": base.get("rating") or "D",
        "target_rating": "C",
        "target_level": target_level(target_base, source_row, hard_row if hard_source_active else None),
        "priority": PRIORITY_BY_LANE.get(lane, "P2"),
        "repair_lane": lane,
        "repair_action": base.get("repair_action") or (hard_row or {}).get("operator_action") or "collect repair evidence",
        "source_grade": (source_row or {}).get("source_grade") or base.get("source_grade"),
        "source_status": (source_row or {}).get("source_status") or base.get("source_status"),
        "settlement_match_status": (source_row or {}).get("settlement_match_status") or base.get("settlement_match_status"),
        "hard_source_live_blocked": hard_source_active,
        "helicopters": queue.get("helicopters", 0),
        "died": queue.get("died", 0),
        "pending_or_developing": queue.get("pending_or_developing", 0),
        "pre_signal_verdict": (pre_row or {}).get("verdict"),
        "pre_signal_score": (pre_row or {}).get("score"),
        "money_ladder": (ladder_row or {}).get("ladder"),
        "money_score": (ladder_row or {}).get("score"),
        "blocking_evidence": ";".join(str(item) for item in (base.get("blockers") or [])),
        "repair_checks": checks,
        "exit_criteria_to_c": criteria,
        "next_action": f"{PRIORITY_BY_LANE.get(lane, 'P2')} {lane}: {base.get('repair_action') or ((hard_row or {}).get('operator_action') if hard_source_active else '') or 'collect repair evidence'}",
    }


def summarize(out_rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    by_lane = Counter(str(row.get("repair_lane")) for row in out_rows)
    by_priority = Counter(str(row.get("priority")) for row in out_rows)
    can_promote_after_evidence = [
        row.get("icao")
        for row in out_rows
        if str(row.get("target_level") or "").startswith("C/watch")
    ]
    return {
        "rows": len(out_rows),
        "target": "raise explicit D-group cities to C/watch, not to live",
        "by_repair_lane": dict(by_lane),
        "by_priority": dict(by_priority),
        "can_promote_to_c_after_evidence": can_promote_after_evidence,
        "still_hard_source_blocked": [row.get("icao") for row in out_rows if row.get("hard_source_live_blocked")],
    }


def build_payload(
    *,
    board_json: Path = BOARD_JSON,
    source_json: Path = SOURCE_JSON,
    hard_source_json: Path = HARD_SOURCE_JSON,
    queue_json: Path = QUEUE_JSON,
    pre_helicopter_json: Path = PRE_HELICOPTER_JSON,
    money_ladder_json: Path = MONEY_LADDER_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    board_map = by_icao(read_json(board_json))
    source_map = by_icao(read_json(source_json))
    hard_map = by_icao(read_json(hard_source_json))
    queue_map = queue_counts(read_json(queue_json))
    pre_map = pre_status(read_json(pre_helicopter_json))
    ladder_map = ladder_status(read_json(money_ladder_json))
    d_group_icaos = set(D_GROUP_ICAOS) or DEFAULT_D_GROUP_ICAOS
    out_rows = [
        build_row(
            icao,
            board_map.get(icao),
            source_map.get(icao),
            hard_map.get(icao),
            queue_map.get(icao, {}),
            pre_map.get(icao),
            ladder_map.get(icao),
        )
        for icao in sorted(d_group_icaos)
    ]
    out_rows.sort(key=lambda row: (row.get("priority"), row.get("repair_lane"), row.get("icao")))
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "d_group_repair_worklist",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": summarize(out_rows),
        "rows": out_rows,
        "source_paths": {
            "board_json": str(board_json),
            "source_json": str(source_json),
            "hard_source_json": str(hard_source_json),
            "queue_json": str(queue_json),
            "pre_helicopter_json": str(pre_helicopter_json),
            "money_ladder_json": str(money_ladder_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# D-Group Repair Worklist",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only repair queue**. Goal: raise D-group cities to C/watch, not live.",
        "",
        "## Summary",
        "",
        f"- Rows: **{s.get('rows')}**",
        f"- Target: **{s.get('target')}**",
        f"- Repair lanes: `{s.get('by_repair_lane')}`",
        f"- Priority: `{s.get('by_priority')}`",
        f"- Can move to C after evidence: `{s.get('can_promote_to_c_after_evidence')}`",
        f"- Still hard-source blocked: `{s.get('still_hard_source_blocked')}`",
        "",
        "| Priority | ICAO | City | Lane | Current | Target | Helicopters | Pre | Money | Next action | Exit criteria |",
        "|---:|---:|---|---|---:|---:|---:|---|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        pre = "/".join(str(item) for item in [row.get("pre_signal_verdict"), row.get("pre_signal_score")] if item) or "—"
        money = "/".join(str(item) for item in [row.get("money_ladder"), row.get("money_score")] if item) or "—"
        criteria = "; ".join(str(item) for item in row.get("exit_criteria_to_c") or [])
        lines.append(
            "| {priority} | `{icao}` | {city} | {lane} | {current} | {target} | {helicopters} | {pre} | {money} | {action} | {criteria} |".format(
                priority=row.get("priority"),
                icao=row.get("icao"),
                city=row.get("city"),
                lane=row.get("repair_lane"),
                current=row.get("current_rating"),
                target=row.get("target_rating"),
                helicopters=row.get("helicopters"),
                pre=pre,
                money=money,
                action=row.get("next_action"),
                criteria=criteria,
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "priority",
    "icao",
    "city",
    "current_rating",
    "target_rating",
    "target_level",
    "repair_lane",
    "repair_action",
    "source_grade",
    "source_status",
    "settlement_match_status",
    "hard_source_live_blocked",
    "helicopters",
    "died",
    "pending_or_developing",
    "pre_signal_verdict",
    "pre_signal_score",
    "money_ladder",
    "money_score",
    "blocking_evidence",
    "repair_checks",
    "exit_criteria_to_c",
    "next_action",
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
            flat["repair_checks"] = ";".join(str(item) for item in row.get("repair_checks") or [])
            flat["exit_criteria_to_c"] = ";".join(str(item) for item in row.get("exit_criteria_to_c") or [])
            writer.writerow(flat)


def run_d_group_repair_worklist(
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
    payload = run_d_group_repair_worklist()
    s = payload["summary"]
    print(
        "d_group_repair_worklist "
        f"rows={s['rows']} lanes={s['by_repair_lane']} "
        f"hard_source={len(s['still_hard_source_blocked'])}"
    )


if __name__ == "__main__":
    main()
