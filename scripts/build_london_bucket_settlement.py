from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple
from zoneinfo import ZoneInfo


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


from sources.project_wu_history_confirm import fetch_wu_daily_history_summary  # noqa: E402


STATION_ICAO = "EGLC"
CITY_NAME = "London 🇬🇧"
LOCAL_TZ = ZoneInfo("Europe/London")

ARCHIVE_PATH = Path("reports/analysis/london_hourly_archive.csv")
SOURCE_VERIFICATION_PATH = Path("data/source_verification.jsonl")
SOURCE_CLOSEOUT_AUDIT_PATH = Path("data/source_closeout_audit.jsonl")

DAILY_RECONSTRUCTION_PATH = Path("reports/analysis/london_daily_max_reconstruction.csv")
BUCKET_POLICY_REPORT_PATH = Path("reports/analysis/london_bucket_policy.md")
BUCKET_POLICY_CASES_PATH = Path("reports/analysis/london_bucket_policy_cases.csv")
SETTLEMENT_CROSSCHECK_PATH = Path("reports/analysis/london_settlement_crosscheck.csv")
SETTLEMENT_CROSSCHECK_REPORT_PATH = Path("reports/analysis/london_settlement_crosscheck.md")
RECOMMENDATION_PATH = Path("reports/analysis/london_bucket_settlement_recommendation.md")

POLICIES = ("max_preserving", "last_valid", "hybrid")


def _clean(value: Any) -> str:
    return "" if value is None else str(value).strip()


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
    if value is None or not math.isfinite(float(value)):
        return ""
    return f"{round(float(value), digits):.{digits}f}"


def _bucket(value: Optional[float]) -> Optional[int]:
    if value is None:
        return None
    return int(math.floor(float(value) + 0.5))


def _parse_dt(value: Any) -> Optional[datetime]:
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


def load_archive_rows(root: Path) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for raw in _read_csv_rows(root / ARCHIVE_PATH):
        timestamp_utc = _parse_dt(raw.get("timestamp_utc"))
        timestamp_local = _parse_dt(raw.get("timestamp_local"))
        temperature = _safe_float(raw.get("temperature_c"))
        if timestamp_utc is None or timestamp_local is None:
            continue
        local_hour = timestamp_local.replace(minute=0, second=0, microsecond=0)
        rows.append(
            {
                "timestamp_utc": timestamp_utc.astimezone(timezone.utc),
                "timestamp_local": timestamp_local,
                "local_date": timestamp_local.date().isoformat(),
                "local_hour": local_hour.isoformat(),
                "temperature_c": temperature,
                "dew_point_c": _safe_float(raw.get("dew_point_c")),
                "pressure_hpa": _safe_float(raw.get("pressure_hpa")),
                "wind_speed": _safe_float(raw.get("wind_speed")),
                "wind_direction": _safe_float(raw.get("wind_direction")),
                "clouds": _clean(raw.get("clouds")),
                "visibility_m": _safe_float(raw.get("visibility_m")),
                "source_name": _clean(raw.get("source_name")),
                "source_quality": _clean(raw.get("source_quality")),
                "source_conflict": _clean(raw.get("source_conflict")),
                "raw_observation": _clean(raw.get("raw_observation")),
            }
        )
    rows.sort(key=lambda row: row["timestamp_utc"])
    return rows


def _max_temperature_row(rows: Sequence[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    candidates = [row for row in rows if row.get("temperature_c") is not None]
    if not candidates:
        return None
    return max(candidates, key=lambda row: (float(row["temperature_c"]), row["timestamp_utc"]))


def _latest_valid(rows: Sequence[Dict[str, Any]], field: str) -> Any:
    for row in sorted(rows, key=lambda item: item["timestamp_utc"], reverse=True):
        value = row.get(field)
        if value is not None and _clean(value):
            return value
    return None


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

        if policy == "max_preserving":
            temp_source = max_row or latest_row
            support_source = temp_source
        elif policy == "last_valid":
            temp_source = last_temp_row or latest_row
            support_source = temp_source
        elif policy == "hybrid":
            temp_source = max_row or latest_row
            support_source = latest_row
        else:
            raise ValueError(f"unknown bucket policy: {policy}")

        bucketed.append(
            {
                "policy": policy,
                "local_hour": hour_key,
                "local_date": temp_source["local_date"],
                "timestamp_utc": temp_source["timestamp_utc"],
                "timestamp_local": temp_source["timestamp_local"],
                "temperature_c": temp_source.get("temperature_c"),
                "dew_point_c": _latest_valid([support_source], "dew_point_c"),
                "pressure_hpa": _latest_valid([support_source], "pressure_hpa"),
                "wind_speed": _latest_valid([support_source], "wind_speed"),
                "wind_direction": _latest_valid([support_source], "wind_direction"),
                "clouds": _latest_valid([support_source], "clouds"),
                "visibility_m": _latest_valid([support_source], "visibility_m"),
                "raw_observation_count": len(hour_rows),
                "source_conflict_count": sum(1 for row in hour_rows if row.get("source_conflict")),
            }
        )
    bucketed.sort(key=lambda row: row["timestamp_utc"])
    return bucketed


def _daily_max(rows: Sequence[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[str(row["local_date"])].append(row)

    daily: Dict[str, Dict[str, Any]] = {}
    for local_date, day_rows in grouped.items():
        max_row = _max_temperature_row(day_rows)
        temps = [float(row["temperature_c"]) for row in day_rows if row.get("temperature_c") is not None]
        daily[local_date] = {
            "local_date": local_date,
            "max_c": float(max_row["temperature_c"]) if max_row else None,
            "max_time_local": max_row["timestamp_local"].isoformat(timespec="seconds") if max_row else "",
            "max_time_utc": max_row["timestamp_utc"].isoformat(timespec="seconds").replace("+00:00", "Z") if max_row else "",
            "min_c": min(temps) if temps else None,
            "observations": len(day_rows),
            "covered_hours": len({str(row["local_hour"]) for row in day_rows}),
            "multi_observation_hours": sum(
                1
                for _, hour_items in _group_by(day_rows, "local_hour").items()
                if len(hour_items) > 1
            ),
            "source_conflict_count": sum(1 for row in day_rows if row.get("source_conflict")),
            "source_names": ",".join(sorted({_clean(row.get("source_name")) for row in day_rows if _clean(row.get("source_name"))})),
        }
    return daily


def _group_by(rows: Sequence[Dict[str, Any]], key: str) -> Dict[str, List[Dict[str, Any]]]:
    grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[str(row.get(key))].append(row)
    return grouped


def build_daily_reconstruction_rows(rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    raw_daily = _daily_max(rows)
    policy_daily = {policy: _daily_max(build_hourly_bucket_rows(rows, policy)) for policy in POLICIES}
    output: List[Dict[str, Any]] = []
    for local_date in sorted(raw_daily):
        raw = raw_daily[local_date]
        raw_max = raw.get("max_c")
        row: Dict[str, Any] = {
            "local_date": local_date,
            "raw_max_c": _round(raw_max, 1),
            "raw_bucket": _bucket(raw_max),
            "raw_max_time_local": raw.get("max_time_local", ""),
            "raw_max_time_utc": raw.get("max_time_utc", ""),
            "raw_min_c": _round(raw.get("min_c"), 1),
            "observations": raw.get("observations", 0),
            "covered_hours": raw.get("covered_hours", 0),
            "multi_observation_hours": raw.get("multi_observation_hours", 0),
            "source_conflict_count": raw.get("source_conflict_count", 0),
            "source_names": raw.get("source_names", ""),
        }
        for policy in POLICIES:
            daily = policy_daily[policy].get(local_date, {})
            policy_max = daily.get("max_c")
            delta = float(policy_max) - float(raw_max) if policy_max is not None and raw_max is not None else None
            timestamp_delta = _timestamp_delta_min(daily.get("max_time_local"), raw.get("max_time_local"))
            row[f"{policy}_max_c"] = _round(policy_max, 1)
            row[f"{policy}_bucket"] = _bucket(policy_max)
            row[f"{policy}_delta_c"] = _round(delta, 2)
            row[f"{policy}_max_time_local"] = daily.get("max_time_local", "")
            row[f"{policy}_timestamp_delta_min"] = _round(timestamp_delta, 1)
            row[f"{policy}_same_bucket"] = (
                _bucket(policy_max) == _bucket(raw_max)
                if policy_max is not None and raw_max is not None
                else ""
            )
            row[f"{policy}_lost_daily_max"] = bool(delta is not None and delta < -0.05)
        last_valid = _safe_float(row.get("last_valid_max_c"))
        max_preserving = _safe_float(row.get("max_preserving_max_c"))
        sensitivity = max_preserving - last_valid if max_preserving is not None and last_valid is not None else None
        row["bucket_sensitivity_c"] = _round(sensitivity, 2)
        row["bucket_policy_sensitive"] = bool(sensitivity is not None and sensitivity > 0.05)
        output.append(row)
    return output


def _timestamp_delta_min(a: Any, b: Any) -> Optional[float]:
    a_dt = _parse_dt(a)
    b_dt = _parse_dt(b)
    if a_dt is None or b_dt is None:
        return None
    return (a_dt - b_dt).total_seconds() / 60.0


def _metric_summary(deltas: Sequence[float]) -> Dict[str, float]:
    if not deltas:
        return {"n": 0, "mae": 0.0, "bias": 0.0, "rmse": 0.0, "exact_rate": 0.0, "within_0_5_rate": 0.0}
    n = len(deltas)
    return {
        "n": float(n),
        "mae": sum(abs(delta) for delta in deltas) / n,
        "bias": sum(deltas) / n,
        "rmse": math.sqrt(sum(delta * delta for delta in deltas) / n),
        "exact_rate": sum(1 for delta in deltas if abs(delta) <= 0.05) / n,
        "within_0_5_rate": sum(1 for delta in deltas if abs(delta) <= 0.5) / n,
    }


def build_policy_summary(reconstruction_rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for policy in POLICIES:
        deltas = [_safe_float(row.get(f"{policy}_delta_c")) for row in reconstruction_rows]
        deltas = [delta for delta in deltas if delta is not None]
        timestamp_deltas = [_safe_float(row.get(f"{policy}_timestamp_delta_min")) for row in reconstruction_rows]
        timestamp_deltas = [abs(delta) for delta in timestamp_deltas if delta is not None]
        metrics = _metric_summary(deltas)
        lost_days = sum(1 for row in reconstruction_rows if str(row.get(f"{policy}_lost_daily_max")) == "True" or row.get(f"{policy}_lost_daily_max") is True)
        bucket_mismatch_days = sum(1 for row in reconstruction_rows if str(row.get(f"{policy}_same_bucket")) == "False")
        rows.append(
            {
                "policy": policy,
                "days": int(metrics["n"]),
                "mae_vs_raw_c": _round(metrics["mae"], 3),
                "bias_vs_raw_c": _round(metrics["bias"], 3),
                "rmse_vs_raw_c": _round(metrics["rmse"], 3),
                "exact_rate": _round(metrics["exact_rate"], 3),
                "within_0_5_rate": _round(metrics["within_0_5_rate"], 3),
                "lost_daily_max_days": lost_days,
                "lost_daily_max_rate": _round(lost_days / len(reconstruction_rows) if reconstruction_rows else 0.0, 3),
                "bucket_mismatch_days": bucket_mismatch_days,
                "bucket_mismatch_rate": _round(bucket_mismatch_days / len(reconstruction_rows) if reconstruction_rows else 0.0, 3),
                "avg_abs_timestamp_delta_min": _round(sum(timestamp_deltas) / len(timestamp_deltas) if timestamp_deltas else 0.0, 1),
                "max_abs_timestamp_delta_min": _round(max(timestamp_deltas) if timestamp_deltas else 0.0, 1),
            }
        )
    return rows


def _load_jsonl(path: Path) -> List[Dict[str, Any]]:
    rows = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return rows
    for line in lines:
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows


def load_source_verification_by_date(root: Path) -> Dict[str, Dict[str, Any]]:
    candidates: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for row in _load_jsonl(root / SOURCE_VERIFICATION_PATH):
        if _clean(row.get("icao")) == STATION_ICAO and _clean(row.get("date_local")):
            candidates[_clean(row.get("date_local"))].append(row)
    out: Dict[str, Dict[str, Any]] = {}
    for local_date, rows in candidates.items():
        rows.sort(
            key=lambda row: (
                0 if str(row.get("row_id", "")).startswith("live:") else 1,
                _clean(row.get("issued_at_utc")),
            )
        )
        out[local_date] = rows[0]
    return out


def load_closeout_audit_by_date(root: Path) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for row in _load_jsonl(root / SOURCE_CLOSEOUT_AUDIT_PATH):
        if _clean(row.get("icao")) != STATION_ICAO:
            continue
        local_date = _clean(row.get("date_local"))
        if not local_date:
            continue
        previous = out.get(local_date)
        if previous is None or _clean(row.get("timestamp_utc")) > _clean(previous.get("timestamp_utc")):
            out[local_date] = row
    return out


def fetch_wu_rows() -> Tuple[List[Dict[str, Any]], str]:
    try:
        payload = fetch_wu_daily_history_summary(STATION_ICAO, timeout=20.0)
    except Exception as exc:  # noqa: BLE001 - report should explain fetch failures, not crash the run.
        return [], f"fetch_failed: {type(exc).__name__}: {exc}"
    valid_local = list(payload.get("validTimeLocal") or [])
    valid_utc = list(payload.get("validTimeUtc") or [])
    tmax = list(payload.get("temperatureMax") or [])
    tmin = list(payload.get("temperatureMin") or [])
    today_local = datetime.now(timezone.utc).astimezone(LOCAL_TZ).date().isoformat()
    rows: List[Dict[str, Any]] = []
    for idx, local_value in enumerate(valid_local):
        local_text = _clean(local_value)
        local_date = local_text[:10]
        if not local_date:
            continue
        max_c = _safe_float(tmax[idx] if idx < len(tmax) else None)
        min_c = _safe_float(tmin[idx] if idx < len(tmin) else None)
        finalized = bool(local_date < today_local and max_c is not None and min_c is not None)
        if local_date == today_local and max_c is not None:
            status = "current_day_summary_open"
        elif finalized:
            status = "finalized_confirmed"
        elif max_c is not None:
            status = "partial_summary"
        else:
            status = "missing_summary"
        rows.append(
            {
                "local_date": local_date,
                "wu_summary_max_c": max_c,
                "wu_summary_min_c": min_c,
                "wu_bucket": _bucket(max_c),
                "wu_valid_local": local_text,
                "wu_valid_utc": valid_utc[idx] if idx < len(valid_utc) else "",
                "wu_status": status,
                "wu_finalized": finalized,
            }
        )
    return rows, "success"


def build_settlement_crosscheck_rows(
    reconstruction_rows: Sequence[Dict[str, Any]],
    verification_by_date: Dict[str, Dict[str, Any]],
    closeout_by_date: Dict[str, Dict[str, Any]],
    wu_rows: Sequence[Dict[str, Any]],
    wu_fetch_status: str,
) -> List[Dict[str, Any]]:
    archive_by_date = {str(row["local_date"]): row for row in reconstruction_rows}
    wu_by_date = {str(row["local_date"]): row for row in wu_rows}
    dates = sorted(set(verification_by_date) | set(closeout_by_date) | set(wu_by_date))
    output: List[Dict[str, Any]] = []
    for local_date in dates:
        archive = archive_by_date.get(local_date, {})
        verification = verification_by_date.get(local_date, {})
        closeout = closeout_by_date.get(local_date, {})
        wu = wu_by_date.get(local_date, {})
        archive_max = _safe_float(archive.get("raw_max_c"))
        runtime_actual = _safe_float(verification.get("actual_daymax"))
        closeout_day_max = _safe_float(closeout.get("day_max"))
        wu_max = _safe_float(wu.get("wu_summary_max_c"))
        runtime_vs_archive = _delta(runtime_actual, archive_max)
        closeout_vs_archive = _delta(closeout_day_max, archive_max)
        wu_vs_archive = _delta(wu_max, archive_max)
        runtime_vs_wu = _delta(runtime_actual, wu_max)
        verdict = _crosscheck_verdict(
            archive_max=archive_max,
            runtime_actual=runtime_actual,
            closeout_day_max=closeout_day_max,
            wu_max=wu_max,
            wu_status=_clean(wu.get("wu_status")),
        )
        output.append(
            {
                "local_date": local_date,
                "archive_raw_max_c": _round(archive_max, 1),
                "archive_raw_bucket": _bucket(archive_max),
                "archive_max_time_local": archive.get("raw_max_time_local", ""),
                "max_preserving_max_c": archive.get("max_preserving_max_c", ""),
                "last_valid_max_c": archive.get("last_valid_max_c", ""),
                "bucket_policy_sensitive": archive.get("bucket_policy_sensitive", ""),
                "wu_summary_max_c": _round(wu_max, 1),
                "wu_bucket": _bucket(wu_max),
                "wu_status": wu.get("wu_status", "not_available"),
                "wu_finalized": wu.get("wu_finalized", False),
                "wu_fetch_status": wu_fetch_status,
                "runtime_actual_daymax_c": _round(runtime_actual, 1),
                "runtime_row_id": verification.get("row_id", ""),
                "runtime_quality_grade": verification.get("verification_quality_grade", ""),
                "runtime_conflict_flags": ";".join(verification.get("source_conflict_flags_at_issue") or []),
                "closeout_audit_day_max_c": _round(closeout_day_max, 1),
                "closeout_audit_status": closeout.get("audit_status", ""),
                "wu_minus_archive_c": _round(wu_vs_archive, 2),
                "runtime_minus_archive_c": _round(runtime_vs_archive, 2),
                "closeout_minus_archive_c": _round(closeout_vs_archive, 2),
                "runtime_minus_wu_c": _round(runtime_vs_wu, 2),
                "verdict": verdict,
                "market_action": _market_action(verdict),
            }
        )
    return output


def _delta(a: Optional[float], b: Optional[float]) -> Optional[float]:
    if a is None or b is None:
        return None
    return float(a) - float(b)


def _crosscheck_verdict(
    *,
    archive_max: Optional[float],
    runtime_actual: Optional[float],
    closeout_day_max: Optional[float],
    wu_max: Optional[float],
    wu_status: str,
) -> str:
    if archive_max is None:
        return "archive_missing"
    hard_mismatch = False
    if runtime_actual is not None and abs(runtime_actual - archive_max) > 1.0:
        hard_mismatch = True
    if closeout_day_max is not None and abs(closeout_day_max - archive_max) > 1.0:
        hard_mismatch = True
    if wu_max is not None and abs(wu_max - archive_max) > 1.0:
        return "wu_archive_divergent"
    if hard_mismatch and wu_max is not None and abs(wu_max - archive_max) <= 1.0:
        return "runtime_closeout_below_archive_wu_supported"
    if hard_mismatch:
        return "runtime_closeout_archive_mismatch"
    if wu_max is not None and abs(wu_max - archive_max) <= 0.5:
        return "archive_matches_wu"
    if wu_status == "current_day_summary_open":
        return "open_day_wu_not_final"
    if runtime_actual is not None and abs(runtime_actual - archive_max) <= 0.5:
        return "archive_matches_runtime_closeout"
    return "insufficient_settlement_evidence"


def _market_action(verdict: str) -> str:
    if verdict in {"archive_matches_wu", "archive_matches_runtime_closeout"}:
        return "support_only"
    if verdict in {"runtime_closeout_below_archive_wu_supported", "runtime_closeout_archive_mismatch", "wu_archive_divergent"}:
        return "keep_gated_fix_truth_path"
    return "keep_shadow_collect_more"


def _count(rows: Sequence[Dict[str, Any]], key: str, value: Any) -> int:
    return sum(1 for row in rows if row.get(key) == value)


def render_bucket_report(policy_summary: Sequence[Dict[str, Any]], reconstruction_rows: Sequence[Dict[str, Any]]) -> str:
    sensitive = [row for row in reconstruction_rows if row.get("bucket_policy_sensitive") is True or str(row.get("bucket_policy_sensitive")) == "True"]
    lines = [
        "# London Bucket Policy",
        "",
        "This is a shadow-only archive aggregation review. It does not change live truth, alerts, or trading routes.",
        "",
        "| Policy | Days | MAE vs raw | Lost max days | Bucket mismatch days | Avg abs timing delta | Verdict |",
        "| --- | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for row in policy_summary:
        policy = row["policy"]
        if policy in {"max_preserving", "hybrid"}:
            verdict = "safe for daily max reconstruction"
        else:
            verdict = "unsafe for hard max if loss rate is non-zero"
        lines.append(
            f"| `{policy}` | {row['days']} | {row['mae_vs_raw_c']} | {row['lost_daily_max_days']} "
            f"| {row['bucket_mismatch_days']} | {row['avg_abs_timestamp_delta_min']} min | {verdict} |"
        )
    lines.extend(
        [
            "",
            "## Key Finding",
            "",
            f"- Bucket-sensitive days: `{len(sensitive)}` / `{len(reconstruction_rows)}`.",
            "- `max_preserving` and `hybrid` are the only acceptable policies for London daily-max work.",
            "- `last_valid` is useful only for end-of-hour state replay; it must not drive hard max, settlement comparison, or alerts.",
            "",
        ]
    )
    return "\n".join(lines)


def render_settlement_report(rows: Sequence[Dict[str, Any]]) -> str:
    runtime_mismatch = [row for row in rows if row.get("verdict") in {"runtime_closeout_below_archive_wu_supported", "runtime_closeout_archive_mismatch"}]
    wu_match = [row for row in rows if row.get("verdict") == "archive_matches_wu"]
    divergent = [row for row in rows if row.get("verdict") == "wu_archive_divergent"]
    lines = [
        "# London Settlement Cross-Check",
        "",
        "This compares London archive daily max against WU daily summary when available and recent runtime closeout evidence.",
        "",
        f"- Rows checked: `{len(rows)}`.",
        f"- Archive matches WU: `{len(wu_match)}`.",
        f"- Runtime/closeout mismatches vs archive: `{len(runtime_mismatch)}`.",
        f"- WU vs archive divergent rows: `{len(divergent)}`.",
        "",
        "## High-Risk Rows",
        "",
    ]
    high_risk = [row for row in rows if row.get("market_action") == "keep_gated_fix_truth_path"]
    if not high_risk:
        lines.append("- None.")
    else:
        for row in high_risk[:12]:
            lines.append(
                f"- `{row['local_date']}`: archive `{row['archive_raw_max_c']}°C`, "
                f"WU `{row['wu_summary_max_c'] or 'n/a'}°C`, runtime `{row['runtime_actual_daymax_c'] or 'n/a'}°C`, "
                f"verdict `{row['verdict']}`."
            )
    lines.extend(
        [
            "",
            "## Interpretation",
            "",
            "- If archive and WU agree while runtime closeout is much lower, London has a truth-path loss, not a weather-model problem.",
            "- If WU and archive diverge, London remains settlement-sensitive and must stay gated.",
            "- Any London hard max or market-confirmed alert must remain blocked until these rows are explained.",
            "",
        ]
    )
    return "\n".join(lines)


def render_recommendation(policy_summary: Sequence[Dict[str, Any]], settlement_rows: Sequence[Dict[str, Any]]) -> str:
    summary_by_policy = {row["policy"]: row for row in policy_summary}
    last_valid_loss_rate = _safe_float(summary_by_policy.get("last_valid", {}).get("lost_daily_max_rate")) or 0.0
    risky_rows = [row for row in settlement_rows if row.get("market_action") == "keep_gated_fix_truth_path"]
    support_rows = [row for row in settlement_rows if row.get("market_action") == "support_only"]
    next_role = "SHADOW"
    if not risky_rows and support_rows:
        next_role = "SUPPORT"
    lines = [
        "# London Bucket + Settlement Recommendation",
        "",
        f"- Recommended bucket policy: `hybrid` for feature replay, `max_preserving` for hard daily max reconstruction.",
        f"- Forbidden for hard max: `last_valid` (lost max rate `{last_valid_loss_rate:.1%}`).",
        f"- Recommended London role after this pass: `{next_role}`.",
        "",
        "## Why",
        "",
        "- The archive itself is strong enough for analysis.",
        "- Bucket policy is clear: preserve intra-hour peaks for any max-sensitive path.",
        "- Settlement cross-check still shows enough London-specific mismatch risk to keep trading gated.",
        "",
        "## Safe Now",
        "",
        "- Use London archive in nightly diagnostics.",
        "- Use `max_preserving` / `hybrid` for London shadow calibration.",
        "- Use WU/archive mismatches to repair the truth path.",
        "",
        "## Still Blocked",
        "",
        "- No London market-confirmed alerts from archive alone.",
        "- No London canary trading while operator console says `do_not_touch`.",
        "- No use of `last_valid` for daily max, hard alerts, or settlement comparisons.",
        "",
    ]
    return "\n".join(lines)


def build_outputs(root: Path, fetch_wu: bool = True) -> Dict[str, Any]:
    archive_rows = load_archive_rows(root)
    reconstruction_rows = build_daily_reconstruction_rows(archive_rows)
    policy_summary = build_policy_summary(reconstruction_rows)
    verification_by_date = load_source_verification_by_date(root)
    closeout_by_date = load_closeout_audit_by_date(root)
    wu_rows: List[Dict[str, Any]] = []
    wu_fetch_status = "skipped"
    if fetch_wu:
        wu_rows, wu_fetch_status = fetch_wu_rows()
    settlement_rows = build_settlement_crosscheck_rows(
        reconstruction_rows,
        verification_by_date,
        closeout_by_date,
        wu_rows,
        wu_fetch_status,
    )
    cases = [
        row
        for row in reconstruction_rows
        if row.get("bucket_policy_sensitive") is True
        or str(row.get("bucket_policy_sensitive")) == "True"
        or str(row.get("last_valid_same_bucket")) == "False"
    ]

    _write_csv_rows(root / DAILY_RECONSTRUCTION_PATH, reconstruction_rows)
    _write_csv_rows(root / BUCKET_POLICY_CASES_PATH, cases)
    _write_text(root / BUCKET_POLICY_REPORT_PATH, render_bucket_report(policy_summary, reconstruction_rows))
    _write_csv_rows(root / SETTLEMENT_CROSSCHECK_PATH, settlement_rows)
    _write_text(root / SETTLEMENT_CROSSCHECK_REPORT_PATH, render_settlement_report(settlement_rows))
    _write_text(root / RECOMMENDATION_PATH, render_recommendation(policy_summary, settlement_rows))

    return {
        "archive_days": len(reconstruction_rows),
        "bucket_sensitive_days": len(cases),
        "wu_fetch_status": wu_fetch_status,
        "settlement_rows": len(settlement_rows),
        "risky_settlement_rows": sum(1 for row in settlement_rows if row.get("market_action") == "keep_gated_fix_truth_path"),
        "paths": [
            str(root / DAILY_RECONSTRUCTION_PATH),
            str(root / BUCKET_POLICY_CASES_PATH),
            str(root / BUCKET_POLICY_REPORT_PATH),
            str(root / SETTLEMENT_CROSSCHECK_PATH),
            str(root / SETTLEMENT_CROSSCHECK_REPORT_PATH),
            str(root / RECOMMENDATION_PATH),
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Build London bucket policy and WU settlement cross-check artifacts.")
    parser.add_argument("--skip-wu-fetch", action="store_true", help="Use only local closeout/source-verification evidence.")
    args = parser.parse_args()
    outputs = build_outputs(REPO_ROOT, fetch_wu=not args.skip_wu_fetch)
    print(json.dumps(outputs, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
