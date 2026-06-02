#!/usr/bin/env python3
"""Top micro review package for weather-core money promotion.

Builds a concise operator package for the best manual_micro_ready and
auto_micro_ready review candidates.
Read-only: no orders, no live flags, no risk-limit changes.
"""

from __future__ import annotations

import csv
import json
import sys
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
ACTION_JSON = ANALYSIS_DIR / "money_promotion_action_board.json"
OUTPUT_JSON = ANALYSIS_DIR / "weather_core_manual_micro_package.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_core_manual_micro_package.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_core_manual_micro_package.csv"
TOP_N = 3
PACKAGE_LADDERS = {"manual_micro_ready", "auto_micro_ready"}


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


def safe_int(value: Any) -> int:
    try:
        return int(float(str(value)))
    except (TypeError, ValueError):
        return 0


def pair_key(row: Mapping[str, Any]) -> tuple[str, str, str]:
    return (
        str(row.get("icao") or "").upper(),
        str(row.get("strategy") or ""),
        str(row.get("side") or "").upper(),
    )


def forward_by_pair(payload: Mapping[str, Any]) -> dict[tuple[str, str, str], Mapping[str, Any]]:
    out: dict[tuple[str, str, str], Mapping[str, Any]] = {}
    for row in payload.get("rows") or []:
        if isinstance(row, Mapping):
            out[pair_key(row)] = row
    return out


def action_by_pair(payload: Mapping[str, Any]) -> dict[tuple[str, str, str], Mapping[str, Any]]:
    out: dict[tuple[str, str, str], Mapping[str, Any]] = {}
    for row in payload.get("rows") or []:
        if isinstance(row, Mapping) and str(row.get("action") or "") == "manual_package_review":
            out[pair_key(row)] = row
    return out


def package_row(row: Mapping[str, Any], forward: Mapping[str, Any] | None) -> dict[str, Any]:
    forward_status = str((forward or {}).get("status") or "missing_forward_signal")
    ladder = str(row.get("ladder") or "")
    why_not_auto = "forward signal is not clean yet"
    review_status = "missing_forward_review_only"
    recommended_stake = 0
    if forward_status == "forward_clean":
        why_not_auto = "auto wiring is not enabled from this package; requires separate explicit live gate"
        review_status = "current_forward_clean_review"
        recommended_stake = 1
    elif forward_status == "late_after_fact":
        why_not_auto = "current signal is after-fact, not a usable pre-entry"
        review_status = "after_fact_review_only"
    elif forward_status == "forward_clean_evidence":
        why_not_auto = "forward proof is historical/evidence-only; current live entry still needs a fresh clean signal"
        review_status = "historical_forward_evidence_review_only"
    elif forward_status == "missing_forward_signal":
        why_not_auto = "no current pre-helicopter signal for this exact pair"
    return {
        "icao": row.get("icao"),
        "city": row.get("city"),
        "strategy": row.get("strategy"),
        "side": row.get("side"),
        "bucket": row.get("sample_bucket_c"),
        "ladder": ladder,
        "score": row.get("score"),
        "entry_reference": row.get("best_entry"),
        "paper_pnl_usd": row.get("paper_pnl_usd"),
        "win_rate": row.get("win_rate"),
        "source_grade": row.get("source_grade"),
        "city_money_status": row.get("city_money_status"),
        "city_rating": row.get("city_rating"),
        "city_repair_lane": row.get("city_repair_lane"),
        "settlement_match_status": row.get("settlement_match_status"),
        "recommended_stake_usd": recommended_stake,
        "review_status": review_status,
        "entry_rule": "manual review only; require fresh quote at or below historical entry/cap and local bucket ladder confirmation",
        "exit_rule": "paper-style closeout or repricing exit; do not widen without a separate exit audit",
        "forward_status": forward_status,
        "forward_blockers": (forward or {}).get("blockers") or row.get("forward_blockers") or [],
        "why_manual": "clean historical rehearsal evidence with source/settlement pass",
        "why_not_auto": why_not_auto,
        "operator_action": "review this package before any $1 manual approval; this report itself never sends orders",
    }


def summarize(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    return {
        "rows": len(rows),
        "top_icaos": [str(row.get("icao")) for row in rows],
        "auto_ready_icaos": [str(row.get("icao")) for row in rows if row.get("ladder") == "auto_micro_ready"],
        "manual_ready_icaos": [str(row.get("icao")) for row in rows if row.get("ladder") == "manual_micro_ready"],
        "auto_ready_in_package": sum(1 for row in rows if row.get("forward_status") == "forward_clean"),
        "manual_only": sum(1 for row in rows if row.get("forward_status") != "forward_clean"),
        "review_only_rows": sum(1 for row in rows if row.get("recommended_stake_usd") == 0),
        "stake_ready_rows": sum(1 for row in rows if row.get("recommended_stake_usd") == 1),
    }


def build_payload(
    *,
    ladder_json: Path = LADDER_JSON,
    forward_json: Path = FORWARD_JSON,
    action_json: Path = ACTION_JSON,
    generated_at_utc: str | None = None,
    top_n: int = TOP_N,
) -> dict[str, Any]:
    ladder = read_json(ladder_json)
    forward_map = forward_by_pair(read_json(forward_json))
    action_map = action_by_pair(read_json(action_json))
    candidates = [
        row
        for row in ladder.get("rows") or []
        if isinstance(row, Mapping) and str(row.get("ladder") or "") in PACKAGE_LADDERS
    ]
    candidates = [row for row in candidates if pair_key(row) in action_map]
    candidates.sort(key=lambda row: (-(safe_int(row.get("score"))), str(row.get("icao") or "")))
    rows = []
    for row in candidates[:top_n]:
        action = action_map.get(pair_key(row), {})
        merged = dict(row)
        for key in ("city_money_status", "city_rating", "city_repair_lane"):
            if action.get(key) is not None:
                merged[key] = action.get(key)
        rows.append(package_row(merged, forward_map.get(pair_key(row))))
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_core_manual_micro_package",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": summarize(rows),
        "rows": rows,
        "source_paths": {
            "ladder_json": str(ladder_json),
            "forward_json": str(forward_json),
            "action_json": str(action_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Core Manual Micro Package",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only package**. No real orders, no live flags, no risk-limit changes.",
        "",
        "## Summary",
        "",
        f"- Rows: **{s.get('rows')}**",
        f"- Top ICAOs: `{s.get('top_icaos')}`",
        f"- Auto-ready ICAOs: `{s.get('auto_ready_icaos')}`",
        f"- Manual-ready ICAOs: `{s.get('manual_ready_icaos')}`",
        f"- Auto-ready inside package: **{s.get('auto_ready_in_package')}**",
        f"- Manual-only: **{s.get('manual_only')}**",
        f"- Review-only rows: **{s.get('review_only_rows')}**",
        f"- Stake-ready rows: **{s.get('stake_ready_rows')}**",
        "",
        "| ICAO | Review | Stake | Ladder | Strategy | Side | Bucket | Score | Entry ref | PnL | Forward | Why not auto | Operator action |",
        "|---:|---|---:|---|---|---:|---:|---:|---:|---:|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| `{icao}` | {review} | {stake} | {ladder} | {strategy} | {side} | {bucket} | {score} | {entry} | {pnl} | {forward} | {why_not_auto} | {action} |".format(
                icao=row.get("icao"),
                review=row.get("review_status"),
                stake=row.get("recommended_stake_usd"),
                ladder=row.get("ladder"),
                strategy=row.get("strategy"),
                side=row.get("side"),
                bucket=row.get("bucket"),
                score=row.get("score"),
                entry=row.get("entry_reference"),
                pnl=row.get("paper_pnl_usd"),
                forward=row.get("forward_status"),
                why_not_auto=row.get("why_not_auto"),
                action=row.get("operator_action"),
            )
        )
    return "\n".join(lines) + "\n"


def write_csv(payload: Mapping[str, Any], path: Path) -> None:
    fields = [
        "icao",
        "city",
        "strategy",
        "side",
        "bucket",
        "ladder",
        "score",
        "entry_reference",
        "paper_pnl_usd",
        "win_rate",
        "source_grade",
        "recommended_stake_usd",
        "review_status",
        "forward_status",
        "why_manual",
        "why_not_auto",
        "operator_action",
    ]
    rows = [row for row in payload.get("rows") or [] if isinstance(row, Mapping)]
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field) for field in fields})


def run_weather_core_manual_micro_package(
    *,
    ladder_json: Path = LADDER_JSON,
    forward_json: Path = FORWARD_JSON,
    action_json: Path = ACTION_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
    top_n: int = TOP_N,
) -> dict[str, Any]:
    payload = build_payload(ladder_json=ladder_json, forward_json=forward_json, action_json=action_json, top_n=top_n)
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(payload, output_csv)
    return payload


def main() -> None:
    payload = run_weather_core_manual_micro_package()
    s = payload["summary"]
    print(
        "weather_core_manual_micro_package "
        f"rows={s['rows']} auto_ready={s['auto_ready_in_package']} manual_only={s['manual_only']}"
    )


if __name__ == "__main__":
    main()
