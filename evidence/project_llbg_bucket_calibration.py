from __future__ import annotations

"""
ARCH_TAG: canonical-analysis
ARCH_ROLE: LLBG archive bucketing, shadow calibration, and model/runtime comparison.
"""

import csv
import math
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from project_paths import BASE_DIR


ARCHIVE_PATH = Path("reports/analysis/llbg_hourly_archive.csv")
CALIBRATION_METRICS_PATH = Path("reports/analysis/polymeteo_temperature_calibration_metrics.csv")
SOURCE_BACKTEST_SUMMARY_PATH = Path("reports/analysis/source_backtest_summary.csv")
BACKTEST_CLOSEOUT_ACCUMULATOR_PATH = Path("reports/analysis/backtest_closeout_accumulator.csv")

BUCKET_POLICY_REPORT_PATH = Path("reports/analysis/llbg_bucket_policy.md")
SHADOW_CALIBRATION_CSV_PATH = Path("reports/analysis/llbg_shadow_calibration.csv")
MODEL_COMPARISON_REPORT_PATH = Path("reports/analysis/llbg_model_comparison.md")
POLICY_RECOMMENDATION_REPORT_PATH = Path("reports/analysis/llbg_policy_recommendation.md")
DAILY_MAX_RECONSTRUCTION_CSV_PATH = Path("reports/analysis/llbg_daily_max_reconstruction.csv")

POLICIES = ("max_preserving", "last_valid", "hybrid")


def _clean(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _safe_float(value: Any) -> Optional[float]:
    text = _clean(value)
    if not text:
        return None
    try:
        number = float(text)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _round(value: Optional[float], digits: int = 2) -> str:
    if value is None or not math.isfinite(value):
        return ""
    return f"{round(float(value), digits):.{digits}f}"


def _read_csv_rows(path: Path) -> List[Dict[str, str]]:
    try:
        with path.open("r", encoding="utf-8", newline="") as handle:
            return [dict(row) for row in csv.DictReader(handle)]
    except OSError:
        return []


def _write_csv_rows(path: Path, rows: Sequence[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames: List[str] = []
    for row in rows:
        for key in row.keys():
            if key not in fieldnames:
                fieldnames.append(key)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _parse_dt(value: str) -> Optional[datetime]:
    text = _clean(value)
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _nearest_bucket(value: Optional[float]) -> Optional[int]:
    if value is None:
        return None
    return int(math.floor(value + 0.5))


def load_llbg_archive_rows(repo_root: Path) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for row in _read_csv_rows(repo_root / ARCHIVE_PATH):
        timestamp_utc = _parse_dt(row.get("timestamp_utc", ""))
        timestamp_local = _parse_dt(row.get("timestamp_local", ""))
        temperature = _safe_float(row.get("temperature_c"))
        if timestamp_utc is None or timestamp_local is None:
            continue
        rows.append(
            {
                "timestamp_utc": timestamp_utc.astimezone(timezone.utc),
                "timestamp_local": timestamp_local,
                "local_date": timestamp_local.date().isoformat(),
                "local_hour": timestamp_local.replace(minute=0, second=0, microsecond=0).isoformat(),
                "temperature_c": temperature,
                "dew_point_c": _safe_float(row.get("dew_point_c")),
                "pressure_hpa": _safe_float(row.get("pressure_hpa")),
                "wind_speed": _safe_float(row.get("wind_speed")),
                "wind_direction": _safe_float(row.get("wind_direction")),
                "visibility_m": _safe_float(row.get("visibility_m")),
                "clouds": _clean(row.get("clouds")),
                "source_name": _clean(row.get("source_name")),
                "source_quality": _clean(row.get("source_quality")),
                "source_conflict": _clean(row.get("source_conflict")),
                "raw_observation": _clean(row.get("raw_observation")),
            }
        )
    rows.sort(key=lambda row: row["timestamp_utc"])
    return rows


def _latest_valid_value(rows: Sequence[Dict[str, Any]], field: str) -> Any:
    for row in sorted(rows, key=lambda item: item["timestamp_utc"], reverse=True):
        value = row.get(field)
        if value is not None and _clean(value):
            return value
    return None


def _max_temperature_row(rows: Sequence[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    candidates = [row for row in rows if row.get("temperature_c") is not None]
    if not candidates:
        return None
    return max(candidates, key=lambda row: (float(row["temperature_c"]), row["timestamp_utc"]))


def build_hourly_bucket_rows(rows: Sequence[Dict[str, Any]], policy: str) -> List[Dict[str, Any]]:
    grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[str(row["local_hour"])].append(row)

    bucketed: List[Dict[str, Any]] = []
    for hour_key, hour_rows in grouped.items():
        hour_rows = sorted(hour_rows, key=lambda item: item["timestamp_utc"])
        max_row = _max_temperature_row(hour_rows)
        last_temp_row = next((row for row in reversed(hour_rows) if row.get("temperature_c") is not None), None)
        latest_row = hour_rows[-1]

        if policy == "last_valid":
            chosen = last_temp_row or latest_row
            temp_value = chosen.get("temperature_c")
            support_source = chosen
            representative_timestamp = chosen["timestamp_local"]
        elif policy == "max_preserving":
            chosen = max_row or latest_row
            temp_value = chosen.get("temperature_c")
            support_source = chosen
            representative_timestamp = chosen["timestamp_local"]
        elif policy == "hybrid":
            chosen = max_row or latest_row
            temp_value = chosen.get("temperature_c")
            support_source = latest_row
            representative_timestamp = chosen["timestamp_local"]
        else:
            raise ValueError(f"unknown bucket policy: {policy}")

        bucketed.append(
            {
                "policy": policy,
                "local_hour": hour_key,
                "local_date": chosen["local_date"] if chosen else latest_row["local_date"],
                "timestamp_utc": (chosen if policy != "hybrid" else latest_row)["timestamp_utc"],
                "timestamp_local": representative_timestamp,
                "temperature_c": temp_value,
                "dew_point_c": _latest_valid_value([support_source], "dew_point_c"),
                "pressure_hpa": _latest_valid_value([support_source], "pressure_hpa"),
                "wind_speed": _latest_valid_value([support_source], "wind_speed"),
                "wind_direction": _latest_valid_value([support_source], "wind_direction"),
                "visibility_m": _latest_valid_value([support_source], "visibility_m"),
                "clouds": _latest_valid_value([support_source], "clouds"),
                "source_conflict_count": sum(1 for row in hour_rows if row.get("source_conflict")),
                "raw_observation_count": len(hour_rows),
            }
        )
    bucketed.sort(key=lambda row: row["local_hour"])
    return bucketed


def _daily_max(rows: Sequence[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[str(row["local_date"])].append(row)

    daily: Dict[str, Dict[str, Any]] = {}
    for local_date, day_rows in grouped.items():
        max_row = _max_temperature_row(day_rows)
        temps = [row.get("temperature_c") for row in day_rows if row.get("temperature_c") is not None]
        source_counter = Counter(row.get("source_name") for row in day_rows if row.get("source_name"))
        daily[local_date] = {
            "local_date": local_date,
            "observation_count": len(day_rows),
            "hourly_bucket_count": len({str(row["local_hour"]) for row in day_rows}),
            "max_c": float(max_row["temperature_c"]) if max_row and max_row.get("temperature_c") is not None else None,
            "max_time_local": max_row["timestamp_local"].isoformat(timespec="seconds") if max_row else "",
            "min_c": min(temps) if temps else None,
            "conflict_count": sum(1 for row in day_rows if row.get("source_conflict")),
            "primary_with_iem_support_rows": source_counter.get("NOAA_ISD+IEM_ASOS", 0),
            "noaa_only_rows": source_counter.get("NOAA_ISD", 0),
            "iem_only_rows": source_counter.get("IEM_ASOS", 0),
        }
    return daily


def build_daily_max_reconstruction_rows(rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    raw_daily = _daily_max(rows)
    policy_daily: Dict[str, Dict[str, Dict[str, Any]]] = {
        policy: _daily_max(build_hourly_bucket_rows(rows, policy)) for policy in POLICIES
    }

    output: List[Dict[str, Any]] = []
    for local_date in sorted(raw_daily):
        raw = raw_daily[local_date]
        row: Dict[str, Any] = {
            "local_date": local_date,
            "raw_max_c": _round(raw.get("max_c"), 1),
            "raw_max_time_local": raw.get("max_time_local", ""),
            "raw_min_c": _round(raw.get("min_c"), 1),
            "observation_count": raw.get("observation_count", 0),
            "hourly_bucket_count": raw.get("hourly_bucket_count", 0),
            "conflict_count": raw.get("conflict_count", 0),
            "primary_with_iem_support_rows": raw.get("primary_with_iem_support_rows", 0),
            "noaa_only_rows": raw.get("noaa_only_rows", 0),
            "iem_only_rows": raw.get("iem_only_rows", 0),
        }
        raw_max = raw.get("max_c")
        for policy in POLICIES:
            daily = policy_daily[policy].get(local_date, {})
            policy_max = daily.get("max_c")
            delta = (float(policy_max) - float(raw_max)) if policy_max is not None and raw_max is not None else None
            row[f"{policy}_max_c"] = _round(policy_max, 1)
            row[f"{policy}_delta_c"] = _round(delta, 2)
            row[f"{policy}_max_time_local"] = daily.get("max_time_local", "")
            row[f"{policy}_same_integer_bucket"] = (
                _nearest_bucket(policy_max) == _nearest_bucket(raw_max)
                if policy_max is not None and raw_max is not None
                else ""
            )
        max_preserving = _safe_float(row.get("max_preserving_max_c"))
        last_valid = _safe_float(row.get("last_valid_max_c"))
        sensitivity = (max_preserving - last_valid) if max_preserving is not None and last_valid is not None else None
        row["bucket_sensitivity_c"] = _round(sensitivity, 2)
        row["last_valid_lost_daily_max"] = bool(sensitivity and sensitivity > 0.05)
        output.append(row)
    return output


def _metric_summary(deltas: Sequence[float]) -> Dict[str, float]:
    if not deltas:
        return {"n": 0, "mae": 0.0, "bias": 0.0, "rmse": 0.0, "exact_rate": 0.0, "within_0_5_rate": 0.0}
    n = len(deltas)
    mae = sum(abs(delta) for delta in deltas) / n
    bias = sum(deltas) / n
    rmse = math.sqrt(sum(delta * delta for delta in deltas) / n)
    exact = sum(1 for delta in deltas if abs(delta) <= 0.05) / n
    within = sum(1 for delta in deltas if abs(delta) <= 0.5) / n
    return {"n": n, "mae": mae, "bias": bias, "rmse": rmse, "exact_rate": exact, "within_0_5_rate": within}


def build_policy_metric_rows(daily_rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for policy in POLICIES:
        deltas: List[float] = []
        bucket_hits = 0
        comparable = 0
        max_lost_days = 0
        max_lost_gt_0_5_days = 0
        max_created_days = 0
        conflict_days = 0
        sensitivity_values: List[float] = []
        for row in daily_rows:
            raw_max = _safe_float(row.get("raw_max_c"))
            policy_max = _safe_float(row.get(f"{policy}_max_c"))
            if raw_max is None or policy_max is None:
                continue
            delta = policy_max - raw_max
            deltas.append(delta)
            comparable += 1
            if _nearest_bucket(raw_max) == _nearest_bucket(policy_max):
                bucket_hits += 1
            if delta < -0.05:
                max_lost_days += 1
            if delta < -0.5:
                max_lost_gt_0_5_days += 1
            if delta > 0.05:
                max_created_days += 1
            if int(row.get("conflict_count") or 0) > 0:
                conflict_days += 1
            sensitivity_values.append(abs(delta))
        summary = _metric_summary(deltas)
        if policy in {"max_preserving", "hybrid"}:
            recommended_use = "daily_max_reconstruction_and_backtest"
            verdict = "approved_shadow"
        else:
            recommended_use = "runtime_like_state_snapshots_only"
            verdict = "limited_shadow"
        rows.append(
            {
                "section": "bucket_policy",
                "item": policy,
                "n_days": summary["n"],
                "mae_c": _round(summary["mae"], 3),
                "bias_c": _round(summary["bias"], 3),
                "rmse_c": _round(summary["rmse"], 3),
                "exact_daily_max_rate": _round(summary["exact_rate"], 3),
                "within_0_5c_rate": _round(summary["within_0_5_rate"], 3),
                "integer_bucket_hit_rate": _round((bucket_hits / comparable) if comparable else 0.0, 3),
                "max_lost_days": max_lost_days,
                "max_lost_gt_0_5_days": max_lost_gt_0_5_days,
                "max_created_days": max_created_days,
                "conflict_day_rate": _round((conflict_days / comparable) if comparable else 0.0, 3),
                "avg_bucket_sensitivity_c": _round((sum(sensitivity_values) / len(sensitivity_values)) if sensitivity_values else 0.0, 3),
                "max_bucket_sensitivity_c": _round(max(sensitivity_values) if sensitivity_values else 0.0, 3),
                "overlap_with_archive_days": comparable,
                "recommended_use": recommended_use,
                "verdict": verdict,
                "notes": _policy_note(policy, max_lost_days, max_lost_gt_0_5_days),
            }
        )
    return rows


def _policy_note(policy: str, max_lost_days: int, max_lost_gt_0_5_days: int) -> str:
    if policy == "max_preserving":
        return "temperature max is preserved; support fields follow the max observation row"
    if policy == "hybrid":
        return "temperature max is preserved while support fields follow the latest observation in the hour"
    return f"can miss intra-hour peaks; lost max on {max_lost_days} days, with {max_lost_gt_0_5_days} days above 0.5C loss"


def _load_existing_metric_row(repo_root: Path, scope: str, segment_value: str) -> Optional[Dict[str, str]]:
    for row in _read_csv_rows(repo_root / CALIBRATION_METRICS_PATH):
        if _clean(row.get("scope")) == scope and _clean(row.get("segment")) == "station" and _clean(row.get("segment_value")) == segment_value:
            return row
    return None


def _load_source_backtest_llbg(repo_root: Path) -> Optional[Dict[str, str]]:
    for row in _read_csv_rows(repo_root / SOURCE_BACKTEST_SUMMARY_PATH):
        if _clean(row.get("scope")) == "city_day_backtest" and _clean(row.get("segment")) == "icao" and _clean(row.get("segment_value")) == "LLBG":
            return row
    return None


def _load_closeout_llbg(repo_root: Path) -> Optional[Dict[str, str]]:
    for row in _read_csv_rows(repo_root / BACKTEST_CLOSEOUT_ACCUMULATOR_PATH):
        if _clean(row.get("icao")) == "LLBG":
            return row
    return None


def build_runtime_comparison_rows(repo_root: Path) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for scope, label in [
        ("intraday_temperature", "current_intraday_temperature_baseline"),
        ("station_day_temperature", "current_station_day_temperature_baseline"),
    ]:
        metric = _load_existing_metric_row(repo_root, scope, "LLBG")
        if not metric:
            continue
        rows.append(
            {
                "section": "current_runtime_baseline",
                "item": label,
                "n_days": _clean(metric.get("n")),
                "mae_c": _clean(metric.get("mae")),
                "bias_c": _clean(metric.get("bias")),
                "rmse_c": _clean(metric.get("rmse")),
                "exact_daily_max_rate": _clean(metric.get("exact_share") or metric.get("exact_rate")),
                "within_0_5c_rate": "",
                "integer_bucket_hit_rate": _clean(metric.get("contract_hit_rate")),
                "max_lost_days": "",
                "max_lost_gt_0_5_days": "",
                "max_created_days": "",
                "conflict_day_rate": "",
                "avg_bucket_sensitivity_c": "",
                "max_bucket_sensitivity_c": "",
                "overlap_with_archive_days": 0,
                "recommended_use": "comparison_baseline_only",
                "verdict": "no_direct_overlap",
                "notes": "Existing runtime calibration is from current backtest/runtime windows, not the 2023-2025 LLBG archive.",
            }
        )

    source_backtest = _load_source_backtest_llbg(repo_root)
    if source_backtest:
        rows.append(
            {
                "section": "current_runtime_baseline",
                "item": "source_backtest_city_day_llbg",
                "n_days": _clean(source_backtest.get("row_count")),
                "mae_c": _clean(source_backtest.get("tmax_mae")),
                "bias_c": "",
                "rmse_c": "",
                "exact_daily_max_rate": "",
                "within_0_5c_rate": "",
                "integer_bucket_hit_rate": "",
                "max_lost_days": "",
                "max_lost_gt_0_5_days": "",
                "max_created_days": "",
                "conflict_day_rate": "",
                "avg_bucket_sensitivity_c": "",
                "max_bucket_sensitivity_c": "",
                "overlap_with_archive_days": 0,
                "recommended_use": "comparison_baseline_only",
                "verdict": "no_direct_overlap",
                "notes": "Useful as current source reliability baseline; not a date-matched archive comparison.",
            }
        )

    closeout = _load_closeout_llbg(repo_root)
    if closeout:
        rows.append(
            {
                "section": "current_runtime_baseline",
                "item": "closeout_accumulator_llbg",
                "n_days": _clean(closeout.get("matched_closeout_days")),
                "mae_c": "",
                "bias_c": "",
                "rmse_c": "",
                "exact_daily_max_rate": "",
                "within_0_5c_rate": "",
                "integer_bucket_hit_rate": "",
                "max_lost_days": "",
                "max_lost_gt_0_5_days": "",
                "max_created_days": "",
                "conflict_day_rate": "",
                "avg_bucket_sensitivity_c": "",
                "max_bucket_sensitivity_c": "",
                "overlap_with_archive_days": 0,
                "recommended_use": "coverage_baseline_only",
                "verdict": _clean(closeout.get("accumulation_status")),
                "notes": f"snapshot_days={closeout.get('snapshot_days')}; pending={closeout.get('pending_dates')}; historical archive can strengthen future closeout joins after a date-matched join layer exists.",
            }
        )
    return rows


def build_shadow_calibration_rows(repo_root: Path, daily_rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return build_policy_metric_rows(daily_rows) + build_runtime_comparison_rows(repo_root)


def _markdown_table(rows: Sequence[Dict[str, Any]], columns: Sequence[str]) -> List[str]:
    lines = [
        "| " + " | ".join(columns) + " |",
        "| " + " | ".join("---" for _ in columns) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(_clean(row.get(column)) for column in columns) + " |")
    return lines


def render_bucket_policy_report(policy_rows: Sequence[Dict[str, Any]], daily_rows: Sequence[Dict[str, Any]]) -> str:
    last_valid = next((row for row in policy_rows if row.get("item") == "last_valid"), {})
    sensitivity_days = sum(1 for row in daily_rows if _clean(row.get("last_valid_lost_daily_max")) == "True")
    lines = [
        "# LLBG Bucket Policy",
        "",
        "Scope: LLBG airport-observation archive, 2023-01-01 to 2025-12-31. This is shadow-only and does not change live truth, settlement truth, or alert paths.",
        "",
        "## Allowed Policies",
        "",
        "- `max_preserving`: one row per local hour; temperature is the maximum valid airport observation inside that hour. Best for daily max reconstruction.",
        "- `last_valid`: one row per local hour; values come from the latest valid observation in that hour. Best for runtime-like state replay, but it can miss intra-hour peaks.",
        "- `hybrid`: temperature is max-preserving, while pressure/wind/visibility/cloud support uses the latest representative observation. Best default for model/backtest features.",
        "",
        "## Policy Metrics",
        "",
    ]
    lines.extend(
        _markdown_table(
            [row for row in policy_rows if row.get("section") == "bucket_policy"],
            [
                "item",
                "n_days",
                "mae_c",
                "bias_c",
                "rmse_c",
                "integer_bucket_hit_rate",
                "max_lost_days",
                "max_lost_gt_0_5_days",
                "verdict",
            ],
        )
    )
    lines.extend(
        [
            "",
            "## Sensitivity Verdict",
            "",
            f"- `last_valid` lost the raw daily max on `{sensitivity_days}` days.",
            f"- `last_valid` large-loss days (>0.5C): `{last_valid.get('max_lost_gt_0_5_days', 0)}`.",
            "- `max_preserving` and `hybrid` preserve daily max by construction and are the only safe options for daily max reconstruction.",
            "- Conflict rows remain visible through `source_conflict`; no policy is allowed to hide them.",
            "",
        ]
    )
    return "\n".join(lines)


def render_model_comparison_report(shadow_rows: Sequence[Dict[str, Any]]) -> str:
    policy_rows = [row for row in shadow_rows if row.get("section") == "bucket_policy"]
    runtime_rows = [row for row in shadow_rows if row.get("section") == "current_runtime_baseline"]
    lines = [
        "# LLBG Model Comparison",
        "",
        "This report compares the LLBG archive policies with current model/runtime evidence in shadow mode only.",
        "",
        "## Direct Overlap",
        "",
        "- Archive window: `2023-01-01` to `2025-12-31`.",
        "- Current runtime/backtest traces in this repo are mainly 2026 windows.",
        "- Direct date overlap for model-vs-archive calibration is therefore `0` days. The archive can prepare calibration, but it should not silently rewrite current model metrics.",
        "",
        "## Archive Policy Comparison",
        "",
    ]
    lines.extend(
        _markdown_table(
            policy_rows,
            ["item", "n_days", "mae_c", "bias_c", "rmse_c", "exact_daily_max_rate", "integer_bucket_hit_rate", "recommended_use"],
        )
    )
    lines.extend(["", "## Current Runtime Baselines", ""])
    if runtime_rows:
        lines.extend(
            _markdown_table(
                runtime_rows,
                ["item", "n_days", "mae_c", "bias_c", "rmse_c", "integer_bucket_hit_rate", "overlap_with_archive_days", "verdict"],
            )
        )
    else:
        lines.append("- No LLBG runtime baseline rows were found.")
    lines.extend(
        [
            "",
            "## Interpretation",
            "",
            "- Archive bucketing can improve actuals reconstruction and target quality.",
            "- It does not yet prove model improvement because a date-matched prediction archive for 2023-2025 is not present.",
            "- Current LLBG runtime baselines remain useful as operational evidence, but they are comparison baselines, not a direct calibration against this archive.",
            "",
        ]
    )
    return "\n".join(lines)


def render_policy_recommendation_report(policy_rows: Sequence[Dict[str, Any]], daily_rows: Sequence[Dict[str, Any]]) -> str:
    conflict_days = sum(1 for row in daily_rows if int(row.get("conflict_count") or 0) > 0)
    last_valid = next((row for row in policy_rows if row.get("item") == "last_valid"), {})
    lines = [
        "# LLBG Policy Recommendation",
        "",
        "## Final Recommendation",
        "",
        "- Use `hybrid` as the default shadow feature policy: temperature preserves intra-hour max, support variables stay runtime-like via latest representative values.",
        "- Use `max_preserving` for daily max reconstruction and settlement/source cross-check studies.",
        "- Keep `last_valid` only for runtime-like replay; do not use it as the daily max target.",
        "",
        "## Backtest Pack",
        "",
        "- LLBG archive can be added to the backtest pack as an actuals/support layer.",
        "- It should enter as `shadow_actuals_archive`, not as live truth and not as settlement truth.",
        "- First production use should be date-matched joins between historical predictions and archive actuals.",
        "",
        "## Card / Reasoning",
        "",
        "- Do not use this archive directly in live card reasoning yet.",
        "- It can later support historical hint calibration after walk-forward validation shows stable uplift.",
        "",
        "## Guardrails",
        "",
        f"- Conflict days in archive: `{conflict_days}`.",
        f"- `last_valid` max-lost days: `{last_valid.get('max_lost_days', 0)}`; large-loss days: `{last_valid.get('max_lost_gt_0_5_days', 0)}`.",
        "- No live truth contract changes.",
        "- No settlement truth changes.",
        "- No alert path changes.",
        "",
    ]
    return "\n".join(lines)


def build_llbg_bucket_calibration_outputs(repo_root: Optional[Path] = None) -> Dict[str, Any]:
    root = Path(repo_root or BASE_DIR)
    archive_rows = load_llbg_archive_rows(root)
    daily_rows = build_daily_max_reconstruction_rows(archive_rows)
    shadow_rows = build_shadow_calibration_rows(root, daily_rows)
    policy_rows = [row for row in shadow_rows if row.get("section") == "bucket_policy"]

    daily_path = root / DAILY_MAX_RECONSTRUCTION_CSV_PATH
    shadow_path = root / SHADOW_CALIBRATION_CSV_PATH
    bucket_report_path = root / BUCKET_POLICY_REPORT_PATH
    model_report_path = root / MODEL_COMPARISON_REPORT_PATH
    recommendation_path = root / POLICY_RECOMMENDATION_REPORT_PATH

    _write_csv_rows(daily_path, daily_rows)
    _write_csv_rows(shadow_path, shadow_rows)
    _write_text(bucket_report_path, render_bucket_policy_report(policy_rows, daily_rows))
    _write_text(model_report_path, render_model_comparison_report(shadow_rows))
    _write_text(recommendation_path, render_policy_recommendation_report(policy_rows, daily_rows))

    return {
        "bucket_policy_path": str(bucket_report_path),
        "shadow_calibration_path": str(shadow_path),
        "model_comparison_path": str(model_report_path),
        "policy_recommendation_path": str(recommendation_path),
        "daily_max_reconstruction_path": str(daily_path),
        "daily_rows": len(daily_rows),
        "shadow_rows": len(shadow_rows),
    }


__all__ = [
    "build_llbg_bucket_calibration_outputs",
    "build_daily_max_reconstruction_rows",
    "build_hourly_bucket_rows",
    "build_policy_metric_rows",
    "build_runtime_comparison_rows",
    "load_llbg_archive_rows",
]
