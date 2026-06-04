#!/usr/bin/env python3
"""Audit why current signals do not become manual micro packages.

This board is intentionally read-only. It joins the current money/execution
boards and classifies blockers into practical repair lanes:

- source_city: source grade, city repair, stale/blocked source issues
- ladder: local bucket ladder/quote shape problems
- price_timing: after-fact, too-expensive, or late heating/timing
- forward_signal: missing current pre-signal, lift, or forward-clean proof
- core_strategy: core/strategy disagreement or missing bucket linkage
- history_quality: historical pair/PnL/sample quality blockers

It never enables live, changes risk limits, or sends orders.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
EXECUTION_JSON = ANALYSIS_DIR / "execution_money_readiness_board.json"
STRATEGY_DECISION_JSON = ANALYSIS_DIR / "strategy_decision_board.json"
PRE_HELICOPTER_JSON = ANALYSIS_DIR / "weather_core_pre_helicopter_detector.json"
FORWARD_MONITOR_JSON = ANALYSIS_DIR / "strategy_forward_monitor.json"
CORE_ALIGNMENT_JSON = ANALYSIS_DIR / "core_strategy_city_alignment_board.json"
CITY_MONEY_JSON = ANALYSIS_DIR / "city_money_readiness_board.json"
QUEUE_JSON = ANALYSIS_DIR / "weather_core_watch_evidence_queue.json"

OUTPUT_JSON = ANALYSIS_DIR / "money_blocker_audit_board.json"
OUTPUT_MD = ANALYSIS_DIR / "money_blocker_audit_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "money_blocker_audit_board.csv"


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


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def listify(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    if value in (None, ""):
        return []
    return [part.strip() for part in str(value).replace(";", "|").split("|") if part.strip()]


def bucket_of(row: Mapping[str, Any]) -> float | None:
    bucket = safe_float(row.get("bucket") or row.get("bucket_c") or row.get("sample_bucket_c"))
    return round(bucket, 6) if bucket is not None else None


def row_key(row: Mapping[str, Any]) -> tuple[str, str, str, float | None]:
    return (
        str(row.get("icao") or "").upper(),
        str(row.get("strategy") or ""),
        str(row.get("side") or "").upper(),
        bucket_of(row),
    )


def pair_key(row: Mapping[str, Any]) -> tuple[str, str, str]:
    return (
        str(row.get("icao") or "").upper(),
        str(row.get("strategy") or ""),
        str(row.get("side") or "").upper(),
    )


def first_nonempty(*values: Any) -> Any:
    for value in values:
        if value not in (None, "", [], {}):
            return value
    return None


def index_exact(payload: Mapping[str, Any]) -> dict[tuple[str, str, str, float | None], Mapping[str, Any]]:
    out: dict[tuple[str, str, str, float | None], Mapping[str, Any]] = {}
    for row in rows(payload):
        key = row_key(row)
        if key[0] and key[1] and key[2]:
            out[key] = row
    return out


def index_pair(payload: Mapping[str, Any]) -> dict[tuple[str, str, str], Mapping[str, Any]]:
    out: dict[tuple[str, str, str], Mapping[str, Any]] = {}
    for row in rows(payload):
        key = pair_key(row)
        if key[0] and key[1] and key[2]:
            out[key] = row
    return out


def city_index(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").upper()
        if icao:
            out[icao] = row
    return out


def match(
    base: Mapping[str, Any],
    exact: Mapping[tuple[str, str, str, float | None], Mapping[str, Any]],
    pair: Mapping[tuple[str, str, str], Mapping[str, Any]],
) -> Mapping[str, Any] | None:
    return exact.get(row_key(base)) or pair.get(pair_key(base))


def blocker_category(blocker: str) -> str:
    b = blocker.lower()
    if any(token in b for token in ("source", "city_money", "repair_lane", "source_grade", "mismatch")):
        return "source_city"
    if any(token in b for token in ("ladder", "target_quote", "bucket_ladder", "quote_coverage")):
        return "ladder"
    if any(token in b for token in ("after_fact", "winner_neighbor_afterfact", "late", "too_high", "above_rehearsal", "timing_heating", "spent")):
        return "price_timing"
    if any(token in b for token in ("missing_current_pre", "missing_current_forward", "not_lifting", "forward:", "pre_signal", "fresh_quote", "quote_stale", "stale")):
        return "forward_signal"
    if any(token in b for token in ("core_conflict", "core_probability", "without_core", "bucket_core_link")):
        return "core_strategy"
    if any(token in b for token in ("historical_pair", "win_rate", "pnl", "dead", "sample", "missing_best_entry", "primary_buyable")):
        return "history_quality"
    if any(token in b for token in ("strategy_decision", "filter", "playbook", "status:blocked", "not_paper_live_rehearsal")):
        return "strategy_filter"
    return "other"


def hard_blocker(blocker: str) -> bool:
    b = blocker.lower()
    return any(
        token in b
        for token in (
            "after_fact",
            "winner_neighbor_afterfact",
            "price_too_high",
            "source_not_ready:d",
            "source_grade:d",
            "city_money_status:blocked",
            "core_conflicts_strategy",
            "missing_fresh_quote",
            "quote_stale",
        )
    )


def maybe_too_strict(blocker: str, *, price: float | None, recent_move: float | None, source_grade: str) -> bool:
    b = blocker.lower()
    good_price = price is not None and price <= 0.30
    good_lift = recent_move is not None and recent_move >= 0.05
    if "ladder_shape_not_local" in b and (good_price or good_lift):
        return True
    if "historical_pair_blocked_for_money" in b and good_price and good_lift:
        return True
    if ("source_grade:c" in b or "source_not_ready:c" in b) and good_price and good_lift:
        return True
    if "price_above_rehearsal_band" in b and price is not None and price <= 0.30 and good_lift:
        return True
    if "price_low_but_not_lifting_yet" in b and good_price:
        return True
    return source_grade == "C" and good_price and good_lift and "source" in b


def collect_blockers(*matched_rows: Mapping[str, Any] | None) -> list[str]:
    blockers: list[str] = []
    for row in matched_rows:
        if not row:
            continue
        blockers.extend(listify(row.get("blockers")))
        for key in ("money_blockers", "strategy_money_blockers", "hard_blockers", "micro_live_corridor_blockers"):
            blockers.extend(listify(row.get(key)))
        verdict = str(row.get("verdict") or row.get("decision") or row.get("monitor_status") or "")
        if verdict in {"blocked_pre_helicopter", "blocked_by_source", "blocked_by_late_price", "blocked_by_strategy_rule"}:
            blockers.append(f"status:{verdict}")
        alignment = str(row.get("alignment") or "")
        if alignment in {"core_conflicts_strategy", "source_blocks_alignment", "strategy_without_core", "strategy_without_bucket_core_link", "late_or_after_fact"}:
            blockers.append(alignment)
    return sorted(set(blockers))


def current_price(*matched_rows: Mapping[str, Any] | None) -> float | None:
    for row in matched_rows:
        if not row:
            continue
        value = safe_float(
            first_nonempty(
                row.get("current_price"),
                row.get("price"),
                row.get("strategy_price"),
                row.get("pre_price"),
                row.get("entry_price_used"),
            )
        )
        if value is not None:
            return value
    return None


def recent_move(*matched_rows: Mapping[str, Any] | None) -> float | None:
    for row in matched_rows:
        if not row:
            continue
        value = safe_float(first_nonempty(row.get("recent_move"), row.get("move"), row.get("move_from_entry_to_max")))
        if value is not None:
            return value
    return None


def status_from_rows(
    execution: Mapping[str, Any] | None,
    decision: Mapping[str, Any] | None,
    pre: Mapping[str, Any] | None,
    forward: Mapping[str, Any] | None,
) -> str:
    if execution and execution.get("money_status"):
        return str(execution.get("money_status"))
    decision_name = str((decision or {}).get("decision") or "")
    pre_verdict = str((pre or {}).get("verdict") or "")
    forward_status = str((forward or {}).get("monitor_status") or "")
    if decision_name == "manual_micro_candidate":
        return "manual_micro_review"
    if decision_name == "paper_rehearsal" or pre_verdict == "pre_helicopter_rehearsal_candidate":
        return "paper_rehearsal"
    if decision_name == "watch_only" or pre_verdict == "pre_helicopter_watch" or forward_status == "partial_lift_watch":
        return "watch_only"
    if decision_name == "lesson_only" or forward_status in {"too_late_after_fact", "died_or_blocked"}:
        return "lesson_only"
    return "blocked"


def near_money_score(
    *,
    status: str,
    price: float | None,
    move: float | None,
    source_grade: str,
    hard_count: int,
    maybe_strict_count: int,
    blocker_count: int,
) -> int:
    score = {
        "manual_micro_ready": 100,
        "manual_micro_review": 85,
        "paper_rehearsal": 70,
        "watch_only": 55,
        "lesson_only": 25,
        "blocked": 10,
    }.get(status, 10)
    if price is not None:
        if 0.01 <= price <= 0.22:
            score += 15
        elif price <= 0.30:
            score += 8
        elif price >= 0.80:
            score -= 30
        elif price > 0.35:
            score -= 15
    if move is not None:
        if move >= 0.10:
            score += 12
        elif move >= 0.04:
            score += 6
    if source_grade in {"A", "B"}:
        score += 8
    elif source_grade == "C":
        score -= 4
    elif source_grade == "D":
        score -= 20
    score -= hard_count * 18
    score -= max(0, blocker_count - maybe_strict_count) * 3
    score += maybe_strict_count * 3
    return max(0, min(100, score))


def next_repair(category: str, maybe_strict: Sequence[str], hard: Sequence[str]) -> str:
    if category == "source_city":
        return "repair_source_or_city_money_status"
    if hard:
        return "respect_hard_blocker"
    if maybe_strict:
        return "review_too_strict_filter"
    if category == "ladder":
        return "inspect_ladder_shape_vs_actual_quote_path"
    if category == "price_timing":
        return "catch_earlier_or_mark_after_fact_lesson"
    if category == "forward_signal":
        return "wait_for_fresh_lift_or_forward_clean"
    if category == "core_strategy":
        return "repair_core_strategy_bucket_link"
    if category == "history_quality":
        return "keep_paper_until_pair_history_improves"
    return "keep_watch_and_collect_evidence"


def build_audit_row(
    base: Mapping[str, Any],
    *,
    execution: Mapping[str, Any] | None,
    decision: Mapping[str, Any] | None,
    pre: Mapping[str, Any] | None,
    forward: Mapping[str, Any] | None,
    alignment: Mapping[str, Any] | None,
    city: Mapping[str, Any] | None,
) -> dict[str, Any]:
    price = current_price(pre, forward, decision, execution, base)
    move = recent_move(pre, forward, execution, base)
    source_grade = str(first_nonempty((pre or {}).get("source_grade"), (alignment or {}).get("source_grade"), (city or {}).get("source_grade"), "") or "").upper()
    blockers = collect_blockers(execution, decision, pre, forward, alignment, city)
    categories = Counter(blocker_category(blocker) for blocker in blockers)
    hard = [blocker for blocker in blockers if hard_blocker(blocker)]
    maybe_strict = [blocker for blocker in blockers if maybe_too_strict(blocker, price=price, recent_move=move, source_grade=source_grade)]
    fair = [blocker for blocker in blockers if blocker not in maybe_strict]
    primary_category = categories.most_common(1)[0][0] if categories else "none"
    status = status_from_rows(execution, decision, pre, forward)
    score = near_money_score(
        status=status,
        price=price,
        move=move,
        source_grade=source_grade,
        hard_count=len(hard),
        maybe_strict_count=len(maybe_strict),
        blocker_count=len(blockers),
    )
    return {
        "icao": str(base.get("icao") or "").upper(),
        "city": first_nonempty(base.get("city"), (pre or {}).get("city"), (decision or {}).get("city"), (alignment or {}).get("city")),
        "local_date": first_nonempty(base.get("local_date"), (pre or {}).get("local_date"), (decision or {}).get("local_date")),
        "strategy": str(base.get("strategy") or ""),
        "side": str(base.get("side") or "").upper(),
        "bucket": bucket_of(base),
        "money_status": status,
        "near_money_score": score,
        "primary_blocker_category": primary_category,
        "blocker_categories": dict(categories),
        "current_price": round(price, 4) if price is not None else None,
        "recent_move": round(move, 4) if move is not None else None,
        "source_grade": source_grade or None,
        "decision": (decision or {}).get("decision"),
        "pre_verdict": (pre or {}).get("verdict"),
        "forward_status": (forward or {}).get("monitor_status"),
        "alignment": (alignment or {}).get("alignment"),
        "city_money_status": (city or {}).get("money_status") or (city or {}).get("status"),
        "hard_blockers": hard,
        "maybe_too_strict_blockers": maybe_strict,
        "fair_blockers": fair,
        "blockers": blockers,
        "next_repair": next_repair(primary_category, maybe_strict, hard),
        "money_allowed_by_this_report": False,
        "real_orders_sent": 0,
        "live_flags_changed": False,
    }


def base_candidates(*payloads: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    by_key: dict[tuple[str, str, str, float | None], Mapping[str, Any]] = {}
    for payload in payloads:
        for row in rows(payload):
            key = row_key(row)
            if not key[0] or not key[1] or not key[2]:
                continue
            by_key.setdefault(key, row)
    return list(by_key.values())


def summarize(audit_rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    by_status = Counter(str(row.get("money_status")) for row in audit_rows)
    by_category = Counter(str(row.get("primary_blocker_category")) for row in audit_rows)
    blocker_counter: Counter[str] = Counter()
    maybe_counter: Counter[str] = Counter()
    hard_counter: Counter[str] = Counter()
    for row in audit_rows:
        blocker_counter.update(str(item) for item in row.get("blockers") or [])
        maybe_counter.update(str(item) for item in row.get("maybe_too_strict_blockers") or [])
        hard_counter.update(str(item) for item in row.get("hard_blockers") or [])
    near = sorted(
        audit_rows,
        key=lambda row: (
            -(safe_float(row.get("near_money_score"), 0.0) or 0.0),
            len(row.get("hard_blockers") or []),
            str(row.get("icao")),
        ),
    )[:8]
    return {
        "rows": len(audit_rows),
        "manual_micro_ready": by_status.get("manual_micro_ready", 0),
        "manual_micro_review": by_status.get("manual_micro_review", 0),
        "paper_rehearsal": by_status.get("paper_rehearsal", 0),
        "watch_only": by_status.get("watch_only", 0),
        "lesson_only": by_status.get("lesson_only", 0),
        "blocked": by_status.get("blocked", 0),
        "by_status": dict(by_status),
        "by_primary_blocker_category": dict(by_category),
        "top_blockers": dict(blocker_counter.most_common(15)),
        "top_hard_blockers": dict(hard_counter.most_common(10)),
        "top_maybe_too_strict_blockers": dict(maybe_counter.most_common(10)),
        "closest_to_manual_micro": [
            {
                "icao": row.get("icao"),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "bucket": row.get("bucket"),
                "status": row.get("money_status"),
                "score": row.get("near_money_score"),
                "price": row.get("current_price"),
                "move": row.get("recent_move"),
                "primary_blocker": row.get("primary_blocker_category"),
                "next_repair": row.get("next_repair"),
            }
            for row in near
        ],
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Money Blocker Audit Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only blocker audit**. No orders, no live flags, no risk-limit changes.",
        "",
        "## Summary",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- Manual micro ready: **{summary.get('manual_micro_ready')}**",
        f"- Manual micro review: **{summary.get('manual_micro_review')}**",
        f"- Paper rehearsal: **{summary.get('paper_rehearsal')}**",
        f"- Watch only: **{summary.get('watch_only')}**",
        f"- Main blocker categories: `{summary.get('by_primary_blocker_category')}`",
        f"- Top blockers: `{summary.get('top_blockers')}`",
        f"- Maybe too strict: `{summary.get('top_maybe_too_strict_blockers')}`",
        "",
        "## Closest To Manual Micro",
        "",
        "| Score | Status | City | Strategy | Bucket | Price | Move | Main Blocker | Next Repair |",
        "|---:|---|---|---|---:|---:|---:|---|---|",
    ]
    for row in summary.get("closest_to_manual_micro") or []:
        lines.append(
            f"| {row.get('score')} | {row.get('status')} | {row.get('icao')} | {row.get('strategy')} {row.get('side')} | "
            f"{row.get('bucket')} | {row.get('price')} | {row.get('move')} | {row.get('primary_blocker')} | {row.get('next_repair')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, audit_rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "icao",
        "city",
        "local_date",
        "strategy",
        "side",
        "bucket",
        "money_status",
        "near_money_score",
        "primary_blocker_category",
        "current_price",
        "recent_move",
        "source_grade",
        "decision",
        "pre_verdict",
        "forward_status",
        "alignment",
        "city_money_status",
        "next_repair",
        "hard_blockers",
        "maybe_too_strict_blockers",
        "blockers",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in audit_rows:
            flat = dict(row)
            for key in ("hard_blockers", "maybe_too_strict_blockers", "blockers"):
                flat[key] = "|".join(str(item) for item in flat.get(key) or [])
            writer.writerow(flat)


def build_payload(
    *,
    execution_json: Path = EXECUTION_JSON,
    strategy_decision_json: Path = STRATEGY_DECISION_JSON,
    pre_helicopter_json: Path = PRE_HELICOPTER_JSON,
    forward_monitor_json: Path = FORWARD_MONITOR_JSON,
    core_alignment_json: Path = CORE_ALIGNMENT_JSON,
    city_money_json: Path = CITY_MONEY_JSON,
    queue_json: Path = QUEUE_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    execution_payload = read_json(execution_json)
    decision_payload = read_json(strategy_decision_json)
    pre_payload = read_json(pre_helicopter_json)
    forward_payload = read_json(forward_monitor_json)
    alignment_payload = read_json(core_alignment_json)
    city_payload = read_json(city_money_json)
    queue_payload = read_json(queue_json)

    decision_exact, decision_pair = index_exact(decision_payload), index_pair(decision_payload)
    pre_exact, pre_pair = index_exact(pre_payload), index_pair(pre_payload)
    forward_exact, forward_pair = index_exact(forward_payload), index_pair(forward_payload)
    alignment_exact, alignment_pair = index_exact(alignment_payload), index_pair(alignment_payload)
    city_by_icao = city_index(city_payload)

    candidates = base_candidates(execution_payload, decision_payload, pre_payload, forward_payload, alignment_payload)
    audit_rows = []
    for candidate in candidates:
        execution = candidate if candidate in rows(execution_payload) else match(candidate, index_exact(execution_payload), index_pair(execution_payload))
        decision = match(candidate, decision_exact, decision_pair)
        pre = match(candidate, pre_exact, pre_pair)
        forward = match(candidate, forward_exact, forward_pair)
        alignment = match(candidate, alignment_exact, alignment_pair)
        city = city_by_icao.get(str(candidate.get("icao") or "").upper())
        audit_rows.append(
            build_audit_row(
                candidate,
                execution=execution,
                decision=decision,
                pre=pre,
                forward=forward,
                alignment=alignment,
                city=city,
            )
        )
    audit_rows.sort(
        key=lambda row: (
            -(safe_float(row.get("near_money_score"), 0.0) or 0.0),
            len(row.get("hard_blockers") or []),
            str(row.get("primary_blocker_category")),
            str(row.get("icao")),
        )
    )
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "money_blocker_audit_board",
        "read_only": True,
        "money_allowed_by_this_report": False,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": summarize(audit_rows),
        "rows": audit_rows,
        "source_paths": {
            "execution_json": str(execution_json),
            "strategy_decision_json": str(strategy_decision_json),
            "pre_helicopter_json": str(pre_helicopter_json),
            "forward_monitor_json": str(forward_monitor_json),
            "core_alignment_json": str(core_alignment_json),
            "city_money_json": str(city_money_json),
            "queue_json": str(queue_json),
        },
        "source_summaries": {
            "queue": read_json(queue_json).get("summary", {}),
            "pre_helicopter": read_json(pre_helicopter_json).get("summary", {}),
            "decision": read_json(strategy_decision_json).get("summary", {}),
        },
    }


def run_money_blocker_audit_board(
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


def main() -> None:
    payload = run_money_blocker_audit_board()
    summary = payload.get("summary", {})
    print(
        "money_blocker_audit_board "
        f"rows={summary.get('rows')} ready={summary.get('manual_micro_ready')} "
        f"review={summary.get('manual_micro_review')} paper={summary.get('paper_rehearsal')} "
        f"watch={summary.get('watch_only')}"
    )


if __name__ == "__main__":
    main()
