from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

from scripts.polymeteo_2_0_edge_scoreboard import safe_float


def generated_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def fmt_temp(value: Any) -> str:
    number = safe_float(value)
    if number is None:
        return "n/a"
    if abs(number - round(number)) < 0.01:
        return f"{int(round(number))}C"
    return f"{number:.1f}C"


def fmt_pct(value: Any) -> str:
    number = safe_float(value)
    if number is None:
        return "n/a"
    if abs(number) <= 1.0:
        number *= 100.0
    return f"{number:.0f}%"


def write_json(path: Path, rows: Sequence[Mapping[str, Any]], summary: Mapping[str, Any], source_paths: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": 1,
        "generated_at_utc": generated_now(),
        "mode": "shadow_only",
        "source_paths": dict(source_paths),
        "summary": summary,
        "rows": list(rows),
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "icao",
        "city",
        "local_date",
        "truth_finality",
        "truth_max_c",
        "truth_bucket_c",
        "truth_peak_timestamp_utc",
        "truth_peak_local_time",
        "truth_peak_day_state",
        "truth_peak_observed_max_c",
        "truth_peak_current_temp_c",
        "truth_peak_source",
        "observed_max_seen_c",
        "latest_day_state",
        "latest_boundary_risk",
        "latest_source_divergence_status",
        "latest_market_leader",
        "leader_switch_count",
        "final_bucket_seen_as_leader",
        "has_herbie",
        "herbie_cycle_utc",
        "herbie_forecast_tmax_c",
        "herbie_best_bucket_c",
        "herbie_best_probability",
        "herbie_probability_assigned_to_truth",
        "herbie_bucket_error",
        "herbie_abs_bucket_error",
        "herbie_tmax_error_c",
        "case_class",
        "lesson_count",
        "lesson_ids",
        "market_leader_path",
        "temperature_path",
        "herbie_probability_summary",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def write_runs_jsonl(path: Path, summary: Mapping[str, Any], source_paths: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "generated_at_utc": generated_now(),
        "mode": "shadow_only",
        "summary": summary,
        "source_paths": dict(source_paths),
    }
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")


def write_markdown(path: Path, rows: Sequence[Mapping[str, Any]], summary: Mapping[str, Any], source_paths: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    misses = [
        row
        for row in rows
        if row.get("has_herbie") and row.get("truth_finality") == "confirmed" and safe_float(row.get("herbie_bucket_error")) not in (None, 0.0)
    ]
    misses = sorted(misses, key=lambda row: (safe_float(row.get("herbie_abs_bucket_error")) or 0.0), reverse=True)[:12]
    interesting = [
        row
        for row in rows
        if row.get("lesson_count") or row.get("leader_switch_count") or row.get("case_class") in {"herbie_too_warm", "herbie_too_cold"}
    ][:20]

    lines = [
        "# Polymeteo 2.0 Historical Replay",
        "",
        f"Generated: `{generated_now()}`",
        "",
        "Mode: shadow-only. This report does not change cards, signals, BUY/WAIT/NO, sizing, or execution.",
        "",
        "## Summary",
        "",
        f"- City-days: `{summary.get('rows')}`",
        f"- With Herbie: `{summary.get('with_herbie')}`",
        f"- Scored Herbie rows: `{summary.get('scored')}`",
        f"- Confirmed scored rows: `{summary.get('confirmed_scored')}`",
        f"- Exact hit confirmed: `{fmt_pct(summary.get('exact_hit_rate_confirmed'))}`",
        f"- Within +/-1 bucket confirmed: `{fmt_pct(summary.get('within_one_rate_confirmed'))}`",
        f"- Provisional with Herbie: `{summary.get('provisional_with_herbie')}`",
        f"- Pending with Herbie: `{summary.get('pending_with_herbie')}`",
        f"- Mean abs bucket error confirmed: `{summary.get('mean_abs_bucket_error_confirmed')}`",
        f"- Mean Tmax error confirmed: `{summary.get('mean_tmax_error_c_confirmed')}`",
        "",
        "## By City",
        "",
        "| City | Days | Herbie | Scored | Exact | +/-1 | Warm miss | Cold miss | Pending |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for item in summary.get("by_city") or []:
        lines.append(
            f"| {item.get('city')} / {item.get('icao')} | {item.get('rows')} | {item.get('with_herbie')} | "
            f"{item.get('scored')} | {fmt_pct(item.get('exact_hit_rate'))} | {fmt_pct(item.get('within_one_rate'))} | "
            f"{item.get('too_warm')} | {item.get('too_cold')} | {item.get('pending_truth')} |"
        )

    lines.extend(["", "## Largest Herbie Misses", ""])
    if not misses:
        lines.append("- No scored Herbie misses yet.")
    for row in misses:
        lines.append(
            f"- `{row.get('local_date')}` {row.get('city')} / `{row.get('icao')}`: "
            f"truth `{fmt_temp(row.get('truth_bucket_c'))}`, Herbie `{fmt_temp(row.get('herbie_best_bucket_c'))}`, "
            f"error `{row.get('herbie_bucket_error')}`, class `{row.get('case_class')}`, "
            f"market `{row.get('latest_market_leader')}`."
        )

    lines.extend(["", "## Interesting Replays", ""])
    if not interesting:
        lines.append("- No interesting cases selected yet.")
    for row in interesting:
        lines.extend(
            [
                f"### {row.get('local_date')} {row.get('city')} / {row.get('icao')}",
                "",
                (
                    f"- Fact: `{fmt_temp(row.get('truth_bucket_c'))}` "
                    f"({row.get('truth_finality')}, max `{fmt_temp(row.get('truth_max_c'))}`)."
                ),
                (
                    f"- Herbie: bucket `{fmt_temp(row.get('herbie_best_bucket_c'))}`, "
                    f"P(truth) `{fmt_pct(row.get('herbie_probability_assigned_to_truth'))}`, "
                    f"error `{row.get('herbie_bucket_error')}`, class `{row.get('case_class')}`."
                ),
                f"- Market path: `{row.get('market_leader_path') or 'n/a'}`",
                f"- Weather path: `{row.get('temperature_path') or 'n/a'}`",
            ]
        )
        if row.get("lesson_ids"):
            lines.append(f"- Lessons: `{row.get('lesson_ids')}`")
        lines.append("")

    lines.extend(["## Source Paths", ""])
    for key, value in source_paths.items():
        lines.append(f"- `{key}`: `{value}`")
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
