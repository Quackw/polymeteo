#!/usr/bin/env python3
"""All-city consistency repair worklist.

Read-only. This report turns scattered city blockers into a single upgrade
queue whose goal is: every active Polymarket city reaches at least C/watch,
then the strongest cities can move toward B/shadow. It never places orders,
changes live flags, or changes risk limits.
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
SOURCE_JSON = ANALYSIS_DIR / "source_passport_backfill.json"
SOURCE_RESPONSE_JSON = ANALYSIS_DIR / "source_response_integrity_audit.json"
TOPOLOGY_JSON = ANALYSIS_DIR / "polymarket_weather_topology_watchdog.json"
LIVE_POOL_JSON = ANALYSIS_DIR / "live_pool_builder.json"
MONEY_BOARD_JSON = ANALYSIS_DIR / "city_money_readiness_board.json"
D_GROUP_JSON = ANALYSIS_DIR / "d_group_repair_worklist.json"
HARD_SOURCE_JSON = ANALYSIS_DIR / "thermal_core_hard_source_drilldown.json"
PRE_JSON = ANALYSIS_DIR / "weather_core_pre_helicopter_detector.json"
QUEUE_JSON = ANALYSIS_DIR / "weather_core_watch_evidence_queue.json"

OUTPUT_JSON = ANALYSIS_DIR / "city_consistency_repair_worklist.json"
OUTPUT_MD = ANALYSIS_DIR / "city_consistency_repair_worklist.md"
OUTPUT_CSV = ANALYSIS_DIR / "city_consistency_repair_worklist.csv"

PRIORITY_BY_LANE = {
    "hard_source_repair": "P0",
    "topology_repair": "P0",
    "source_advisory_clearance": "P1",
    "d_group_repair": "P1",
    "strategy_assignment": "P1",
    "evidence_collection": "P2",
    "ready_watch": "P3",
}

PLAYBOOK_BY_LANE = {
    "hard_source_repair": {
        "runner_command": "python3 scripts/thermal_core_hard_source_drilldown.py && python3 scripts/source_conflict_sensitivity_audit.py && python3 scripts/source_grade_sensitivity_audit.py",
        "exit_artifact": "reports/analysis/thermal_core_hard_source_drilldown.json",
        "promotion_rule": "city disappears from hard_source_icaos and source passport stays contract_ok/match",
        "operator_scope": "source repair only; money remains blocked",
    },
    "topology_repair": {
        "runner_command": "python3 scripts/polymarket_connection_hub.py && python3 scripts/polymarket_weather_topology_watchdog.py",
        "exit_artifact": "reports/analysis/polymarket_weather_topology_watchdog.json",
        "promotion_rule": "quote rows, open child markets, and token ids are present",
        "operator_scope": "market mechanics only; no strategy promotion",
    },
    "source_advisory_clearance": {
        "runner_command": "python3 scripts/source_response_integrity_audit.py && python3 scripts/source_conflict_sensitivity_audit.py",
        "exit_artifact": "reports/analysis/source_response_integrity_audit.json",
        "promotion_rule": "advisory is gone or repeatedly proven non-blocking",
        "operator_scope": "source classification only",
    },
    "d_group_repair": {
        "runner_command": "python3 scripts/d_group_repair_worklist.py",
        "exit_artifact": "reports/analysis/d_group_repair_worklist.json",
        "promotion_rule": "target_level starts with C/watch and no hard-source blocker remains",
        "operator_scope": "raise to C/watch, not to live",
    },
    "strategy_assignment": {
        "runner_command": "python3 scripts/thermal_core_strategy_router.py && python3 scripts/city_passport_matrix.py",
        "exit_artifact": "reports/analysis/thermal_core_strategy_router.json",
        "promotion_rule": "router_strategy is no longer none and city has watch/shadow permission",
        "operator_scope": "choose watch strategy; live still requires separate money gate",
    },
    "evidence_collection": {
        "runner_command": "python3 scripts/weather_core_watch_evidence_queue.py && python3 scripts/weather_core_forward_closeout_v2.py",
        "exit_artifact": "reports/analysis/weather_core_forward_closeout_v2.json",
        "promotion_rule": "quote path plus closed/forward-clean outcome exists",
        "operator_scope": "evidence only; no money promotion by itself",
    },
    "ready_watch": {
        "runner_command": "python3 scripts/weather_core_pre_helicopter_detector.py",
        "exit_artifact": "reports/analysis/weather_core_pre_helicopter_detector.json",
        "promotion_rule": "wait for clean forward signal, then review money ladder",
        "operator_scope": "normal monitoring",
    },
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


def split_flags(value: Any) -> set[str]:
    if isinstance(value, list):
        return {str(item) for item in value if str(item)}
    return {item for item in str(value or "").replace(";", "|").split("|") if item}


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


def is_active_hard_source_row(row: Mapping[str, Any] | None) -> bool:
    if not row:
        return False
    return row.get("live_verdict") == "live_blocked" or str(row.get("repair_lane") or "").startswith("taf_")


def issue_lane(
    icao: str,
    passport: Mapping[str, Any],
    source: Mapping[str, Any] | None,
    source_response: Mapping[str, Any] | None,
    live_pool: Mapping[str, Any] | None,
    money: Mapping[str, Any] | None,
    d_group: Mapping[str, Any] | None,
    hard: Mapping[str, Any] | None,
) -> tuple[str, list[str]]:
    issues: list[str] = []
    if is_active_hard_source_row(hard):
        issues.append("hard_source_live_blocked")
        return "hard_source_repair", issues
    topology_status = str(passport.get("topology_status") or "")
    hub_rows = safe_int(passport.get("hub_quote_rows") or passport.get("quote_rows"))
    if hub_rows <= 0 or topology_status in {"missing", "unavailable"}:
        issues.append("missing_quote_or_topology")
        return "topology_repair", issues

    rating = str(passport.get("rating") or "")
    if d_group:
        issues.append(f"d_group:{d_group.get('repair_lane')}")
        return "d_group_repair", issues

    source_status = str((source or {}).get("source_status") or passport.get("source_status") or "")
    source_grade = str((source or {}).get("source_grade") or passport.get("source_grade") or "")
    settlement = str((source or {}).get("settlement_match_status") or "")
    if source_status != "contract_ok" or source_grade not in {"A", "B"} or settlement not in {"", "match"}:
        issues.append(f"source_contract:{source_status}/{source_grade}/{settlement}")
        return "source_advisory_clearance", issues

    source_issues = split_flags((source_response or {}).get("issues") or passport.get("source_issues"))
    noisy_source_issues = sorted(
        item
        for item in source_issues
        if item
        in {
            "source_conflict",
            "taf_conflict_advisory",
            "shadow_source_repair_weak_source_grade_D",
            "shadow_source_repair_obs_signal_stale_over_45m",
        }
    )
    if noisy_source_issues:
        issues.extend(noisy_source_issues)
        return "source_advisory_clearance", issues

    router_strategy = str(passport.get("router_strategy") or "none")
    if router_strategy == "none":
        issues.append("router_strategy_none")
        return "strategy_assignment", issues

    money_status = str((money or {}).get("money_status") or "")
    live_permission = str((live_pool or {}).get("permission") or passport.get("router_permission") or "")
    if rating in {"B", "C"} and money_status in {"manual_micro_ready", "paper_live_rehearsal"}:
        return "ready_watch", issues
    if live_permission in {"blocked", "shadow_only"}:
        issues.append(f"live_pool:{live_permission}")
    issues.append("collect_closeout_or_forward_clean")
    return "evidence_collection", issues


def action_for_lane(lane: str, issues: Sequence[str]) -> str:
    if lane == "hard_source_repair":
        return "repair hard source conflict first; keep money blocked"
    if lane == "topology_repair":
        return "restore quote/topology/token coverage before strategy review"
    if lane == "source_advisory_clearance":
        return "clear source advisory or prove it is non-blocking for repeated cycles"
    if lane == "d_group_repair":
        return "follow d_group_repair_worklist until city reaches C/watch"
    if lane == "strategy_assignment":
        return "assign router strategy from city profile, phase, and quote ladder"
    if lane == "evidence_collection":
        return "collect closeout, quote-path, and pre-helicopter proof"
    return "city is working as watch/rehearsal; wait for clean forward signal"


def playbook_for_lane(lane: str) -> Mapping[str, str]:
    return PLAYBOOK_BY_LANE.get(lane, PLAYBOOK_BY_LANE["ready_watch"])


def target_for_lane(lane: str, rating: str) -> str:
    if lane in {"hard_source_repair", "topology_repair", "source_advisory_clearance", "d_group_repair"}:
        return "C/watch"
    if lane == "strategy_assignment":
        return "C/watch with selected strategy"
    if lane == "evidence_collection":
        return "B/shadow candidate"
    return "keep B/C and promote only with forward_clean"


def build_row(
    icao: str,
    passport: Mapping[str, Any],
    source: Mapping[str, Any] | None,
    source_response: Mapping[str, Any] | None,
    live_pool: Mapping[str, Any] | None,
    money: Mapping[str, Any] | None,
    d_group: Mapping[str, Any] | None,
    hard: Mapping[str, Any] | None,
    pre: Mapping[str, Any] | None,
    queue: Mapping[str, int],
) -> dict[str, Any]:
    lane, issues = issue_lane(icao, passport, source, source_response, live_pool, money, d_group, hard)
    rating = str(passport.get("rating") or "U")
    playbook = playbook_for_lane(lane)
    return {
        "priority": PRIORITY_BY_LANE.get(lane, "P3"),
        "icao": icao,
        "city": passport.get("city") or (source or {}).get("city") or icao,
        "rating": rating,
        "readiness": passport.get("readiness"),
        "target": target_for_lane(lane, rating),
        "lane": lane,
        "issues": issues,
        "action": action_for_lane(lane, issues),
        "runner_command": playbook.get("runner_command"),
        "exit_artifact": playbook.get("exit_artifact"),
        "promotion_rule": playbook.get("promotion_rule"),
        "operator_scope": playbook.get("operator_scope"),
        "source_grade": (source or {}).get("source_grade") or passport.get("source_grade"),
        "source_status": (source or {}).get("source_status") or passport.get("source_status"),
        "settlement_match_status": (source or {}).get("settlement_match_status"),
        "hub_quote_rows": passport.get("hub_quote_rows") or passport.get("quote_rows"),
        "router_strategy": passport.get("router_strategy"),
        "router_permission": passport.get("router_permission"),
        "money_status": (money or {}).get("money_status"),
        "money_score": (money or {}).get("money_score"),
        "pre_signal_verdict": (pre or {}).get("verdict"),
        "pre_signal_score": (pre or {}).get("score"),
        "helicopters": queue.get("helicopters", 0),
        "died": queue.get("died", 0),
        "pending_or_developing": queue.get("pending_or_developing", 0),
        "next_check": "; ".join(issues) if issues else "no blocking inconsistency",
    }


def summarize(out_rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    by_lane = Counter(str(row.get("lane")) for row in out_rows)
    by_priority = Counter(str(row.get("priority")) for row in out_rows)
    below_c = [row.get("icao") for row in out_rows if str(row.get("rating") or "") in {"D", "U"}]
    no_strategy = [row.get("icao") for row in out_rows if row.get("lane") == "strategy_assignment"]
    return {
        "cities": len(out_rows),
        "target": "all active Polymarket cities at least C/watch; B/shadow after evidence",
        "by_lane": dict(by_lane),
        "by_priority": dict(by_priority),
        "below_c_icaos": below_c,
        "strategy_assignment_icaos": no_strategy,
        "p0_icaos": [row.get("icao") for row in out_rows if row.get("priority") == "P0"],
    }


def build_payload(
    *,
    passport_json: Path = PASSPORT_JSON,
    source_json: Path = SOURCE_JSON,
    source_response_json: Path = SOURCE_RESPONSE_JSON,
    topology_json: Path = TOPOLOGY_JSON,
    live_pool_json: Path = LIVE_POOL_JSON,
    money_board_json: Path = MONEY_BOARD_JSON,
    d_group_json: Path = D_GROUP_JSON,
    hard_source_json: Path = HARD_SOURCE_JSON,
    pre_json: Path = PRE_JSON,
    queue_json: Path = QUEUE_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    passport_map = by_icao(read_json(passport_json))
    source_map = by_icao(read_json(source_json))
    source_response_map = by_icao(read_json(source_response_json))
    live_pool_map = by_icao(read_json(live_pool_json))
    money_map = by_icao(read_json(money_board_json))
    d_group_map = by_icao(read_json(d_group_json))
    hard_map = by_icao(read_json(hard_source_json))
    pre_map = best_pre(read_json(pre_json))
    queue_map = queue_counts(read_json(queue_json))

    icaos = sorted(set(passport_map) | set(source_map) | set(money_map))
    out_rows = [
        build_row(
            icao,
            passport_map.get(icao, {"icao": icao, "rating": "U"}),
            source_map.get(icao),
            source_response_map.get(icao),
            live_pool_map.get(icao),
            money_map.get(icao),
            d_group_map.get(icao),
            hard_map.get(icao),
            pre_map.get(icao),
            queue_map.get(icao, {}),
        )
        for icao in icaos
    ]
    out_rows.sort(key=lambda row: (row.get("priority"), row.get("lane"), row.get("icao")))
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "city_consistency_repair_worklist",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": summarize(out_rows),
        "rows": out_rows,
        "source_paths": {
            "passport_json": str(passport_json),
            "source_json": str(source_json),
            "source_response_json": str(source_response_json),
            "topology_json": str(topology_json),
            "live_pool_json": str(live_pool_json),
            "money_board_json": str(money_board_json),
            "d_group_json": str(d_group_json),
            "hard_source_json": str(hard_source_json),
            "pre_json": str(pre_json),
            "queue_json": str(queue_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# City Consistency Repair Worklist",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only all-city repair queue**. Goal: all cities at least C/watch.",
        "",
        "## Summary",
        "",
        f"- Cities: **{s.get('cities')}**",
        f"- Target: **{s.get('target')}**",
        f"- Lanes: `{s.get('by_lane')}`",
        f"- Priority: `{s.get('by_priority')}`",
        f"- Below C: `{s.get('below_c_icaos')}`",
        f"- Needs strategy assignment: `{s.get('strategy_assignment_icaos')}`",
        f"- P0: `{s.get('p0_icaos')}`",
        "",
        "| Priority | ICAO | City | Rating | Target | Lane | Strategy | Money | Helicopters | Issues | Action | Exit Rule |",
        "|---:|---:|---|---:|---|---|---|---|---:|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        issues = "; ".join(str(item) for item in row.get("issues") or []) or "—"
        money = "/".join(str(item) for item in [row.get("money_status"), row.get("money_score")] if item) or "—"
        lines.append(
            "| {priority} | `{icao}` | {city} | {rating} | {target} | {lane} | {strategy} | {money} | {helicopters} | {issues} | {action} | {promotion_rule} |".format(
                priority=row.get("priority"),
                icao=row.get("icao"),
                city=row.get("city"),
                rating=row.get("rating"),
                target=row.get("target"),
                lane=row.get("lane"),
                strategy=row.get("router_strategy") or "—",
                money=money,
                helicopters=row.get("helicopters"),
                issues=issues,
                action=row.get("action"),
                promotion_rule=row.get("promotion_rule"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "priority",
    "icao",
    "city",
    "rating",
    "readiness",
    "target",
    "lane",
    "issues",
    "action",
    "runner_command",
    "exit_artifact",
    "promotion_rule",
    "operator_scope",
    "source_grade",
    "source_status",
    "settlement_match_status",
    "hub_quote_rows",
    "router_strategy",
    "router_permission",
    "money_status",
    "money_score",
    "pre_signal_verdict",
    "pre_signal_score",
    "helicopters",
    "died",
    "pending_or_developing",
    "next_check",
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
            flat["issues"] = ";".join(str(item) for item in row.get("issues") or [])
            writer.writerow(flat)


def run_city_consistency_repair_worklist(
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
    payload = run_city_consistency_repair_worklist()
    s = payload["summary"]
    print(
        "city_consistency_repair_worklist "
        f"cities={s['cities']} lanes={s['by_lane']} p0={len(s['p0_icaos'])}"
    )


if __name__ == "__main__":
    main()
