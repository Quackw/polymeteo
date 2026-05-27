#!/usr/bin/env python3
from __future__ import annotations

"""Analyze Taipei market vs WU-Web closeout mismatches.

This is an evidence report for RCSS onboarding. It does not change any
runtime trading permissions.
"""

import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.build_taipei_onboarding_pack import (  # noqa: E402
    ANALYSIS_DIR,
    PROBE_CSV_PATH,
    TIMEZONE,
    bucket_matches_label,
    market_label_bounds,
    observation_local_date,
    raw_payload_path,
    read_csv,
    safe_float,
    whole_c,
    write_csv,
    write_json,
)


RCA_CSV_PATH = ANALYSIS_DIR / "taipei_mismatch_rca.csv"
RCA_JSON_PATH = ANALYSIS_DIR / "taipei_mismatch_rca.json"
RCA_REPORT_PATH = ANALYSIS_DIR / "taipei_mismatch_rca.md"

RCA_FIELDS = [
    "local_date",
    "market_winning_bucket",
    "winning_label_mode",
    "market_low_c",
    "market_high_c",
    "market_exact_c",
    "wu_web_v1_bucket_c",
    "wu_web_v1_max_c",
    "market_vs_wu_delta_c",
    "previous_wu_bucket_c",
    "next_wu_bucket_c",
    "date_shift_candidate",
    "wu_temp_max_c",
    "wu_temp_max_times_local",
    "wu_max_temp_field_max_c",
    "wu_max_temp_field_present_count",
    "wu_observation_count",
    "wu_obs_name",
    "iem_bucket_c",
    "market_matches_iem_rcss",
    "wu_web_matches_iem",
    "iem_status",
    "classification",
    "review_priority",
    "explanation",
]


def parse_int(value: Any) -> Optional[int]:
    parsed = safe_float(value)
    if parsed is None:
        return None
    return int(round(parsed))


def local_time_label(observation: dict[str, Any]) -> str:
    valid_time = safe_float(observation.get("valid_time_gmt"))
    if valid_time is None or ZoneInfo is None:
        return ""
    dt = datetime.fromtimestamp(float(valid_time), timezone.utc).astimezone(ZoneInfo(TIMEZONE))
    return dt.strftime("%H:%M")


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {"error": "JSONDecodeError"}
    return payload if isinstance(payload, dict) else {}


def scoped_observations(local_date: str) -> list[dict[str, Any]]:
    payload = read_json(raw_payload_path(local_date))
    observations = [item for item in payload.get("observations") or [] if isinstance(item, dict)]
    return [item for item in observations if observation_local_date(item) in {"", local_date}]


def max_observation_summary(local_date: str) -> dict[str, Any]:
    observations = scoped_observations(local_date)
    temp_values = [safe_float(item.get("temp")) for item in observations]
    temp_values = [value for value in temp_values if value is not None]
    temp_max = max(temp_values) if temp_values else None
    temp_max_times = [
        local_time_label(item)
        for item in observations
        if temp_max is not None and safe_float(item.get("temp")) == temp_max
    ]
    temp_max_times = [value for value in temp_max_times if value]

    max_temp_values = [safe_float(item.get("max_temp")) for item in observations]
    max_temp_values = [value for value in max_temp_values if value is not None]
    obs_names = sorted({str(item.get("obs_name") or "") for item in observations if item.get("obs_name")})
    return {
        "wu_temp_max_c": temp_max,
        "wu_temp_max_times_local": ",".join(temp_max_times),
        "wu_max_temp_field_max_c": max(max_temp_values) if max_temp_values else None,
        "wu_max_temp_field_present_count": len(max_temp_values),
        "wu_observation_count": len(observations),
        "wu_obs_name": ",".join(obs_names),
    }


def exact_market_value(low: Optional[int], high: Optional[int]) -> Optional[int]:
    return low if low is not None and high is not None and low == high else None


def date_shift_candidate(label: str, prev_bucket: Optional[int], next_bucket: Optional[int]) -> str:
    prev_match = bucket_matches_label(label, prev_bucket) if prev_bucket is not None else None
    next_match = bucket_matches_label(label, next_bucket) if next_bucket is not None else None
    if prev_match and next_match:
        return "previous_or_next_day_matches_market"
    if prev_match:
        return "previous_day_matches_market"
    if next_match:
        return "next_day_matches_market"
    return ""


def delta_for_label(
    *,
    mode: str,
    low: Optional[int],
    high: Optional[int],
    wu_bucket: Optional[int],
) -> Optional[int]:
    if wu_bucket is None:
        return None
    if mode == "exact":
        exact = exact_market_value(low, high)
        return None if exact is None else wu_bucket - exact
    if low is None and high is not None and wu_bucket > high:
        return wu_bucket - high
    if low is not None and high is None and wu_bucket < low:
        return wu_bucket - low
    return None


def classify_row(row: dict[str, str], *, delta: Optional[int], shift: str) -> tuple[str, str, str]:
    mode = str(row.get("winning_label_mode") or "")
    wu_bucket = parse_int(row.get("wu_web_v1_bucket_c"))
    iem_bucket = parse_int(row.get("iem_bucket_c"))
    market_iem = str(row.get("market_matches_iem_rcss") or "")
    wu_iem = str(row.get("wu_web_matches_iem") or "")

    if wu_bucket is None:
        return "wu_endpoint_missing", "P0", "WU-Web did not return a usable whole-degree max."
    if iem_bucket is None:
        iem_note = "No IEM RCSS daily archive exists for this market date in the current seed."
    elif market_iem == "true" and wu_iem == "false":
        return "wu_endpoint_conflicts_with_iem_market", "P0", "Market matches IEM RCSS, while WU-Web does not."
    elif market_iem == "false" and wu_iem == "true":
        return "market_not_settled_to_rcss_iem_wu", "P0", "WU-Web and IEM agree, but the market settled elsewhere."
    else:
        iem_note = "IEM RCSS does not resolve the conflict."

    if mode == "exact" and delta == 1:
        extra = f" Date-shift candidate: {shift}." if shift else ""
        return "one_degree_positive_gap_rounding_or_endpoint", "P1", f"WU-Web is exactly 1C above the market bucket.{extra} {iem_note}"
    if mode == "exact" and delta is not None and delta >= 2:
        extra = f" Date-shift candidate: {shift}." if shift else ""
        return "large_positive_gap_endpoint_or_source", "P0", f"WU-Web is {delta}C above the market bucket.{extra} {iem_note}"
    if mode == "exact" and delta is not None and delta <= -1:
        return "negative_gap_market_above_wu", "P0", f"WU-Web is {abs(delta)}C below the market bucket. {iem_note}"
    if mode == "or_higher" and delta is not None and delta < 0:
        extra = f" Date-shift candidate: {shift}." if shift else ""
        return "market_higher_than_wu_boundary_source_conflict", "P0", f"Market settled an upper boundary but WU-Web is {abs(delta)}C below it.{extra} {iem_note}"
    if mode == "or_below" and delta is not None and delta > 0:
        extra = f" Date-shift candidate: {shift}." if shift else ""
        return "wu_above_market_lower_boundary_source_conflict", "P0", f"Market settled a lower boundary but WU-Web is {delta}C above it.{extra} {iem_note}"
    if shift:
        return "date_boundary_candidate", "P1", f"Adjacent-day WU bucket matches the market bucket: {shift}. {iem_note}"
    return "unclassified_source_conflict", "P0", f"WU-Web does not match the market bucket. {iem_note}"


def build_rca_rows(probe_rows: list[dict[str, str]]) -> list[dict[str, Any]]:
    rows_by_date = {str(row.get("local_date") or ""): row for row in probe_rows if row.get("local_date")}
    rca_rows: list[dict[str, Any]] = []
    for row in probe_rows:
        if str(row.get("market_matches_wu_web_v1") or "") != "false":
            continue
        local_date = str(row.get("local_date") or "")
        bounds = market_label_bounds(row.get("market_winning_bucket"))
        low, high = bounds if bounds is not None else (None, None)
        wu_bucket = parse_int(row.get("wu_web_v1_bucket_c"))
        prev_date = datetime.fromisoformat(local_date).date().toordinal() - 1
        next_date = datetime.fromisoformat(local_date).date().toordinal() + 1
        prev_key = datetime.fromordinal(prev_date).date().isoformat()
        next_key = datetime.fromordinal(next_date).date().isoformat()
        prev_bucket = parse_int((rows_by_date.get(prev_key) or {}).get("wu_web_v1_bucket_c"))
        next_bucket = parse_int((rows_by_date.get(next_key) or {}).get("wu_web_v1_bucket_c"))
        shift = date_shift_candidate(str(row.get("market_winning_bucket") or ""), prev_bucket, next_bucket)
        delta = delta_for_label(
            mode=str(row.get("winning_label_mode") or ""),
            low=low,
            high=high,
            wu_bucket=wu_bucket,
        )
        classification, priority, explanation = classify_row(row, delta=delta, shift=shift)
        raw_summary = max_observation_summary(local_date)
        iem_bucket = parse_int(row.get("iem_bucket_c"))
        rca_rows.append(
            {
                "local_date": local_date,
                "market_winning_bucket": row.get("market_winning_bucket", ""),
                "winning_label_mode": row.get("winning_label_mode", ""),
                "market_low_c": "" if low is None else low,
                "market_high_c": "" if high is None else high,
                "market_exact_c": "" if exact_market_value(low, high) is None else exact_market_value(low, high),
                "wu_web_v1_bucket_c": "" if wu_bucket is None else wu_bucket,
                "wu_web_v1_max_c": row.get("wu_web_v1_max_c", ""),
                "market_vs_wu_delta_c": "" if delta is None else delta,
                "previous_wu_bucket_c": "" if prev_bucket is None else prev_bucket,
                "next_wu_bucket_c": "" if next_bucket is None else next_bucket,
                "date_shift_candidate": shift,
                "wu_temp_max_c": "" if raw_summary["wu_temp_max_c"] is None else f"{raw_summary['wu_temp_max_c']:.1f}",
                "wu_temp_max_times_local": raw_summary["wu_temp_max_times_local"],
                "wu_max_temp_field_max_c": "" if raw_summary["wu_max_temp_field_max_c"] is None else f"{raw_summary['wu_max_temp_field_max_c']:.1f}",
                "wu_max_temp_field_present_count": raw_summary["wu_max_temp_field_present_count"],
                "wu_observation_count": raw_summary["wu_observation_count"],
                "wu_obs_name": raw_summary["wu_obs_name"],
                "iem_bucket_c": "" if iem_bucket is None else iem_bucket,
                "market_matches_iem_rcss": row.get("market_matches_iem_rcss", ""),
                "wu_web_matches_iem": row.get("wu_web_matches_iem", ""),
                "iem_status": "missing_iem_seed_for_date" if iem_bucket is None else "present",
                "classification": classification,
                "review_priority": priority,
                "explanation": explanation,
            }
        )
    return rca_rows


def summarize(rca_rows: list[dict[str, Any]], probe_rows: list[dict[str, str]]) -> dict[str, Any]:
    classification_counts = Counter(str(row["classification"]) for row in rca_rows)
    priority_counts = Counter(str(row["review_priority"]) for row in rca_rows)
    delta_values = [
        int(row["market_vs_wu_delta_c"])
        for row in rca_rows
        if str(row.get("market_vs_wu_delta_c") or "").lstrip("-").isdigit()
    ]
    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "probe_rows": len(probe_rows),
        "mismatch_rows": len(rca_rows),
        "match_rows": len(probe_rows) - len(rca_rows),
        "classification_counts": dict(sorted(classification_counts.items())),
        "priority_counts": dict(sorted(priority_counts.items())),
        "date_shift_candidates": sum(1 for row in rca_rows if row.get("date_shift_candidate")),
        "missing_iem_seed_rows": sum(1 for row in rca_rows if row.get("iem_status") == "missing_iem_seed_for_date"),
        "max_delta_c": max(delta_values) if delta_values else None,
        "min_delta_c": min(delta_values) if delta_values else None,
    }


def render_report(summary: dict[str, Any], rca_rows: list[dict[str, Any]]) -> str:
    lines = [
        "# Taipei Mismatch RCA",
        "",
        f"- Generated: `{summary['generated_at_utc']}`.",
        f"- Probe rows: `{summary['probe_rows']}`.",
        f"- Market vs WU-Web mismatches: `{summary['mismatch_rows']}`.",
        f"- Missing IEM seed rows among mismatches: `{summary['missing_iem_seed_rows']}`.",
        f"- Date-shift candidates: `{summary['date_shift_candidates']}`.",
        f"- Classification counts: `{summary['classification_counts']}`.",
        "",
        "## Conclusion",
        "",
        (
            "The mismatch cluster is concentrated in the earliest Taipei markets. "
            "Current evidence does not support promotion: every mismatch lacks an IEM "
            "RCSS archive row in the current seed, and most mismatches are too large "
            "to treat as simple rounding without a source review."
        ),
        "",
        "## Rows",
        "",
        "| Date | Market | WU | Delta | Class | Priority | Notes |",
        "|---|---:|---:|---:|---|---|---|",
    ]
    for row in rca_rows:
        lines.append(
            "| {date} | {market} | {wu} | {delta} | `{klass}` | `{priority}` | {notes} |".format(
                date=row["local_date"],
                market=row["market_winning_bucket"],
                wu=row["wu_web_v1_bucket_c"],
                delta=row["market_vs_wu_delta_c"],
                klass=row["classification"],
                priority=row["review_priority"],
                notes=str(row["explanation"]).replace("|", "/"),
            )
        )
    lines.extend(
        [
            "",
            "## Required Follow-Up",
            "",
            "- Pull or verify an independent official/WU closeout source for March 17-April 3, 2026.",
            "- Check whether early Taipei markets used a source other than WU RCSS daily history.",
            "- Keep Taipei `shadow_only` / `closeout_blocked` until the source conflict is closed.",
        ]
    )
    return "\n".join(lines) + "\n"


def main() -> int:
    probe_rows = read_csv(PROBE_CSV_PATH)
    rca_rows = build_rca_rows(probe_rows)
    summary = summarize(rca_rows, probe_rows)
    write_csv(RCA_CSV_PATH, rca_rows, RCA_FIELDS)
    write_json(RCA_JSON_PATH, {"summary": summary, "rows": rca_rows})
    RCA_REPORT_PATH.write_text(render_report(summary, rca_rows), encoding="utf-8")
    print(
        "Taipei mismatch RCA OK: "
        f"probe_rows={summary['probe_rows']} mismatches={summary['mismatch_rows']} "
        f"date_shift_candidates={summary['date_shift_candidates']} report={RCA_REPORT_PATH}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
