#!/usr/bin/env python3
"""Historical physics replay for thermal-core signal classes.

This is a read-only backtest of the weather core, not a PnL backtest.  It asks:
if we looked at the observed warming path at fixed local checkpoints, which
thermal-core classes would have been right by final daily max?
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.polymeteo_2_0_warming_speed_research import (  # noqa: E402
    Obs,
    longest_stall_minutes,
    read_hourly_archives,
    safe_float,
    window_rate,
)


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
OUTPUT_JSON = ANALYSIS_DIR / "thermal_core_historical_backtest.json"
OUTPUT_MD = ANALYSIS_DIR / "thermal_core_historical_backtest.md"
OUTPUT_CSV = ANALYSIS_DIR / "thermal_core_historical_backtest.csv"

CHECKPOINTS = (10.0, 12.0, 14.0, 16.0)
DEFAULT_START_DATE = "2025-01-01"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def bucket_round(value: Any) -> Optional[float]:
    parsed = safe_float(value)
    if parsed is None:
        return None
    if parsed >= 0:
        return float(math.floor(parsed + 0.5))
    return float(math.ceil(parsed - 0.5))


def parse_date_key(value: str) -> tuple[int, int, int]:
    try:
        dt = datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        return (0, 0, 0)
    return (dt.year, dt.month, dt.day)


def group_obs(obs_rows: Iterable[Obs], *, start_date: str = DEFAULT_START_DATE) -> dict[tuple[str, str], list[Obs]]:
    grouped: dict[tuple[str, str], list[Obs]] = defaultdict(list)
    start_key = parse_date_key(start_date)
    today = datetime.now(timezone.utc).date().isoformat()
    for row in obs_rows:
        if row.local_hour is None:
            continue
        if parse_date_key(row.local_date) < start_key:
            continue
        if row.local_date >= today:
            continue
        grouped[(row.icao, row.local_date)].append(row)
    return {key: sorted(rows, key=lambda item: item.timestamp_utc) for key, rows in grouped.items() if len(rows) >= 8}


def latest_before(obs: Sequence[Obs], checkpoint_hour: float) -> list[Obs]:
    return [row for row in obs if row.local_hour is not None and row.local_hour <= checkpoint_hour]


def recent_enough(rows: Sequence[Obs], checkpoint_hour: float, max_age_h: float = 1.75) -> bool:
    if not rows or rows[-1].local_hour is None:
        return False
    return checkpoint_hour - rows[-1].local_hour <= max_age_h


def minutes_between(left: Obs, right: Obs) -> float:
    return max(0.0, (right.timestamp_utc - left.timestamp_utc).total_seconds() / 60.0)


def build_checkpoint_candidates(
    *,
    icao: str,
    city: str,
    local_date: str,
    obs: Sequence[Obs],
    checkpoint_hour: float,
) -> list[dict[str, Any]]:
    partial = latest_before(obs, checkpoint_hour)
    if len(partial) < 4 or not recent_enough(partial, checkpoint_hour):
        return []

    final_max = max(row.temp_c for row in obs)
    final_bucket = bucket_round(final_max)
    current_max_obs = max(partial, key=lambda row: row.temp_c)
    current_max = current_max_obs.temp_c
    current_bucket = bucket_round(current_max)
    latest = partial[-1]
    warm60 = window_rate(list(partial), 60) or 0.0
    warm120 = window_rate(list(partial), 120) or 0.0
    stall_min = longest_stall_minutes(list(partial))
    minutes_since_peak = minutes_between(current_max_obs, latest)
    cooling_from_peak = current_max - latest.temp_c
    if final_bucket is None or current_bucket is None:
        return []

    common = {
        "icao": icao,
        "city": city,
        "local_date": local_date,
        "checkpoint_hour": checkpoint_hour,
        "final_max_c": round(final_max, 3),
        "final_bucket_c": final_bucket,
        "current_max_c": round(current_max, 3),
        "current_bucket_c": current_bucket,
        "latest_temp_c": round(latest.temp_c, 3),
        "warm_rate_60m_c_h": warm60,
        "warm_rate_120m_c_h": warm120,
        "stall_min_so_far": stall_min,
        "minutes_since_peak_so_far": round(minutes_since_peak, 1),
        "cooling_from_peak_c": round(cooling_from_peak, 3),
        "obs_count_so_far": len(partial),
        "obs_count_day": len(obs),
    }
    candidates: list[dict[str, Any]] = []

    # The day looks physically spent; fade the next exact bucket.
    spent_day = checkpoint_hour >= 14.0 and (
        minutes_since_peak >= 90.0 or stall_min >= 90 or cooling_from_peak >= 0.7
    )
    if spent_day:
        bucket = current_bucket + 1.0
        outcome = "win" if final_bucket != bucket else "loss"
        candidates.append(
            {
                **common,
                "thermal_core_label": "post_peak_upper_NO",
                "side": "NO",
                "bucket_c": bucket,
                "status": outcome,
                "outcome": "NO_win" if outcome == "win" else "NO_lose",
                "reason": "checkpoint sees peak/stall/cooling; next exact bucket should fail",
            }
        )
        tail_bucket = current_bucket + 2.0
        tail_outcome = "win" if final_bucket != tail_bucket else "loss"
        candidates.append(
            {
                **common,
                "thermal_core_label": "wrong_bucket_NO_watch",
                "side": "NO",
                "bucket_c": tail_bucket,
                "status": tail_outcome,
                "outcome": "NO_win" if tail_outcome == "win" else "NO_lose",
                "reason": "checkpoint sees spent day; upper tail bucket should fail",
            }
        )

    # The current bucket is already printed and the day is slowing down.
    if checkpoint_hour >= 12.0 and current_bucket >= 0 and (warm60 <= 1.5 or minutes_since_peak >= 60.0 or stall_min >= 60):
        outcome = "win" if final_bucket == current_bucket else "loss"
        candidates.append(
            {
                **common,
                "thermal_core_label": "confirmed_bucket_lag",
                "side": "YES",
                "bucket_c": current_bucket,
                "status": outcome,
                "outcome": "YES_win" if outcome == "win" else "YES_lose",
                "reason": "current bucket is confirmed while warming has slowed",
            }
        )

    # Early/active heating can still break the next bucket.
    next_bucket = current_bucket + 1.0
    distance_to_next = next_bucket - current_max
    if checkpoint_hour <= 13.0 and warm60 >= 3.0 and 0.0 < distance_to_next <= 1.2:
        exact = final_bucket == next_bucket
        touched = final_bucket >= next_bucket
        candidates.append(
            {
                **common,
                "thermal_core_label": "fast_warm_breakout",
                "side": "YES",
                "bucket_c": next_bucket,
                "status": "win" if exact else "loss",
                "outcome": "YES_win" if exact else "YES_lose",
                "touched_next_bucket": touched,
                "reason": "fast early warming is close to next exact bucket",
            }
        )
    return candidates


def build_backtest_rows(obs_rows: Iterable[Obs], *, start_date: str = DEFAULT_START_DATE) -> list[dict[str, Any]]:
    grouped = group_obs(obs_rows, start_date=start_date)
    rows: list[dict[str, Any]] = []
    for (icao, local_date), obs in sorted(grouped.items()):
        city = next((row.city for row in obs if row.city), icao)
        for checkpoint in CHECKPOINTS:
            rows.extend(
                build_checkpoint_candidates(
                    icao=icao,
                    city=city,
                    local_date=local_date,
                    obs=obs,
                    checkpoint_hour=checkpoint,
                )
            )
    return rows


def summarize_group(rows: Sequence[Mapping[str, Any]], key: str) -> list[dict[str, Any]]:
    grouped: dict[str, dict[str, Any]] = {}
    for row in rows:
        group_key = str(row.get(key) or "")
        item = grouped.setdefault(
            group_key,
            {
                key: group_key,
                "candidates": 0,
                "wins": 0,
                "losses": 0,
                "yes": 0,
                "no": 0,
                "touched_next_bucket": 0,
            },
        )
        item["candidates"] += 1
        if row.get("status") == "win":
            item["wins"] += 1
        else:
            item["losses"] += 1
        if row.get("side") == "YES":
            item["yes"] += 1
        if row.get("side") == "NO":
            item["no"] += 1
        if row.get("touched_next_bucket"):
            item["touched_next_bucket"] += 1
    output = []
    for item in grouped.values():
        total = int(item["candidates"])
        item["win_rate"] = round(int(item["wins"]) / total, 4) if total else None
        item["touch_rate"] = round(int(item["touched_next_bucket"]) / total, 4) if total else None
        output.append(item)
    output.sort(key=lambda row: (-(row.get("candidates") or 0), -(row.get("win_rate") or 0.0), str(row.get(key) or "")))
    return output


def summarize(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    wins = sum(1 for row in rows if row.get("status") == "win")
    losses = sum(1 for row in rows if row.get("status") == "loss")
    return {
        "rows": len(rows),
        "wins": wins,
        "losses": losses,
        "win_rate": round(wins / len(rows), 4) if rows else None,
        "by_class": summarize_group(rows, "thermal_core_label"),
        "by_city": summarize_group(rows, "icao"),
        "by_checkpoint": summarize_group(rows, "checkpoint_hour"),
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Thermal Core Historical Backtest",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only physics replay. It does not use future market prices and does not place trades.",
        "",
        "## Summary",
        "",
        f"- Rows: **{summary.get('rows', 0)}**",
        f"- W/L: **{summary.get('wins', 0)}/{summary.get('losses', 0)}**",
        f"- Win rate: **{(float(summary.get('win_rate') or 0.0) * 100):.1f}%**",
        "",
        "## By Class",
        "",
        "| Class | Candidates | W/L | Win rate | YES | NO | Touch rate |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for row in summary.get("by_class") or []:
        lines.append(
            "| {label} | {n} | {wins}/{losses} | {wr:.1f}% | {yes} | {no} | {touch:.1f}% |".format(
                label=row.get("thermal_core_label"),
                n=row.get("candidates"),
                wins=row.get("wins"),
                losses=row.get("losses"),
                wr=float(row.get("win_rate") or 0.0) * 100,
                yes=row.get("yes"),
                no=row.get("no"),
                touch=float(row.get("touch_rate") or 0.0) * 100,
            )
        )
    lines.extend(["", "## Best Cities", "", "| City | Candidates | W/L | Win rate |", "|---|---:|---:|---:|"])
    for row in (summary.get("by_city") or [])[:12]:
        lines.append(
            "| {icao} | {n} | {wins}/{losses} | {wr:.1f}% |".format(
                icao=row.get("icao"),
                n=row.get("candidates"),
                wins=row.get("wins"),
                losses=row.get("losses"),
                wr=float(row.get("win_rate") or 0.0) * 100,
            )
        )
    lines.extend(
        [
            "",
            "## Operator Read",
            "",
            "- `post_peak_upper_NO` checks whether spent-day physics protects us from buying bad upper buckets.",
            "- `confirmed_bucket_lag` checks whether already-printed buckets stay final after warming slows.",
            "- `fast_warm_breakout` is the dangerous YES class: exact-bucket win rate matters more than touch rate.",
            "- This backtest is a physics filter. A live rule still needs fresh quote, liquidity, source freshness, and closeout validation.",
            "",
        ]
    )
    return "\n".join(lines)


def write_csv(path: Path, rows: Iterable[Mapping[str, Any]]) -> None:
    fieldnames = [
        "thermal_core_label",
        "icao",
        "city",
        "local_date",
        "checkpoint_hour",
        "side",
        "bucket_c",
        "status",
        "outcome",
        "touched_next_bucket",
        "final_max_c",
        "final_bucket_c",
        "current_max_c",
        "current_bucket_c",
        "latest_temp_c",
        "warm_rate_60m_c_h",
        "warm_rate_120m_c_h",
        "stall_min_so_far",
        "minutes_since_peak_so_far",
        "cooling_from_peak_c",
        "obs_count_so_far",
        "obs_count_day",
        "reason",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field) for field in fieldnames})


def build_payload(*, start_date: str = DEFAULT_START_DATE, obs_rows: Optional[Iterable[Obs]] = None) -> dict[str, Any]:
    rows = build_backtest_rows(obs_rows if obs_rows is not None else read_hourly_archives(), start_date=start_date)
    return {
        "schema_version": 1,
        "generated_at_utc": now_utc(),
        "mode": "thermal_core_historical_physics_replay",
        "config": {
            "start_date": start_date,
            "checkpoints": list(CHECKPOINTS),
        },
        "summary": summarize(rows),
        "rows": rows,
    }


def run_backtest(
    *,
    start_date: str = DEFAULT_START_DATE,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload(start_date=start_date)
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, payload.get("rows") or [])
    return payload


def main() -> int:
    payload = run_backtest()
    summary = payload.get("summary") or {}
    print(
        "thermal_core_historical_backtest "
        f"rows={summary.get('rows')} "
        f"wins={summary.get('wins')} "
        f"losses={summary.get('losses')} "
        f"win_rate={summary.get('win_rate')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
