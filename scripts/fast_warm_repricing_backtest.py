#!/usr/bin/env python3
"""Replay fast-warm breakout as repricing/scalp/ladder strategies.

This is not a full market-PnL backtest because most historical rows do not have
complete intraday order-book paths.  It answers the more basic question first:
when thermal-core said "fast warm next bucket", did the day touch the bucket,
settle exactly there, overshoot it, or fit a next+next1 ladder?
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.thermal_core_historical_backtest import (  # noqa: E402
    OUTPUT_CSV as THERMAL_BACKTEST_CSV,
    run_backtest as run_thermal_backtest,
)


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
OUTPUT_JSON = ANALYSIS_DIR / "fast_warm_repricing_backtest.json"
OUTPUT_MD = ANALYSIS_DIR / "fast_warm_repricing_backtest.md"
OUTPUT_CSV = ANALYSIS_DIR / "fast_warm_repricing_backtest.csv"

ENTRY_PRICE_ASSUMPTIONS = (0.03, 0.05, 0.08, 0.10, 0.15, 0.20)
SCALP_EXIT_PRICE_ASSUMPTIONS = (0.25, 0.40, 0.60)


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "None", "nan"):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def truthy(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"true", "1", "yes", "y"}
    return bool(value)


def read_csv_rows(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        run_thermal_backtest()
    with path.open(encoding="utf-8", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def fast_warm_rows(rows: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    output: list[dict[str, Any]] = []
    for row in rows:
        if str(row.get("thermal_core_label") or "") != "fast_warm_breakout":
            continue
        bucket = safe_float(row.get("bucket_c"))
        final_bucket = safe_float(row.get("final_bucket_c"))
        current_bucket = safe_float(row.get("current_bucket_c"))
        if bucket is None or final_bucket is None or current_bucket is None:
            continue
        exact_win = math.isclose(final_bucket, bucket, abs_tol=0.05)
        touched = truthy(row.get("touched_next_bucket")) or final_bucket >= bucket
        overshot = final_bucket > bucket
        undershot = final_bucket < bucket
        ladder_next1_win = math.isclose(final_bucket, bucket, abs_tol=0.05) or math.isclose(
            final_bucket,
            bucket + 1.0,
            abs_tol=0.05,
        )
        output.append(
            {
                **dict(row),
                "bucket_c": bucket,
                "final_bucket_c": final_bucket,
                "current_bucket_c": current_bucket,
                "exact_hold_win": exact_win,
                "touch_scalp_win": touched,
                "overshot_next_bucket": overshot,
                "undershot_next_bucket": undershot,
                "ladder_next_next1_win": ladder_next1_win,
                "distance_to_next_at_signal_c": round(bucket - (safe_float(row.get("current_max_c")) or bucket), 3),
            }
        )
    return output


def summarize_group(rows: Sequence[Mapping[str, Any]], key: str) -> list[dict[str, Any]]:
    grouped: dict[str, dict[str, Any]] = {}
    for row in rows:
        group_key = str(row.get(key) or "")
        item = grouped.setdefault(
            group_key,
            {
                key: group_key,
                "signals": 0,
                "exact_wins": 0,
                "touch_wins": 0,
                "ladder_wins": 0,
                "overshoots": 0,
                "undershoots": 0,
                "avg_warm60": 0.0,
                "avg_distance_to_next": 0.0,
            },
        )
        item["signals"] += 1
        item["exact_wins"] += int(bool(row.get("exact_hold_win")))
        item["touch_wins"] += int(bool(row.get("touch_scalp_win")))
        item["ladder_wins"] += int(bool(row.get("ladder_next_next1_win")))
        item["overshoots"] += int(bool(row.get("overshot_next_bucket")))
        item["undershoots"] += int(bool(row.get("undershot_next_bucket")))
        item["avg_warm60"] += safe_float(row.get("warm_rate_60m_c_h")) or 0.0
        item["avg_distance_to_next"] += safe_float(row.get("distance_to_next_at_signal_c")) or 0.0
    output: list[dict[str, Any]] = []
    for item in grouped.values():
        n = int(item["signals"])
        item["exact_win_rate"] = round(int(item["exact_wins"]) / n, 4) if n else None
        item["touch_rate"] = round(int(item["touch_wins"]) / n, 4) if n else None
        item["ladder_win_rate"] = round(int(item["ladder_wins"]) / n, 4) if n else None
        item["overshoot_rate"] = round(int(item["overshoots"]) / n, 4) if n else None
        item["undershoot_rate"] = round(int(item["undershoots"]) / n, 4) if n else None
        item["avg_warm60"] = round(float(item["avg_warm60"]) / n, 3) if n else None
        item["avg_distance_to_next"] = round(float(item["avg_distance_to_next"]) / n, 3) if n else None
        output.append(item)
    output.sort(
        key=lambda row: (
            -(row.get("signals") or 0),
            -(row.get("touch_rate") or 0.0),
            -(row.get("ladder_win_rate") or 0.0),
            str(row.get(key) or ""),
        )
    )
    return output


def scalp_scenario_rows(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    if not rows:
        return []
    touch_rate = sum(1 for row in rows if row.get("touch_scalp_win")) / len(rows)
    output = []
    for entry in ENTRY_PRICE_ASSUMPTIONS:
        for exit_price in SCALP_EXIT_PRICE_ASSUMPTIONS:
            if exit_price <= entry:
                continue
            win_profit = exit_price / entry - 1.0
            loss = 1.0
            expectancy = touch_rate * win_profit - (1.0 - touch_rate) * loss
            output.append(
                {
                    "entry_yes_price": entry,
                    "exit_yes_price_on_touch": exit_price,
                    "touch_rate": round(touch_rate, 4),
                    "breakeven_touch_rate": round(entry / exit_price, 4),
                    "expected_roi_per_1usd_stake": round(expectancy, 4),
                }
            )
    output.sort(key=lambda row: (row["entry_yes_price"], row["exit_yes_price_on_touch"]))
    return output


def ladder_scenario_rows(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    if not rows:
        return []
    ladder_rate = sum(1 for row in rows if row.get("ladder_next_next1_win")) / len(rows)
    output = []
    for entry in ENTRY_PRICE_ASSUMPTIONS:
        cost = entry * 2.0
        expectancy = ladder_rate * (1.0 - cost) - (1.0 - ladder_rate) * cost
        output.append(
            {
                "assumed_each_leg_price": entry,
                "total_ladder_cost": round(cost, 4),
                "ladder_win_rate": round(ladder_rate, 4),
                "breakeven_ladder_win_rate": round(cost, 4),
                "expected_profit_per_1_set": round(expectancy, 4),
                "expected_roi_on_cost": round(expectancy / cost, 4) if cost > 0 else None,
            }
        )
    return output


def summarize(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    n = len(rows)
    exact = sum(1 for row in rows if row.get("exact_hold_win"))
    touch = sum(1 for row in rows if row.get("touch_scalp_win"))
    ladder = sum(1 for row in rows if row.get("ladder_next_next1_win"))
    overshot = sum(1 for row in rows if row.get("overshot_next_bucket"))
    undershot = sum(1 for row in rows if row.get("undershot_next_bucket"))
    return {
        "signals": n,
        "exact_hold_wins": exact,
        "exact_hold_win_rate": round(exact / n, 4) if n else None,
        "touch_scalp_wins": touch,
        "touch_scalp_rate": round(touch / n, 4) if n else None,
        "ladder_next_next1_wins": ladder,
        "ladder_next_next1_win_rate": round(ladder / n, 4) if n else None,
        "overshoots": overshot,
        "overshoot_rate": round(overshot / n, 4) if n else None,
        "undershoots": undershot,
        "undershoot_rate": round(undershot / n, 4) if n else None,
        "by_city": summarize_group(rows, "icao"),
        "by_checkpoint": summarize_group(rows, "checkpoint_hour"),
        "scalp_scenarios": scalp_scenario_rows(rows),
        "ladder_scenarios": ladder_scenario_rows(rows),
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Fast Warm Repricing Backtest",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only replay: evaluates touch/scalp/ladder potential from weather physics. It is not a full market-price PnL replay.",
        "",
        "## Summary",
        "",
        f"- Fast-warm signals: **{summary.get('signals', 0)}**",
        f"- Exact hold win rate: **{float(summary.get('exact_hold_win_rate') or 0.0) * 100:.1f}%**",
        f"- Touch/scalp hit rate: **{float(summary.get('touch_scalp_rate') or 0.0) * 100:.1f}%**",
        f"- Ladder next+next1 win rate: **{float(summary.get('ladder_next_next1_win_rate') or 0.0) * 100:.1f}%**",
        f"- Overshoot rate: **{float(summary.get('overshoot_rate') or 0.0) * 100:.1f}%**",
        f"- Undershoot rate: **{float(summary.get('undershoot_rate') or 0.0) * 100:.1f}%**",
        "",
        "## Scalp Assumptions",
        "",
        "| Entry | Exit on touch | Touch rate | Breakeven touch | Expected ROI / $1 stake |",
        "|---:|---:|---:|---:|---:|",
    ]
    for row in summary.get("scalp_scenarios") or []:
        lines.append(
            "| {entry:.0f}c | {exit:.0f}c | {touch:.1f}% | {be:.1f}% | {roi:.1f}% |".format(
                entry=float(row["entry_yes_price"]) * 100,
                exit=float(row["exit_yes_price_on_touch"]) * 100,
                touch=float(row["touch_rate"]) * 100,
                be=float(row["breakeven_touch_rate"]) * 100,
                roi=float(row["expected_roi_per_1usd_stake"]) * 100,
            )
        )
    lines.extend(
        [
            "",
            "## Ladder Assumptions",
            "",
            "| Each leg | Total cost | Ladder hit | Breakeven hit | Expected profit / set | ROI on cost |",
            "|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for row in summary.get("ladder_scenarios") or []:
        lines.append(
            "| {leg:.0f}c | {cost:.0f}c | {hit:.1f}% | {be:.1f}% | {profit:.3f} | {roi:.1f}% |".format(
                leg=float(row["assumed_each_leg_price"]) * 100,
                cost=float(row["total_ladder_cost"]) * 100,
                hit=float(row["ladder_win_rate"]) * 100,
                be=float(row["breakeven_ladder_win_rate"]) * 100,
                profit=float(row["expected_profit_per_1_set"]),
                roi=float(row["expected_roi_on_cost"]) * 100,
            )
        )
    lines.extend(["", "## By City", "", "| City | Signals | Exact | Touch | Ladder | Overshoot | Undershoot |", "|---|---:|---:|---:|---:|---:|---:|"])
    for row in (summary.get("by_city") or [])[:16]:
        lines.append(
            "| {icao} | {n} | {exact:.1f}% | {touch:.1f}% | {ladder:.1f}% | {over:.1f}% | {under:.1f}% |".format(
                icao=row.get("icao"),
                n=row.get("signals"),
                exact=float(row.get("exact_win_rate") or 0.0) * 100,
                touch=float(row.get("touch_rate") or 0.0) * 100,
                ladder=float(row.get("ladder_win_rate") or 0.0) * 100,
                over=float(row.get("overshoot_rate") or 0.0) * 100,
                under=float(row.get("undershoot_rate") or 0.0) * 100,
            )
        )
    lines.extend(
        [
            "",
            "## Operator Read",
            "",
            "- Holding one exact YES is bad because fast-warm frequently overshoots.",
            "- Touch/scalp is the natural use: buy only when cheap and exit on market repricing, not at settlement.",
            "- Ladder next+next1 can work only if combined cost is below the historical ladder hit probability and liquidity is real.",
            "- Before live: require fresh quote, exit rule, max hold time, and no post-peak hold.",
            "",
        ]
    )
    return "\n".join(lines)


def write_csv(path: Path, rows: Iterable[Mapping[str, Any]]) -> None:
    fieldnames = [
        "icao",
        "city",
        "local_date",
        "checkpoint_hour",
        "bucket_c",
        "final_bucket_c",
        "current_bucket_c",
        "exact_hold_win",
        "touch_scalp_win",
        "ladder_next_next1_win",
        "overshot_next_bucket",
        "undershot_next_bucket",
        "distance_to_next_at_signal_c",
        "warm_rate_60m_c_h",
        "warm_rate_120m_c_h",
        "stall_min_so_far",
        "minutes_since_peak_so_far",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field) for field in fieldnames})


def build_payload(*, thermal_backtest_csv: Path = THERMAL_BACKTEST_CSV) -> dict[str, Any]:
    rows = fast_warm_rows(read_csv_rows(thermal_backtest_csv))
    return {
        "schema_version": 1,
        "generated_at_utc": now_utc(),
        "mode": "fast_warm_repricing_physics_replay",
        "source_paths": {
            "thermal_core_historical_backtest_csv": str(thermal_backtest_csv),
        },
        "config": {
            "entry_price_assumptions": list(ENTRY_PRICE_ASSUMPTIONS),
            "scalp_exit_price_assumptions": list(SCALP_EXIT_PRICE_ASSUMPTIONS),
        },
        "summary": summarize(rows),
        "rows": rows,
    }


def run_fast_warm_repricing_backtest(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload()
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, payload.get("rows") or [])
    return payload


def main() -> int:
    payload = run_fast_warm_repricing_backtest()
    summary = payload.get("summary") or {}
    print(
        "fast_warm_repricing_backtest "
        f"signals={summary.get('signals')} "
        f"exact={summary.get('exact_hold_win_rate')} "
        f"touch={summary.get('touch_scalp_rate')} "
        f"ladder={summary.get('ladder_next_next1_win_rate')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
