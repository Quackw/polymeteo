#!/usr/bin/env python3
"""Operator action board for money-promotion work.

Read-only. Joins the money ladder, forward-closeout, manual package, and
printed-bucket audit into one concrete queue:

- manual_package_review: best candidates to prepare for tiny manual review
- wait_forward_signal: evidence is clean, but forward signal is not clean yet
- paper_rehearsal: keep collecting paper-live evidence
- blocked_repair: repair evidence/source/price before money work

This report never enables live trading, changes limits, or sends orders.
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
LADDER_JSON = ANALYSIS_DIR / "weather_core_money_promotion_ladder.json"
FORWARD_JSON = ANALYSIS_DIR / "weather_core_forward_closeout_v2.json"
MANUAL_PACKAGE_JSON = ANALYSIS_DIR / "weather_core_manual_micro_package.json"
PRINTED_V2_JSON = ANALYSIS_DIR / "printed_bucket_market_lag_v2_money_promotion_audit.json"
MONEY_BOARD_JSON = ANALYSIS_DIR / "city_money_readiness_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "money_promotion_action_board.json"
OUTPUT_MD = ANALYSIS_DIR / "money_promotion_action_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "money_promotion_action_board.csv"

ACTION_ORDER = {
    "manual_package_review": 0,
    "wait_forward_signal": 1,
    "paper_rehearsal": 2,
    "blocked_repair": 3,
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
    data = payload.get("rows")
    return [row for row in data if isinstance(row, Mapping)] if isinstance(data, list) else []


def norm_pair(row: Mapping[str, Any]) -> tuple[str, str, str]:
    return (
        str(row.get("icao") or "").upper(),
        str(row.get("strategy") or ""),
        str(row.get("side") or "").upper(),
    )


def safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(float(str(value)))
    except (TypeError, ValueError):
        return default


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default


def by_pair(payload: Mapping[str, Any]) -> dict[tuple[str, str, str], Mapping[str, Any]]:
    out: dict[tuple[str, str, str], Mapping[str, Any]] = {}
    for row in rows(payload):
        key = norm_pair(row)
        if key[0] and key[1] and key[2]:
            out[key] = row
    return out


def manual_pairs(payload: Mapping[str, Any]) -> set[tuple[str, str, str]]:
    return {norm_pair(row) for row in rows(payload) if norm_pair(row)[0]}


def printed_v2_verdict_by_icao(payload: Mapping[str, Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").upper()
        if icao:
            out[icao] = str(row.get("verdict") or "")
    return out


def city_money_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").upper()
        if icao:
            out[icao] = row
    return out


def action_for(ladder: Mapping[str, Any], forward: Mapping[str, Any] | None, is_manual_package: bool) -> tuple[str, str]:
    ladder_name = str(ladder.get("ladder") or "")
    forward_status = str((forward or {}).get("status") or "")
    if ladder_name == "blocked":
        return "blocked_repair", "repair ladder blockers before money promotion"
    if is_manual_package:
        return "manual_package_review", "prepare/read manual package; still no automatic order"
    if ladder_name == "manual_micro_ready":
        if forward_status == "forward_clean":
            return "manual_package_review", "forward is clean; prepare manual package before any money"
        return "wait_forward_signal", "clean historical evidence, but current forward signal is not clean"
    if ladder_name == "paper_live_rehearsal":
        return "paper_rehearsal", "keep training; not enough for manual money package"
    if ladder_name == "auto_micro_ready":
        return "manual_package_review", "auto-level signal found, but explicit live wiring is separate"
    return "blocked_repair", "unknown ladder state"


def build_action_row(
    ladder: Mapping[str, Any],
    forward: Mapping[str, Any] | None,
    is_manual_package: bool,
    printed_verdict: str | None,
    city_money: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    action, next_action = action_for(ladder, forward, is_manual_package)
    blockers = list(ladder.get("blockers") or [])
    city_money_status = str((city_money or {}).get("money_status") or "")
    if city_money_status == "blocked_repair":
        action = "blocked_repair"
        next_action = "repair city/source layer before any manual money package"
        blockers.append(f"city_money_status:{city_money_status}")
        repair_lane = str((city_money or {}).get("repair_lane") or "")
        if repair_lane:
            blockers.append(f"city_repair_lane:{repair_lane}")
    if forward and forward.get("blockers"):
        blockers.extend(f"forward:{item}" for item in forward.get("blockers") or [])
    elif not forward and action == "wait_forward_signal":
        blockers.append("missing_current_forward_signal")
    forward_status = str((forward or {}).get("status") or "missing_forward_signal")
    if action == "manual_package_review":
        if forward_status == "forward_clean":
            review_status = "current_forward_clean_review"
            recommended_stake = 1
        elif forward_status == "late_after_fact":
            review_status = "after_fact_review_only"
            recommended_stake = 0
        elif forward_status == "forward_clean_evidence":
            review_status = "historical_forward_evidence_review_only"
            recommended_stake = 0
        else:
            review_status = "missing_forward_review_only"
            recommended_stake = 0
    else:
        review_status = "not_manual_review"
        recommended_stake = 0
    return {
        "action": action,
        "next_action": next_action,
        "icao": ladder.get("icao"),
        "city": ladder.get("city"),
        "strategy": ladder.get("strategy"),
        "side": ladder.get("side"),
        "bucket": ladder.get("sample_bucket_c"),
        "score": ladder.get("score"),
        "ladder": ladder.get("ladder"),
        "entry_reference": ladder.get("best_entry"),
        "paper_pnl_usd": ladder.get("paper_pnl_usd"),
        "win_rate": ladder.get("win_rate"),
        "source_grade": ladder.get("source_grade"),
        "city_money_status": city_money_status or None,
        "city_rating": (city_money or {}).get("rating"),
        "city_repair_lane": (city_money or {}).get("repair_lane"),
        "forward_status": forward_status,
        "review_status": review_status,
        "pre_price": (forward or {}).get("pre_price"),
        "printed_v2_verdict": printed_verdict,
        "manual_package_ready": is_manual_package,
        "recommended_stake_usd": recommended_stake,
        "money_allowed_by_this_report": False,
        "blockers": blockers,
    }


def summarize(action_rows: Sequence[Mapping[str, Any]], source_summaries: Mapping[str, Any]) -> dict[str, Any]:
    by_action = Counter(str(row.get("action")) for row in action_rows)
    by_strategy = Counter(str(row.get("strategy")) for row in action_rows)
    manual = [row for row in action_rows if row.get("action") == "manual_package_review"]
    wait = [row for row in action_rows if row.get("action") == "wait_forward_signal"]
    return {
        "rows": len(action_rows),
        "manual_package_review": by_action.get("manual_package_review", 0),
        "wait_forward_signal": by_action.get("wait_forward_signal", 0),
        "paper_rehearsal": by_action.get("paper_rehearsal", 0),
        "blocked_repair": by_action.get("blocked_repair", 0),
        "by_action": dict(by_action),
        "by_strategy": dict(by_strategy),
        "top_manual_package": [
            {
                "icao": row.get("icao"),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "bucket": row.get("bucket"),
                "score": row.get("score"),
                "entry": row.get("entry_reference"),
            }
            for row in manual[:5]
        ],
        "top_wait_forward": [
            {
                "icao": row.get("icao"),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "bucket": row.get("bucket"),
                "score": row.get("score"),
                "forward_status": row.get("forward_status"),
            }
            for row in wait[:5]
        ],
        "source_summaries": dict(source_summaries),
    }


def build_payload(
    *,
    ladder_json: Path = LADDER_JSON,
    forward_json: Path = FORWARD_JSON,
    manual_package_json: Path = MANUAL_PACKAGE_JSON,
    printed_v2_json: Path = PRINTED_V2_JSON,
    money_board_json: Path = MONEY_BOARD_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    ladder_payload = read_json(ladder_json)
    forward_payload = read_json(forward_json)
    manual_payload = read_json(manual_package_json)
    printed_payload = read_json(printed_v2_json)
    money_board_payload = read_json(money_board_json)

    forward_map = by_pair(forward_payload)
    manual_set = manual_pairs(manual_payload)
    printed_verdicts = printed_v2_verdict_by_icao(printed_payload)
    city_money_map = city_money_by_icao(money_board_payload)

    action_rows = []
    for ladder in rows(ladder_payload):
        key = norm_pair(ladder)
        action_rows.append(
            build_action_row(
                ladder,
                forward_map.get(key),
                key in manual_set,
                printed_verdicts.get(key[0]),
                city_money_map.get(key[0]),
            )
        )

    action_rows.sort(
        key=lambda row: (
            ACTION_ORDER.get(str(row.get("action")), 9),
            -(safe_int(row.get("score"))),
            str(row.get("icao") or ""),
            str(row.get("strategy") or ""),
        )
    )
    source_summaries = {
        "ladder": (ladder_payload.get("summary") if isinstance(ladder_payload.get("summary"), Mapping) else {}),
        "forward": (forward_payload.get("summary") if isinstance(forward_payload.get("summary"), Mapping) else {}),
        "manual_package": (manual_payload.get("summary") if isinstance(manual_payload.get("summary"), Mapping) else {}),
        "printed_v2": (printed_payload.get("summary") if isinstance(printed_payload.get("summary"), Mapping) else {}),
        "money_board": (money_board_payload.get("summary") if isinstance(money_board_payload.get("summary"), Mapping) else {}),
    }
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "money_promotion_action_board",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "money_allowed_by_this_report": False,
        "summary": summarize(action_rows, source_summaries),
        "rows": action_rows,
        "source_paths": {
            "ladder_json": str(ladder_json),
            "forward_json": str(forward_json),
            "manual_package_json": str(manual_package_json),
            "printed_v2_json": str(printed_v2_json),
            "money_board_json": str(money_board_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Money Promotion Action Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only action board**. No real orders, no live flags, no risk-limit changes.",
        "",
        "## Summary",
        "",
        f"- Rows: **{s.get('rows')}**",
        f"- Manual package review: **{s.get('manual_package_review')}**",
        f"- Wait forward signal: **{s.get('wait_forward_signal')}**",
        f"- Paper rehearsal: **{s.get('paper_rehearsal')}**",
        f"- Blocked repair: **{s.get('blocked_repair')}**",
        f"- Top manual package: `{s.get('top_manual_package')}`",
        "",
        "| Action | Score | ICAO | Strategy | Side | Bucket | Entry | PnL | Forward | Printed v2 | Blockers | Next action |",
        "|---|---:|---:|---|---:|---:|---:|---:|---|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        blockers = ", ".join(str(item) for item in row.get("blockers") or []) or "—"
        lines.append(
            "| {action} | {score} | `{icao}` | {strategy} | {side} | {bucket} | {entry} | {pnl} | {forward} | {printed} | {blockers} | {next_action} |".format(
                action=row.get("action"),
                score=row.get("score"),
                icao=row.get("icao"),
                strategy=row.get("strategy"),
                side=row.get("side"),
                bucket=row.get("bucket"),
                entry=row.get("entry_reference"),
                pnl=row.get("paper_pnl_usd"),
                forward=row.get("forward_status"),
                printed=row.get("printed_v2_verdict") or "—",
                blockers=blockers,
                next_action=row.get("next_action"),
            )
        )
    return "\n".join(lines) + "\n"


def write_csv(payload: Mapping[str, Any], path: Path) -> None:
    fields = [
        "action",
        "next_action",
        "icao",
        "city",
        "strategy",
        "side",
        "bucket",
        "score",
        "ladder",
        "entry_reference",
        "paper_pnl_usd",
        "win_rate",
        "source_grade",
        "forward_status",
        "printed_v2_verdict",
        "manual_package_ready",
        "recommended_stake_usd",
        "blockers",
    ]
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        for row in rows(payload):
            writer.writerow({field: row.get(field) if field != "blockers" else ";".join(row.get("blockers") or []) for field in fields})


def run_money_promotion_action_board(
    *,
    ladder_json: Path = LADDER_JSON,
    forward_json: Path = FORWARD_JSON,
    manual_package_json: Path = MANUAL_PACKAGE_JSON,
    printed_v2_json: Path = PRINTED_V2_JSON,
    money_board_json: Path = MONEY_BOARD_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload(
        ladder_json=ladder_json,
        forward_json=forward_json,
        manual_package_json=manual_package_json,
        printed_v2_json=printed_v2_json,
        money_board_json=money_board_json,
    )
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(payload, output_csv)
    return payload


def main() -> None:
    payload = run_money_promotion_action_board()
    s = payload["summary"]
    print(
        "money_promotion_action_board "
        f"rows={s['rows']} manual={s['manual_package_review']} "
        f"wait_forward={s['wait_forward_signal']} rehearsal={s['paper_rehearsal']} blocked={s['blocked_repair']}"
    )


if __name__ == "__main__":
    main()
