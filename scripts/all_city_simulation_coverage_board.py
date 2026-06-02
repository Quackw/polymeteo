#!/usr/bin/env python3
"""Read-only board that checks every active city has an analysis/simulation lane.

The goal is broader than money readiness: every city with an active market should
either be simulated, collecting forward evidence, or explicitly parked in a
repair/excluded lane. This keeps weak cities useful for learning while keeping
them away from real-money gates.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
PASSPORT_JSON = ANALYSIS_DIR / "city_passport_matrix.json"
CITY_TOPIC_JSON = ANALYSIS_DIR / "city_topic_closure_board.json"
REPAIR_PIPELINE_JSON = ANALYSIS_DIR / "city_repair_to_money_pipeline.json"
MONEY_ACTION_JSON = ANALYSIS_DIR / "money_promotion_action_board.json"
WATCH_QUEUE_JSON = ANALYSIS_DIR / "weather_core_watch_evidence_queue.json"
HELICOPTER_MATRIX_JSON = ANALYSIS_DIR / "weather_core_helicopter_promotion_matrix.json"
ENTRY_SIM_JSON = ANALYSIS_DIR / "weather_core_helicopter_entry_simulator.json"
PRE_HELI_JSON = ANALYSIS_DIR / "weather_core_pre_helicopter_detector.json"
PRE_SIGNAL_JOURNAL_JSON = ANALYSIS_DIR / "weather_core_pre_signal_evidence_journal.json"
PAPER_ORDER_SIM_JSON = ANALYSIS_DIR / "thermal_core_paper_order_simulator.json"
BUCKET_FLIP_SIM_JSON = ANALYSIS_DIR / "thermal_core_bucket_flip_strategy_simulator.json"
UPPER_NO_CORRIDOR_JSON = ANALYSIS_DIR / "thermal_core_upper_no_micro_live_corridor.json"

OUTPUT_JSON = ANALYSIS_DIR / "all_city_simulation_coverage_board.json"
OUTPUT_MD = ANALYSIS_DIR / "all_city_simulation_coverage_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "all_city_simulation_coverage_board.csv"

EXCLUDED_ICAOS = {"EDDB", "LIRF", "OMDB", "VTBS"}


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
    value = payload.get("rows")
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def summary(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    value = payload.get("summary")
    return value if isinstance(value, Mapping) else {}


def norm_icao(row: Mapping[str, Any]) -> str:
    return str(row.get("icao") or row.get("ICAO") or "").strip().upper()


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


def rows_by_icao(payload: Mapping[str, Any]) -> dict[str, list[Mapping[str, Any]]]:
    out: dict[str, list[Mapping[str, Any]]] = {}
    for row in rows(payload):
        icao = norm_icao(row)
        if icao:
            out.setdefault(icao, []).append(row)
    return out


def best_by_score(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = norm_icao(row)
        if not icao:
            continue
        current = out.get(icao)
        if current is None or safe_int(row.get("score")) > safe_int(current.get("score")):
            out[icao] = row
    return out


def count_by_icao(payload: Mapping[str, Any], *, outcome_field: str = "outcome") -> dict[str, Counter[str]]:
    out: dict[str, Counter[str]] = {}
    for row in rows(payload):
        icao = norm_icao(row)
        if not icao:
            continue
        outcome = str(row.get(outcome_field) or "row")
        out.setdefault(icao, Counter())[outcome] += 1
    return out


def money_action_rank(action: str) -> int:
    return {
        "manual_package_review": 0,
        "wait_forward_signal": 1,
        "paper_rehearsal": 2,
        "blocked_repair": 3,
    }.get(action, 9)


def best_money_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = norm_icao(row)
        if not icao:
            continue
        current = out.get(icao)
        row_key = (money_action_rank(str(row.get("action") or "")), -safe_int(row.get("score")))
        cur_key = (money_action_rank(str((current or {}).get("action") or "")), -safe_int((current or {}).get("score")))
        if current is None or row_key < cur_key:
            out[icao] = row
    return out


def best_repair_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = norm_icao(row)
        if icao:
            out[icao] = row
    return out


def simulation_lane(router_strategy: str, money_action: str, repair_lane: str, phase: str, icao: str) -> str:
    if repair_lane in {"d_to_c_repair", "watch_repair", "evidence_repair"} or phase in {"runtime_repair", "runtime_clean_sample_collection"}:
        return "repair_shadow_simulation"
    if money_action in {"manual_package_review", "wait_forward_signal", "paper_rehearsal"}:
        return "money_promotion_simulation"
    if "printed_bucket" in router_strategy or "bucket" in router_strategy:
        return "bucket_flip_v2_simulation"
    if "upper_NO" in router_strategy or "pre_peak" in router_strategy or "confirmed_bucket" in router_strategy:
        return "upper_no_pre_signal_simulation"
    if "yes_ladder" in router_strategy:
        return "yes_ladder_paper_simulation"
    return "generic_weather_core_watch"


def coverage_status(
    *,
    lane: str,
    router_strategy: str,
    money_action: str,
    evidence_count: int,
    pre_count: int,
    paper_count: int,
    entry_count: int,
    rating: str,
) -> str:
    if not router_strategy or router_strategy == "none":
        return "gap_no_strategy"
    if lane == "repair_shadow_simulation":
        return "covered_repair_shadow"
    if money_action in {"manual_package_review", "wait_forward_signal", "paper_rehearsal"}:
        return "covered_money_pipeline"
    if evidence_count or pre_count or paper_count or entry_count:
        return "covered_evidence_or_sim"
    if rating in {"C", "B", "A"}:
        return "covered_watch_bootstrap"
    return "gap_missing_simulation"


def next_action(status: str, lane: str, money: Mapping[str, Any] | None, repair: Mapping[str, Any] | None) -> str:
    if status == "gap_no_strategy":
        return "assign conservative watch strategy before any money discussion"
    if status == "covered_repair_shadow":
        return str((repair or {}).get("next_action") or "repair source/runtime, but keep city in shadow analysis")
    if status == "covered_money_pipeline":
        return str((money or {}).get("next_action") or "wait for forward-clean signal and simulated closeout")
    if status == "covered_evidence_or_sim":
        return "keep collecting quote path, closeout, and pre-signal evidence"
    if status == "covered_watch_bootstrap":
        return "bootstrap evidence: collect quote history and forward signal candidates"
    return "add city to at least one simulation/evidence lane"


def excluded_archive(repair_pipeline: Mapping[str, Any]) -> list[dict[str, Any]]:
    repair_summary = summary(repair_pipeline)
    archived = repair_summary.get("excluded_archive")
    if isinstance(archived, list):
        return [row for row in archived if isinstance(row, dict)]
    out = []
    for row in rows(repair_pipeline):
        icao = norm_icao(row)
        if icao in EXCLUDED_ICAOS or str(row.get("lane") or "") == "garbage_or_excluded":
            out.append(
                {
                    "icao": icao,
                    "city": row.get("city") or icao,
                    "reason": "missing_active_polymarket_contract_or_settlement_source",
                    "next_action": "keep outside working boards until an active market and exact settlement contract are verified",
                }
            )
    return out


def build_payload(
    *,
    passport_json: Path = PASSPORT_JSON,
    city_topic_json: Path = CITY_TOPIC_JSON,
    repair_pipeline_json: Path = REPAIR_PIPELINE_JSON,
    money_action_json: Path = MONEY_ACTION_JSON,
    watch_queue_json: Path = WATCH_QUEUE_JSON,
    helicopter_matrix_json: Path = HELICOPTER_MATRIX_JSON,
    entry_sim_json: Path = ENTRY_SIM_JSON,
    pre_heli_json: Path = PRE_HELI_JSON,
    pre_signal_journal_json: Path = PRE_SIGNAL_JOURNAL_JSON,
    paper_order_sim_json: Path = PAPER_ORDER_SIM_JSON,
    bucket_flip_sim_json: Path = BUCKET_FLIP_SIM_JSON,
    upper_no_corridor_json: Path = UPPER_NO_CORRIDOR_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    passport = read_json(passport_json)
    city_topic = read_json(city_topic_json)
    repair_pipeline = read_json(repair_pipeline_json)
    money_action = read_json(money_action_json)
    watch_queue = read_json(watch_queue_json)
    helicopter_matrix = read_json(helicopter_matrix_json)
    entry_sim = read_json(entry_sim_json)
    pre_heli = read_json(pre_heli_json)
    pre_signal_journal = read_json(pre_signal_journal_json)
    paper_order_sim = read_json(paper_order_sim_json)
    bucket_flip_sim = read_json(bucket_flip_sim_json)
    upper_no_corridor = read_json(upper_no_corridor_json)

    topic_map = best_repair_by_icao(city_topic)
    repair_map = best_repair_by_icao(repair_pipeline)
    money_map = best_money_by_icao(money_action)
    watch_counts = count_by_icao(watch_queue)
    matrix_counts = count_by_icao(helicopter_matrix, outcome_field="promotion_bucket")
    entry_counts = count_by_icao(entry_sim, outcome_field="outcome")
    pre_counts = count_by_icao(pre_heli, outcome_field="verdict")
    pre_journal_counts = count_by_icao(pre_signal_journal, outcome_field="outcome")
    paper_counts = count_by_icao(paper_order_sim, outcome_field="status")
    bucket_counts = count_by_icao(bucket_flip_sim, outcome_field="status")
    upper_counts = count_by_icao(upper_no_corridor, outcome_field="status")
    best_pre = best_by_score(pre_heli)

    out_rows: list[dict[str, Any]] = []
    active_icaos: set[str] = set()
    for row in rows(passport):
        icao = norm_icao(row)
        if not icao:
            continue
        active_icaos.add(icao)
        topic_row = topic_map.get(icao) or {}
        repair_row = repair_map.get(icao) or {}
        money_row = money_map.get(icao) or {}
        router_strategy = str(row.get("router_strategy") or "")
        money_action_value = str(money_row.get("action") or "")
        repair_lane = str(repair_row.get("lane") or "")
        phase = str(topic_row.get("phase") or "")

        evidence_count = sum(watch_counts.get(icao, Counter()).values()) + sum(matrix_counts.get(icao, Counter()).values())
        pre_count = sum(pre_counts.get(icao, Counter()).values()) + sum(pre_journal_counts.get(icao, Counter()).values())
        paper_count = sum(paper_counts.get(icao, Counter()).values()) + sum(bucket_counts.get(icao, Counter()).values())
        entry_count = sum(entry_counts.get(icao, Counter()).values()) + sum(upper_counts.get(icao, Counter()).values())
        lane = simulation_lane(router_strategy, money_action_value, repair_lane, phase, icao)
        status = coverage_status(
            lane=lane,
            router_strategy=router_strategy,
            money_action=money_action_value,
            evidence_count=evidence_count,
            pre_count=pre_count,
            paper_count=paper_count,
            entry_count=entry_count,
            rating=str(row.get("rating") or ""),
        )
        out_rows.append(
            {
                "icao": icao,
                "city": row.get("city"),
                "rating": row.get("rating"),
                "readiness": row.get("readiness"),
                "source_grade": row.get("source_grade"),
                "router_strategy": router_strategy,
                "topic_phase": phase,
                "repair_lane": repair_lane,
                "money_action": money_action_value,
                "money_score": money_row.get("score"),
                "simulation_lane": lane,
                "coverage_status": status,
                "evidence_rows": evidence_count,
                "pre_signal_rows": pre_count,
                "paper_sim_rows": paper_count,
                "entry_sim_rows": entry_count,
                "helicopters": int((watch_counts.get(icao, Counter()).get("helicopter", 0)) + sum(count for key, count in matrix_counts.get(icao, Counter()).items() if key in {"paper_first_candidate", "watch_priority", "watch_learning"})),
                "best_pre_signal_score": (best_pre.get(icao) or {}).get("score"),
                "best_pre_signal_verdict": (best_pre.get(icao) or {}).get("verdict"),
                "next_action": next_action(status, lane, money_row, repair_row),
            }
        )

    status_counts = Counter(str(row.get("coverage_status")) for row in out_rows)
    lane_counts = Counter(str(row.get("simulation_lane")) for row in out_rows)
    active_rows = list(out_rows)
    gap_rows = [row for row in active_rows if str(row.get("coverage_status", "")).startswith("gap_")]
    repair_rows = [row for row in active_rows if row.get("coverage_status") == "covered_repair_shadow"]
    money_rows = [row for row in active_rows if row.get("coverage_status") == "covered_money_pipeline"]
    forward_rows = [row for row in active_rows if safe_int(row.get("pre_signal_rows")) > 0 or safe_int(row.get("best_pre_signal_score")) > 0]
    archived_excluded = excluded_archive(repair_pipeline)

    out_rows.sort(
        key=lambda row: (
            str(row.get("coverage_status")),
            str(row.get("simulation_lane")),
            -safe_int(row.get("money_score")),
            -safe_int(row.get("helicopters")),
            str(row.get("icao")),
        )
    )
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "all_city_simulation_coverage_board",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": {
            "active_cities": len(active_rows),
            "total_rows_including_excluded": len(out_rows),
            "covered_for_simulation": len(active_rows) - len(gap_rows),
            "coverage_complete": len(gap_rows) == 0,
            "simulation_gaps": len(gap_rows),
            "repair_shadow": len(repair_rows),
            "money_pipeline": len(money_rows),
            "forward_signal_tracked": len(forward_rows),
            "excluded_archive_count": len(archived_excluded),
            "excluded_archive": archived_excluded,
            "by_coverage_status": dict(status_counts),
            "by_simulation_lane": dict(lane_counts),
            "gap_icaos": [row.get("icao") for row in gap_rows],
            "repair_icaos": [row.get("icao") for row in repair_rows[:20]],
            "money_pipeline_icaos": [row.get("icao") for row in money_rows[:20]],
            "top_next_actions": [
                {
                    "icao": row.get("icao"),
                    "coverage_status": row.get("coverage_status"),
                    "simulation_lane": row.get("simulation_lane"),
                    "next_action": row.get("next_action"),
                }
                for row in [*gap_rows, *repair_rows, *money_rows][:10]
            ],
        },
        "rows": out_rows,
        "source_paths": {
            "passport_json": str(passport_json),
            "city_topic_json": str(city_topic_json),
            "repair_pipeline_json": str(repair_pipeline_json),
            "money_action_json": str(money_action_json),
            "watch_queue_json": str(watch_queue_json),
            "helicopter_matrix_json": str(helicopter_matrix_json),
            "entry_sim_json": str(entry_sim_json),
            "pre_heli_json": str(pre_heli_json),
            "pre_signal_journal_json": str(pre_signal_journal_json),
            "paper_order_sim_json": str(paper_order_sim_json),
            "bucket_flip_sim_json": str(bucket_flip_sim_json),
            "upper_no_corridor_json": str(upper_no_corridor_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = summary(payload)
    lines = [
        "# All City Simulation Coverage Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only simulation coverage**. No orders, no live flags, no risk-limit changes.",
        "",
        "## Summary",
        "",
        f"- Active cities: **{s.get('active_cities')}**",
        f"- Covered for simulation/analysis: **{s.get('covered_for_simulation')}**",
        f"- Coverage complete: **{s.get('coverage_complete')}**",
        f"- Simulation gaps: **{s.get('simulation_gaps')}** `{s.get('gap_icaos')}`",
        f"- Repair shadow: **{s.get('repair_shadow')}** `{s.get('repair_icaos')}`",
        f"- Money pipeline: **{s.get('money_pipeline')}** `{s.get('money_pipeline_icaos')}`",
        f"- Forward signal tracked: **{s.get('forward_signal_tracked')}**",
        f"- Excluded archive: **{s.get('excluded_archive_count')}** `{s.get('excluded_archive')}`",
        f"- By coverage: `{s.get('by_coverage_status')}`",
        f"- By lane: `{s.get('by_simulation_lane')}`",
        "",
        "| ICAO | City | Rating | Strategy | Lane | Status | Evidence | Pre | Paper | Entry | Next action |",
        "|---:|---|---:|---|---|---|---:|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| `{icao}` | {city} | {rating} | {strategy} | {lane} | {status} | {evidence} | {pre} | {paper} | {entry} | {action} |".format(
                icao=row.get("icao"),
                city=row.get("city"),
                rating=row.get("rating"),
                strategy=row.get("router_strategy"),
                lane=row.get("simulation_lane"),
                status=row.get("coverage_status"),
                evidence=row.get("evidence_rows"),
                pre=row.get("pre_signal_rows"),
                paper=row.get("paper_sim_rows"),
                entry=row.get("entry_sim_rows"),
                action=row.get("next_action"),
            )
        )
    return "\n".join(lines) + "\n"


def write_csv(payload: Mapping[str, Any], path: Path) -> None:
    fields = [
        "icao",
        "city",
        "rating",
        "readiness",
        "source_grade",
        "router_strategy",
        "topic_phase",
        "repair_lane",
        "money_action",
        "money_score",
        "simulation_lane",
        "coverage_status",
        "evidence_rows",
        "pre_signal_rows",
        "paper_sim_rows",
        "entry_sim_rows",
        "helicopters",
        "best_pre_signal_score",
        "best_pre_signal_verdict",
        "next_action",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                writer.writerow({field: row.get(field) for field in fields})


def run_all_city_simulation_coverage_board(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload()
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(payload, output_csv)
    return payload


def main() -> int:
    payload = run_all_city_simulation_coverage_board()
    s = payload["summary"]
    print(
        "all_city_simulation_coverage_board "
        f"active={s['active_cities']} covered={s['covered_for_simulation']} "
        f"gaps={s['simulation_gaps']} lanes={s['by_simulation_lane']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
