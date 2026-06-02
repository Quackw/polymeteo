#!/usr/bin/env python3
"""Current stake-readiness board for weather-core money promotion.

This board separates historical/review evidence from a current usable entry.
It is deliberately read-only and conservative:

- stake_ready_review means the current forward signal is clean and the action
  board recommends a non-zero stake.
- review_only means the row is interesting historically, but not an entry now.
- wait_forward_signal means evidence exists but the current signal is missing,
  late, blocked, or not lifting yet.
- blocked_repair means source/city/ladder repair is required.

No orders, no live flags, no risk-limit changes.
"""

from __future__ import annotations

import csv
import json
import math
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
MONEY_ACTION_JSON = ANALYSIS_DIR / "money_promotion_action_board.json"
MANUAL_PACKAGE_JSON = ANALYSIS_DIR / "weather_core_manual_micro_package.json"
PRE_JSON = ANALYSIS_DIR / "weather_core_pre_helicopter_detector.json"
FORWARD_JSON = ANALYSIS_DIR / "weather_core_forward_closeout_v2.json"
SURVIVAL_JSON = ANALYSIS_DIR / "weather_core_signal_survival_board.json"
OUTPUT_JSON = ANALYSIS_DIR / "current_stake_readiness_board.json"
OUTPUT_MD = ANALYSIS_DIR / "current_stake_readiness_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "current_stake_readiness_board.csv"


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


def pair_key(row: Mapping[str, Any]) -> tuple[str, str, str]:
    return (
        str(row.get("icao") or "").upper(),
        str(row.get("strategy") or ""),
        str(row.get("side") or "").upper(),
    )


def by_pair(payload: Mapping[str, Any]) -> dict[tuple[str, str, str], Mapping[str, Any]]:
    out: dict[tuple[str, str, str], Mapping[str, Any]] = {}
    for row in rows(payload):
        key = pair_key(row)
        if key[0] and key[1] and key[2]:
            out[key] = row
    return out


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def safe_int(value: Any, default: int = 0) -> int:
    parsed = safe_float(value)
    return int(parsed) if parsed is not None else default


def listify(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    if value in (None, ""):
        return []
    return [part for part in str(value).replace(";", "|").split("|") if part]


def survival_by_pair(payload: Mapping[str, Any]) -> dict[tuple[str, str, str], Mapping[str, Any]]:
    return by_pair(payload)


def classify(row: Mapping[str, Any], forward: Mapping[str, Any] | None, pre: Mapping[str, Any] | None) -> tuple[str, str, int]:
    action = str(row.get("action") or "")
    review_status = str(row.get("review_status") or "")
    forward_status = str(row.get("forward_status") or (forward or {}).get("status") or "")
    stake = safe_float(row.get("recommended_stake_usd"), 0.0) or 0.0
    blockers = listify(row.get("blockers")) + listify((forward or {}).get("blockers"))
    pre_verdict = str((pre or {}).get("verdict") or "")
    pre_priority = str((pre or {}).get("priority") or "")

    if action == "blocked_repair":
        return "blocked_repair", "source/city/ladder repair required before any stake review", 0
    if forward_status == "forward_clean" and stake > 0:
        return "stake_ready_review", "current forward signal is clean; still manual review only", 100
    if review_status in {"after_fact_review_only", "historical_forward_evidence_review_only"}:
        return "review_only_after_fact_or_history", "historical evidence is useful, but current entry is not live-clean", 45
    if review_status == "missing_forward_review_only":
        return "review_only_missing_forward", "historical package exists, but current forward signal is missing", 50
    if any(item.startswith("after_fact_price") or item.startswith("forward:after_fact_price") for item in blockers):
        return "too_late_after_fact", "price already repriced; learning only", 20
    if action == "wait_forward_signal":
        if pre_verdict == "pre_helicopter_rehearsal_candidate" and pre_priority == "urgent":
            return "near_stake_watch", "current pre-signal exists, but forward/ladder/lift blockers remain", 75
        return "wait_forward_signal", "good history but no current clean forward signal", 60
    if action == "paper_rehearsal":
        return "paper_rehearsal_only", "keep collecting paper evidence", 35
    if action == "manual_package_review":
        return "review_only_unclear", "manual review exists, but not stake-ready without current forward clean", 40
    return "learning_only", "not in a money-review lane", 25


def build_row(
    row: Mapping[str, Any],
    *,
    forward: Mapping[str, Any] | None,
    pre: Mapping[str, Any] | None,
    survival: Mapping[str, Any] | None,
) -> dict[str, Any]:
    status, reason, readiness_score = classify(row, forward, pre)
    survival_rate = safe_float((survival or {}).get("survival_rate"))
    dead_rate = safe_float((survival or {}).get("dead_rate"))
    return {
        "readiness_status": status,
        "readiness_reason": reason,
        "readiness_score": readiness_score,
        "icao": row.get("icao"),
        "city": row.get("city"),
        "strategy": row.get("strategy"),
        "side": row.get("side"),
        "bucket": row.get("bucket"),
        "action": row.get("action"),
        "review_status": row.get("review_status"),
        "ladder": row.get("ladder"),
        "score": row.get("score"),
        "entry_reference": row.get("entry_reference"),
        "paper_pnl_usd": row.get("paper_pnl_usd"),
        "win_rate": row.get("win_rate"),
        "recommended_stake_usd": row.get("recommended_stake_usd"),
        "forward_status": row.get("forward_status") or (forward or {}).get("status"),
        "pre_verdict": (pre or {}).get("verdict"),
        "pre_priority": (pre or {}).get("priority"),
        "pre_score": (pre or {}).get("score"),
        "pre_price": row.get("pre_price") or (pre or {}).get("current_price"),
        "survival_rate": survival_rate,
        "dead_rate": dead_rate,
        "survival_action": (survival or {}).get("quality_action"),
        "blockers": listify(row.get("blockers")) + listify((forward or {}).get("blockers")),
        "money_allowed_by_this_report": False,
    }


def summarize(out_rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    by_status = Counter(str(row.get("readiness_status")) for row in out_rows)
    stake_ready = [row for row in out_rows if row.get("readiness_status") == "stake_ready_review"]
    near = [row for row in out_rows if row.get("readiness_status") == "near_stake_watch"]
    review_only = [
        row
        for row in out_rows
        if str(row.get("readiness_status") or "").startswith("review_only")
        or row.get("readiness_status") == "too_late_after_fact"
    ]
    return {
        "rows": len(out_rows),
        "stake_ready_review": len(stake_ready),
        "near_stake_watch": len(near),
        "review_only": len(review_only),
        "by_readiness_status": dict(by_status),
        "top_stake_ready": [
            {
                "icao": row.get("icao"),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "bucket": row.get("bucket"),
                "score": row.get("readiness_score"),
                "stake": row.get("recommended_stake_usd"),
            }
            for row in stake_ready[:5]
        ],
        "top_near_stake": [
            {
                "icao": row.get("icao"),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "bucket": row.get("bucket"),
                "score": row.get("readiness_score"),
                "reason": row.get("readiness_reason"),
            }
            for row in near[:5]
        ],
        "top_review_only": [
            {
                "icao": row.get("icao"),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "bucket": row.get("bucket"),
                "status": row.get("readiness_status"),
                "reason": row.get("readiness_reason"),
            }
            for row in review_only[:5]
        ],
    }


def build_payload(
    *,
    money_action_json: Path = MONEY_ACTION_JSON,
    manual_package_json: Path = MANUAL_PACKAGE_JSON,
    pre_json: Path = PRE_JSON,
    forward_json: Path = FORWARD_JSON,
    survival_json: Path = SURVIVAL_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    action_rows = rows(read_json(money_action_json))
    package_pairs = {pair_key(row) for row in rows(read_json(manual_package_json))}
    pre_map = by_pair(read_json(pre_json))
    forward_map = by_pair(read_json(forward_json))
    survival_map = survival_by_pair(read_json(survival_json))
    selected = []
    for row in action_rows:
        action = str(row.get("action") or "")
        if action in {"manual_package_review", "wait_forward_signal"} or pair_key(row) in package_pairs:
            selected.append(
                build_row(
                    row,
                    forward=forward_map.get(pair_key(row)),
                    pre=pre_map.get(pair_key(row)),
                    survival=survival_map.get(pair_key(row)),
                )
            )
    order = {
        "stake_ready_review": 0,
        "near_stake_watch": 1,
        "review_only_missing_forward": 2,
        "review_only_after_fact_or_history": 3,
        "too_late_after_fact": 4,
        "wait_forward_signal": 5,
        "paper_rehearsal_only": 6,
        "blocked_repair": 7,
        "learning_only": 8,
    }
    selected.sort(
        key=lambda row: (
            order.get(str(row.get("readiness_status")), 99),
            -safe_int(row.get("readiness_score")),
            -safe_int(row.get("score")),
            str(row.get("icao") or ""),
        )
    )
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "current_stake_readiness_board",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "money_allowed_by_this_report": False,
        "summary": summarize(selected),
        "rows": selected,
        "source_paths": {
            "money_action_json": str(money_action_json),
            "manual_package_json": str(manual_package_json),
            "pre_json": str(pre_json),
            "forward_json": str(forward_json),
            "survival_json": str(survival_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Current Stake Readiness Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only**. No orders, no live flags, no risk-limit changes.",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- Stake-ready review: **{summary.get('stake_ready_review')}**",
        f"- Near stake watch: **{summary.get('near_stake_watch')}**",
        f"- Review-only: **{summary.get('review_only')}**",
        f"- By status: `{summary.get('by_readiness_status')}`",
        "",
        "| Status | Score | ICAO | Strategy | Side | Bucket | Stake | Forward | Pre | Survival | Reason |",
        "|---|---:|---:|---|---:|---:|---:|---|---|---:|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {status} | {score} | `{icao}` | {strategy} | {side} | {bucket} | {stake} | {forward} | {pre} | {survival} | {reason} |".format(
                status=row.get("readiness_status"),
                score=row.get("readiness_score"),
                icao=row.get("icao"),
                strategy=row.get("strategy"),
                side=row.get("side"),
                bucket=row.get("bucket"),
                stake=row.get("recommended_stake_usd"),
                forward=row.get("forward_status") or "—",
                pre="/".join(str(item) for item in [row.get("pre_verdict"), row.get("pre_priority")] if item) or "—",
                survival=row.get("survival_rate"),
                reason=row.get("readiness_reason"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "readiness_status",
    "readiness_score",
    "icao",
    "city",
    "strategy",
    "side",
    "bucket",
    "action",
    "review_status",
    "recommended_stake_usd",
    "forward_status",
    "pre_verdict",
    "pre_priority",
    "pre_price",
    "survival_rate",
    "dead_rate",
    "blockers",
    "readiness_reason",
]


def write_csv(payload: Mapping[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                flat = dict(row)
                flat["blockers"] = ";".join(str(item) for item in row.get("blockers") or [])
                writer.writerow(flat)


def run_current_stake_readiness_board(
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
    payload = run_current_stake_readiness_board()
    summary = payload["summary"]
    print(
        "current_stake_readiness_board "
        f"rows={summary['rows']} stake_ready={summary['stake_ready_review']} "
        f"near={summary['near_stake_watch']} review_only={summary['review_only']}"
    )


if __name__ == "__main__":
    main()
