#!/usr/bin/env python3
"""Build a focused money case review for selected cities.

This is a read-only operator report. It does not create signals, alter risk
limits, or place orders. The goal is to explain why a recent city/bucket did or
did not become a manual micro package.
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
PRE_HELICOPTER_JSON = ANALYSIS_DIR / "weather_core_pre_helicopter_detector.json"
FORWARD_MONITOR_JSON = ANALYSIS_DIR / "strategy_forward_monitor.json"
LADDER_DRILLDOWN_JSON = ANALYSIS_DIR / "ladder_lift_drilldown_board.json"
MONEY_BLOCKER_JSON = ANALYSIS_DIR / "money_blocker_audit_board.json"
CORE_ALIGNMENT_JSON = ANALYSIS_DIR / "core_strategy_city_alignment_board.json"
QUEUE_JSON = ANALYSIS_DIR / "weather_core_watch_evidence_queue.json"

OUTPUT_JSON = ANALYSIS_DIR / "money_case_review.json"
OUTPUT_MD = ANALYSIS_DIR / "money_case_review.md"
OUTPUT_CSV = ANALYSIS_DIR / "money_case_review.csv"

DEFAULT_TARGETS = ("RKPK", "WSSS", "ZUUU", "WMKK")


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


def bucket_of(row: Mapping[str, Any]) -> float | None:
    bucket = safe_float(row.get("bucket") or row.get("bucket_c") or row.get("sample_bucket_c"))
    return round(bucket, 6) if bucket is not None else None


def listify(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    if value in (None, ""):
        return []
    return [part.strip() for part in str(value).replace(";", "|").split("|") if part.strip()]


def row_icao(row: Mapping[str, Any]) -> str:
    return str(row.get("icao") or row.get("city") or "").upper()


def key(row: Mapping[str, Any]) -> tuple[str, str, str, float | None]:
    return (
        row_icao(row),
        str(row.get("strategy") or ""),
        str(row.get("side") or "").upper(),
        bucket_of(row),
    )


def index_exact(payload: Mapping[str, Any]) -> dict[tuple[str, str, str, float | None], Mapping[str, Any]]:
    out: dict[tuple[str, str, str, float | None], Mapping[str, Any]] = {}
    for row in rows(payload):
        row_key = key(row)
        if row_key[0] and row_key[1] and row_key[2]:
            out[row_key] = row
    return out


def rows_for(payload: Mapping[str, Any], targets: set[str]) -> list[Mapping[str, Any]]:
    return [row for row in rows(payload) if row_icao(row) in targets]


def blockers_of(*source_rows: Mapping[str, Any] | None) -> list[str]:
    blockers: list[str] = []
    for row in source_rows:
        if not row:
            continue
        blockers.extend(listify(row.get("blockers")))
        for field in ("money_blockers", "strategy_money_blockers", "hard_blockers"):
            blockers.extend(listify(row.get(field)))
        verdict = str(row.get("verdict") or row.get("decision") or row.get("monitor_status") or "")
        if verdict.startswith("blocked"):
            blockers.append(f"status:{verdict}")
        alignment = str(row.get("alignment") or "")
        if alignment in {"late_or_after_fact", "source_blocks_alignment", "core_conflicts_strategy", "strategy_without_core"}:
            blockers.append(alignment)
    return sorted(set(blockers))


def classify_case(
    row: Mapping[str, Any],
    blockers: Sequence[str],
    ladder_row: Mapping[str, Any] | None,
    forward_row: Mapping[str, Any] | None,
) -> tuple[str, str]:
    text = " | ".join(blockers).lower()
    price = safe_float(row.get("current_price") or row.get("price") or row.get("entry_price"))
    move = safe_float(row.get("recent_move") or row.get("move"))
    drilldown = str((ladder_row or {}).get("drilldown_status") or "")
    forward_status = str((forward_row or {}).get("monitor_status") or row.get("monitor_status") or "")
    if "after_fact" in text or (price is not None and price >= 0.80):
        return "too_late_after_fact", "do_not_buy; use as lesson for earlier detection"
    if "source_not_ready:d" in text or "source_grade:d" in text:
        return "fair_source_block", "repair source before any money decision"
    if forward_status == "forward_clean_candidate" and price is not None and price > 0.35:
        return "forward_clean_but_entry_too_high", "do not chase; use as missed-entry lesson and wait for next cheap forward-clean"
    if "historical_pair_blocked_for_money" in text:
        return "history_or_pair_not_money_ready", "keep in paper until pair history improves"
    if "price_above_rehearsal_band" in text:
        return "entry_price_too_high_for_rehearsal", "wait for cheaper early entry or stronger forward-clean proof"
    if drilldown == "watch_for_lift_confirmation":
        return "cheap_but_waiting_for_lift", "watch; do not prepare manual micro yet"
    if price is not None and price <= 0.25 and move is not None and move >= 0.05:
        return "fresh_candidate_review", "eligible for manual review only if core+strategy stays aligned"
    return "no_manual_micro_edge_yet", "wait for fresh low-price lift with core confirmation"


def best_queue_snapshot(queue_rows: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    queue = list(queue_rows)
    if not queue:
        return {"queue_rows": 0, "helicopters": 0, "died": 0, "best_entry_price": None}
    prices = [safe_float(row.get("entry_price")) for row in queue]
    prices = [price for price in prices if price is not None]
    outcomes = Counter(str(row.get("outcome") or "unknown") for row in queue)
    return {
        "queue_rows": len(queue),
        "helicopters": outcomes.get("helicopter", 0),
        "died": outcomes.get("died", 0),
        "pending_or_developing": outcomes.get("pending_quote_path", 0) + outcomes.get("developing_or_partial", 0),
        "best_entry_price": min(prices) if prices else None,
    }


def build_payload(
    *,
    targets: Sequence[str] = DEFAULT_TARGETS,
    generated_at_utc: str | None = None,
    pre_helicopter_json: Path = PRE_HELICOPTER_JSON,
    forward_monitor_json: Path = FORWARD_MONITOR_JSON,
    ladder_drilldown_json: Path = LADDER_DRILLDOWN_JSON,
    money_blocker_json: Path = MONEY_BLOCKER_JSON,
    core_alignment_json: Path = CORE_ALIGNMENT_JSON,
    queue_json: Path = QUEUE_JSON,
) -> dict[str, Any]:
    target_set = {target.upper() for target in targets}
    pre_payload = read_json(pre_helicopter_json)
    forward_payload = read_json(forward_monitor_json)
    ladder_payload = read_json(ladder_drilldown_json)
    money_payload = read_json(money_blocker_json)
    align_payload = read_json(core_alignment_json)
    queue_payload = read_json(queue_json)

    forward_index = index_exact(forward_payload)
    ladder_index = index_exact(ladder_payload)
    money_index = index_exact(money_payload)
    align_index = index_exact(align_payload)
    queue_by_city: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows_for(queue_payload, target_set):
        queue_by_city[row_icao(row)].append(row)

    case_rows: list[dict[str, Any]] = []
    for row in rows_for(pre_payload, target_set):
        exact_key = key(row)
        forward = forward_index.get(exact_key)
        ladder = ladder_index.get(exact_key)
        money = money_index.get(exact_key)
        align = align_index.get(exact_key)
        blockers = blockers_of(row, forward, ladder, money, align)
        verdict, next_action = classify_case(row, blockers, ladder, forward)
        case_rows.append(
            {
                "icao": row_icao(row),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "bucket": bucket_of(row),
                "current_price": safe_float(row.get("current_price")),
                "recent_move": safe_float(row.get("recent_move")),
                "pre_verdict": row.get("verdict"),
                "pre_priority": row.get("priority"),
                "forward_status": (forward or {}).get("monitor_status"),
                "drilldown_status": (ladder or {}).get("drilldown_status"),
                "alignment": (align or {}).get("alignment"),
                "core_probability": safe_float((align or {}).get("core_probability")),
                "case_verdict": verdict,
                "next_action": next_action,
                "blockers": blockers,
                "queue_snapshot": best_queue_snapshot(queue_by_city.get(row_icao(row), [])),
                "money_allowed_by_this_report": False,
                "real_orders_sent": 0,
            }
        )

    seen = {row["icao"] for row in case_rows}
    for target in sorted(target_set - seen):
        case_rows.append(
            {
                "icao": target,
                "case_verdict": "no_current_pre_helicopter_row",
                "next_action": "wait for fresh current signal before manual micro package",
                "queue_snapshot": best_queue_snapshot(queue_by_city.get(target, [])),
                "money_allowed_by_this_report": False,
                "real_orders_sent": 0,
            }
        )

    order = {
        "fresh_candidate_review": 0,
        "cheap_but_waiting_for_lift": 1,
        "history_or_pair_not_money_ready": 2,
        "entry_price_too_high_for_rehearsal": 3,
        "forward_clean_but_entry_too_high": 4,
        "fair_source_block": 5,
        "too_late_after_fact": 6,
        "no_manual_micro_edge_yet": 7,
        "no_current_pre_helicopter_row": 8,
    }
    case_rows.sort(key=lambda row: (order.get(str(row.get("case_verdict")), 99), str(row.get("icao"))))
    by_verdict = Counter(str(row.get("case_verdict")) for row in case_rows)
    micro_ready = [row for row in case_rows if row.get("case_verdict") == "fresh_candidate_review"]
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "money_case_review",
        "targets": sorted(target_set),
        "read_only": True,
        "money_allowed_by_this_report": False,
        "real_orders_sent": 0,
        "summary": {
            "rows": len(case_rows),
            "by_case_verdict": dict(by_verdict),
            "manual_micro_package_count": len(micro_ready),
            "manual_micro_packages": [
                {
                    "icao": row.get("icao"),
                    "bucket": row.get("bucket"),
                    "side": row.get("side"),
                    "price": row.get("current_price"),
                    "move": row.get("recent_move"),
                    "strategy": row.get("strategy"),
                }
                for row in micro_ready
            ],
        },
        "rows": case_rows,
    }


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, payload: Mapping[str, Any]) -> None:
    fieldnames = [
        "icao",
        "strategy",
        "side",
        "bucket",
        "current_price",
        "recent_move",
        "case_verdict",
        "next_action",
        "forward_status",
        "drilldown_status",
        "alignment",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in payload.get("rows", []):
            writer.writerow({field: row.get(field) for field in fieldnames})


def write_md(path: Path, payload: Mapping[str, Any]) -> None:
    summary = payload.get("summary", {})
    lines = [
        "# Money Case Review",
        "",
        f"- Generated: `{payload.get('generated_at_utc')}`",
        f"- Targets: `{', '.join(payload.get('targets') or [])}`",
        f"- Manual micro packages: **{summary.get('manual_micro_package_count')}**",
        f"- Verdicts: `{summary.get('by_case_verdict')}`",
        "",
        "| ICAO | Bucket | Side | Price | Move | Verdict | Next action |",
        "| --- | ---: | --- | ---: | ---: | --- | --- |",
    ]
    for row in payload.get("rows", []):
        lines.append(
            "| {icao} | {bucket} | {side} | {price} | {move} | {verdict} | {action} |".format(
                icao=row.get("icao"),
                bucket=row.get("bucket"),
                side=row.get("side"),
                price=row.get("current_price"),
                move=row.get("recent_move"),
                verdict=row.get("case_verdict"),
                action=row.get("next_action"),
            )
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run_money_case_review(targets: Sequence[str] = DEFAULT_TARGETS) -> dict[str, Any]:
    payload = build_payload(targets=targets)
    write_json(OUTPUT_JSON, payload)
    write_csv(OUTPUT_CSV, payload)
    write_md(OUTPUT_MD, payload)
    return payload


def main(argv: Sequence[str] | None = None) -> int:
    args = list(argv or sys.argv[1:])
    targets = args or list(DEFAULT_TARGETS)
    payload = run_money_case_review(targets)
    summary = payload["summary"]
    print(
        "money_case_review "
        f"rows={summary['rows']} manual={summary['manual_micro_package_count']} "
        f"verdicts={summary['by_case_verdict']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
