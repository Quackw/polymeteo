#!/usr/bin/env python3
"""One board for closing the city-readiness topic.

The city topic is "closed" only when the base city layer is clean, runtime
source tails are either repaired or actively collecting clean samples, forward
evidence is being collected, and the money shortlist has concrete candidates.

Read-only: no live flags, no risk limits, no orders.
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
SOURCE_PASSPORT_JSON = ANALYSIS_DIR / "source_passport_backfill.json"
HARD_SOURCE_JSON = ANALYSIS_DIR / "thermal_core_hard_source_drilldown.json"
RUNTIME_PROGRESS_JSON = ANALYSIS_DIR / "source_runtime_repair_progress.json"
RUNTIME_CLEARANCE_JSON = ANALYSIS_DIR / "source_runtime_repair_clearance_review.json"
QUEUE_JSON = ANALYSIS_DIR / "weather_core_watch_evidence_queue.json"
PRE_JSON = ANALYSIS_DIR / "weather_core_pre_helicopter_detector.json"
MONEY_ACTION_JSON = ANALYSIS_DIR / "money_promotion_action_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "city_topic_closure_board.json"
OUTPUT_MD = ANALYSIS_DIR / "city_topic_closure_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "city_topic_closure_board.csv"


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
    data = payload.get("rows")
    return [row for row in data if isinstance(row, Mapping)] if isinstance(data, list) else []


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


def by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = norm_icao(row)
        if icao:
            out[icao] = row
    return out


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


def best_pre_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = norm_icao(row)
        if not icao:
            continue
        current = out.get(icao)
        if current is None or safe_int(row.get("score")) > safe_int(current.get("score")):
            out[icao] = row
    return out


def best_money_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    rank = {"manual_package_review": 0, "wait_forward_signal": 1, "paper_rehearsal": 2, "blocked_repair": 3}
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = norm_icao(row)
        if not icao:
            continue
        current = out.get(icao)
        row_key = (rank.get(str(row.get("action") or ""), 9), -safe_int(row.get("score")))
        cur_key = (rank.get(str((current or {}).get("action") or ""), 9), -safe_int((current or {}).get("score")))
        if current is None or row_key < cur_key:
            out[icao] = row
    return out


def hard_source_icaos(payload: Mapping[str, Any]) -> set[str]:
    s = summary(payload)
    return {str(item).upper() for item in s.get("hard_source_icaos") or [] if str(item)}


def base_closed(passport: Mapping[str, Any], source: Mapping[str, Any], hard: Mapping[str, Any]) -> tuple[bool, list[str]]:
    p = summary(passport)
    s = summary(source)
    rating_counts = p.get("by_rating") if isinstance(p.get("by_rating"), Mapping) else {}
    router_counts = p.get("by_router_strategy") if isinstance(p.get("by_router_strategy"), Mapping) else {}
    blockers: list[str] = []
    if safe_int(rating_counts.get("D")):
        blockers.append("rating_D_present")
    if safe_int(rating_counts.get("U")):
        blockers.append("rating_U_present")
    if safe_int(router_counts.get("none")):
        blockers.append("router_strategy_none_present")
    if safe_int(s.get("mismatches")):
        blockers.append("settlement_mismatches_present")
    if safe_int(summary(hard).get("hard_source_city_count")) or hard_source_icaos(hard):
        blockers.append("hard_source_p0_present")
    return (not blockers, blockers)


def city_phase(
    row: Mapping[str, Any],
    runtime: Mapping[str, Any] | None,
    clearance: Mapping[str, Any] | None,
    money: Mapping[str, Any] | None,
    queue: Mapping[str, int],
    pre: Mapping[str, Any] | None,
) -> str:
    if clearance and str(clearance.get("clearance_verdict") or "") in {"clear_to_watch", "clear_to_watch_with_evidence_note"}:
        return "repair_clearance_review"
    if runtime and str(runtime.get("repair_status") or "") == "still_blocked":
        return "runtime_repair"
    if runtime and str(runtime.get("repair_status") or "") in {"collecting_clean_samples", "evidence_ready_for_review"}:
        return "runtime_clean_sample_collection"
    if money and str(money.get("action") or "") == "manual_package_review":
        return "manual_money_shortlist"
    if money and str(money.get("action") or "") == "wait_forward_signal":
        return "wait_forward_signal"
    if pre and str(pre.get("verdict") or "") in {"pre_helicopter_rehearsal_candidate", "pre_helicopter_watch"}:
        return "active_forward_watch"
    if queue.get("helicopters", 0) or queue.get("pending_or_developing", 0):
        return "evidence_watch"
    return "normal_watch"


def next_action_for(phase: str, runtime: Mapping[str, Any] | None, clearance: Mapping[str, Any] | None, money: Mapping[str, Any] | None) -> str:
    if phase == "repair_clearance_review":
        return str((clearance or {}).get("next_action") or "review and clear from repair to normal watch")
    if phase == "runtime_repair":
        return str((runtime or {}).get("next_action") or "repair runtime source tail")
    if phase == "runtime_clean_sample_collection":
        return "keep collecting clean runtime samples until required count"
    if phase == "manual_money_shortlist":
        return "review manual micro package; no auto-money without final gate"
    if phase == "wait_forward_signal":
        return str((money or {}).get("next_action") or "wait for forward-clean signal before money")
    if phase == "active_forward_watch":
        return "track pre-helicopter signal and score future quote path"
    if phase == "evidence_watch":
        return "collect closeout and forward evidence"
    return "normal monitoring"


def build_payload(
    *,
    passport_json: Path = PASSPORT_JSON,
    source_passport_json: Path = SOURCE_PASSPORT_JSON,
    hard_source_json: Path = HARD_SOURCE_JSON,
    runtime_progress_json: Path = RUNTIME_PROGRESS_JSON,
    runtime_clearance_json: Path = RUNTIME_CLEARANCE_JSON,
    queue_json: Path = QUEUE_JSON,
    pre_json: Path = PRE_JSON,
    money_action_json: Path = MONEY_ACTION_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    passport = read_json(passport_json)
    source = read_json(source_passport_json)
    hard = read_json(hard_source_json)
    runtime = read_json(runtime_progress_json)
    clearance = read_json(runtime_clearance_json)
    queue = read_json(queue_json)
    pre = read_json(pre_json)
    money = read_json(money_action_json)

    runtime_map = by_icao(runtime)
    clearance_map = by_icao(clearance)
    queue_map = queue_counts(queue)
    pre_map = best_pre_by_icao(pre)
    money_map = best_money_by_icao(money)
    base_ok, base_blockers = base_closed(passport, source, hard)

    out_rows: list[dict[str, Any]] = []
    for row in rows(passport):
        icao = norm_icao(row)
        if not icao:
            continue
        runtime_row = runtime_map.get(icao)
        clearance_row = clearance_map.get(icao)
        money_row = money_map.get(icao)
        queue_row = queue_map.get(icao, {"helicopters": 0, "died": 0, "pending_or_developing": 0})
        pre_row = pre_map.get(icao)
        phase = city_phase(row, runtime_row, clearance_row, money_row, queue_row, pre_row)
        out_rows.append(
            {
                "icao": icao,
                "city": row.get("city"),
                "rating": row.get("rating"),
                "readiness": row.get("readiness"),
                "router_strategy": row.get("router_strategy"),
                "phase": phase,
                "runtime_repair_status": (runtime_row or {}).get("repair_status"),
                "runtime_clearance_verdict": (clearance_row or {}).get("clearance_verdict"),
                "runtime_clean_samples": (runtime_row or {}).get("consecutive_pass"),
                "runtime_required_samples": (runtime_row or {}).get("required_clean_samples"),
                "helicopters": queue_row.get("helicopters", 0),
                "pending_or_developing": queue_row.get("pending_or_developing", 0),
                "pre_helicopter_score": (pre_row or {}).get("score"),
                "pre_helicopter_verdict": (pre_row or {}).get("verdict"),
                "money_action": (money_row or {}).get("action"),
                "money_strategy": (money_row or {}).get("strategy"),
                "money_score": (money_row or {}).get("score"),
                "next_action": next_action_for(phase, runtime_row, clearance_row, money_row),
            }
        )
    phase_counts = Counter(str(row.get("phase")) for row in out_rows)
    money_shortlist = [row for row in out_rows if row.get("phase") == "manual_money_shortlist"]
    wait_forward = [row for row in out_rows if row.get("phase") == "wait_forward_signal"]
    runtime_blocked = [row for row in out_rows if row.get("phase") == "runtime_repair"]
    clearance_review = [row for row in out_rows if row.get("phase") == "repair_clearance_review"]
    productive_closed = base_ok and not runtime_blocked and bool(money_shortlist or wait_forward)
    out_rows.sort(key=lambda row: (str(row.get("phase")), -(safe_int(row.get("money_score"))), -(safe_int(row.get("helicopters"))), str(row.get("icao"))))
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "city_topic_closure_board",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": {
            "cities": len(out_rows),
            "base_layer_closed": base_ok,
            "base_blockers": base_blockers,
            "operationally_closed": productive_closed,
            "by_phase": dict(phase_counts),
            "runtime_repair_icaos": [row.get("icao") for row in runtime_blocked],
            "repair_clearance_review_icaos": [row.get("icao") for row in clearance_review],
            "manual_money_shortlist": [row.get("icao") for row in money_shortlist[:10]],
            "wait_forward_signal": [row.get("icao") for row in wait_forward[:10]],
            "top_next_actions": [
                {"icao": row.get("icao"), "phase": row.get("phase"), "next_action": row.get("next_action")}
                for row in [*runtime_blocked, *clearance_review, *wait_forward, *money_shortlist][:8]
            ],
        },
        "rows": out_rows,
        "source_paths": {
            "passport_json": str(passport_json),
            "source_passport_json": str(source_passport_json),
            "hard_source_json": str(hard_source_json),
            "runtime_progress_json": str(runtime_progress_json),
            "runtime_clearance_json": str(runtime_clearance_json),
            "queue_json": str(queue_json),
            "pre_json": str(pre_json),
            "money_action_json": str(money_action_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = summary(payload)
    lines = [
        "# City Topic Closure Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only city closure board**. No orders, no live flags, no risk-limit changes.",
        "",
        "## Summary",
        "",
        f"- Cities: **{s.get('cities')}**",
        f"- Base layer closed: **{s.get('base_layer_closed')}** `{s.get('base_blockers')}`",
        f"- Operationally closed: **{s.get('operationally_closed')}**",
        f"- By phase: `{s.get('by_phase')}`",
        f"- Runtime repair ICAOs: `{s.get('runtime_repair_icaos')}`",
        f"- Repair clearance review ICAOs: `{s.get('repair_clearance_review_icaos')}`",
        f"- Manual money shortlist: `{s.get('manual_money_shortlist')}`",
        f"- Wait forward signal: `{s.get('wait_forward_signal')}`",
        "",
        "| ICAO | City | Rating | Strategy | Phase | Runtime samples | Helicopters | Pre score | Money action | Next action |",
        "|---:|---|---:|---|---|---:|---:|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| `{icao}` | {city} | {rating} | {strategy} | {phase} | {sample}/{required} | {heli} | {pre} | {money} | {action} |".format(
                icao=row.get("icao"),
                city=row.get("city"),
                rating=row.get("rating"),
                strategy=row.get("router_strategy"),
                phase=row.get("phase"),
                sample=row.get("runtime_clean_samples"),
                required=row.get("runtime_required_samples"),
                heli=row.get("helicopters"),
                pre=row.get("pre_helicopter_score"),
                money=row.get("money_action"),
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
        "router_strategy",
        "phase",
        "runtime_repair_status",
        "runtime_clearance_verdict",
        "runtime_clean_samples",
        "runtime_required_samples",
        "helicopters",
        "pending_or_developing",
        "pre_helicopter_score",
        "pre_helicopter_verdict",
        "money_action",
        "money_strategy",
        "money_score",
        "next_action",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                writer.writerow({field: row.get(field) for field in fields})


def run_city_topic_closure_board(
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
    payload = run_city_topic_closure_board()
    s = payload["summary"]
    print(
        "city_topic_closure_board "
        f"cities={s['cities']} base_closed={s['base_layer_closed']} "
        f"phases={s['by_phase']} runtime_repair={s['runtime_repair_icaos']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
