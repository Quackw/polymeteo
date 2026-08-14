from __future__ import annotations

import csv
import hashlib
import json
import math
from dataclasses import dataclass
from datetime import date, datetime, time, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple
from zoneinfo import ZoneInfo

from project_paths import BASE_DIR


_ERROR_CACHE: Dict[
    str,
    Tuple[
        float,
        List[
            Tuple[
                date,
                float,
                Tuple[str, ...],
                str,
                str,
                Optional[datetime],
                str,
            ]
        ],
    ],
] = {}
_HASH_CACHE: Dict[str, Tuple[float, str]] = {}


@dataclass(frozen=True)
class NormalErrorCalibration:
    station: str
    sample_size: int
    mean_error_c: float
    std_error_c: float
    method: str
    month: Optional[int] = None
    window: Optional[str] = None
    source_path: Optional[str] = None
    source_sha256: Optional[str] = None
    anchor_models: Tuple[str, ...] = ()
    anchor_sources: Tuple[str, ...] = ()
    anchor_runs: Tuple[str, ...] = ()
    run_signature: Optional[str] = None


RUN_MATCHED_SCHEMA_VERSION = "station_model_run_matched_calibration_v1"
RUN_MATCHED_ANCHOR_RUN = "exact_station_day_run_signature_v1"


def _safe_float(value: object) -> Optional[float]:
    if value in (None, "", "—"):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if parsed != parsed or parsed in (float("inf"), float("-inf")):
        return None
    return parsed


def _model_identities(value: object) -> Tuple[str, ...]:
    raw = str(value or "").strip().lower()
    if not raw:
        return ()
    for separator in ("+", ",", ";"):
        raw = raw.replace(separator, "|")
    return tuple(sorted({part.strip() for part in raw.split("|") if part.strip()}))


def _parse_date(value: object) -> Optional[date]:
    text = str(value or "").strip()
    if len(text) < 10:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def _parse_datetime(value: object) -> Optional[datetime]:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _mean(values: Sequence[float]) -> float:
    return sum(values) / float(len(values))


def _std(values: Sequence[float], mean_value: float) -> float:
    if len(values) < 2:
        return 0.0
    var = sum((item - mean_value) ** 2 for item in values) / float(len(values) - 1)
    return math.sqrt(var)


def _load_station_errors(
    path: Path,
) -> List[
    Tuple[
        date,
        float,
        Tuple[str, ...],
        str,
        str,
        Optional[datetime],
        str,
    ]
]:
    key = str(path)
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return []
    cached = _ERROR_CACHE.get(key)
    if cached and cached[0] == mtime:
        return cached[1]

    errors: List[
        Tuple[
            date,
            float,
            Tuple[str, ...],
            str,
            str,
            Optional[datetime],
            str,
        ]
    ] = []
    try:
        with path.open("r", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            for row in reader:
                parsed_date = _parse_date(row.get("local_date") or row.get("date"))
                if parsed_date is None:
                    continue
                err = _safe_float(row.get("forecast_error_c") or row.get("forecast_error"))
                if err is None:
                    continue
                errors.append((
                    parsed_date,
                    float(err),
                    _model_identities(
                        row.get("anchor_models") or row.get("anchor_model")
                    ),
                    str(row.get("anchor_source") or "").strip().lower(),
                    str(row.get("anchor_run") or "").strip().lower(),
                    _parse_datetime(row.get("official_available_at_utc")),
                    str(row.get("station_timezone") or "").strip(),
                ))
    except Exception:
        errors = []

    errors.sort(key=lambda item: item[0])
    _ERROR_CACHE[key] = (mtime, errors)
    return errors


def _file_sha256(path: Path) -> Optional[str]:
    key = str(path)
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return None
    cached = _HASH_CACHE.get(key)
    if cached and cached[0] == mtime:
        return cached[1]
    try:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None
    _HASH_CACHE[key] = (mtime, digest)
    return digest


def _station_error_path(station: str) -> Path:
    """Prefer the versioned deployment artifact, retain legacy compatibility."""

    source_aligned = (
        BASE_DIR / "config" / "station_model_calibration_v2"
        / f"{station}_forecast_error_memory.csv"
    )
    if source_aligned.is_file():
        return source_aligned
    versioned = (
        BASE_DIR / "config" / "station_error_calibration"
        / f"{station}_forecast_error_memory.csv"
    )
    if versioned.is_file():
        return versioned
    return BASE_DIR / "reports" / "analysis" / f"{station}_forecast_error_memory.csv"


def _run_matched_error_path(station: str) -> Path:
    return (
        BASE_DIR / "config" / "station_model_calibration_run_matched_v1"
        / f"{station}_forecast_error_memory.csv"
    )


def _run_matched_artifact_verified(path: Path, station: str) -> bool:
    manifest_path = path.parent / "manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    safety = manifest.get("safety") if isinstance(manifest, dict) else None
    station_files = manifest.get("station_files") if isinstance(manifest, dict) else None
    entry = station_files.get(station) if isinstance(station_files, dict) else None
    return bool(
        manifest.get("schema_version") == RUN_MATCHED_SCHEMA_VERSION
        and isinstance(safety, dict)
        and safety.get("paper_only") is True
        and safety.get("shadow_only") is True
        and safety.get("decision_influence") is False
        and safety.get("orders_sent") is False
        and safety.get("telegram_sent") is False
        and safety.get("live_changed") is False
        and safety.get("risk_changed") is False
        and isinstance(entry, dict)
        and entry.get("path") == path.name
        and entry.get("sha256") == _file_sha256(path)
    )


def _canonical_offset(value: float) -> str:
    rounded = round(float(value), 6)
    if rounded == 0:
        rounded = 0.0
    return f"{rounded:+g}"


def build_run_signature(
    forecast_run_provenance: Mapping[str, Mapping[str, Any]],
    *,
    target_local_date: str,
    station_timezone: str,
) -> Optional[str]:
    """Return the exact model/horizon/coverage identity used at decision time."""

    target = _parse_date(target_local_date)
    if target is None or not station_timezone:
        return None
    try:
        midnight = datetime.combine(
            target, time.min, ZoneInfo(station_timezone),
        ).astimezone(timezone.utc)
    except (KeyError, ValueError):
        return None
    parts: list[str] = []
    for model_name in sorted(forecast_run_provenance):
        model = forecast_run_provenance.get(model_name)
        if not isinstance(model, Mapping):
            return None
        cycle = _parse_datetime(model.get("cycle_utc"))
        coverage = str(model.get("coverage_status") or "").strip().lower()
        first_hour = _safe_float(model.get("first_local_hour"))
        last_hour = _safe_float(model.get("last_local_hour"))
        if (
            cycle is None
            or coverage not in {"full_day", "partial_day"}
            or first_hour is None
            or last_hour is None
        ):
            return None
        offset_hours = (cycle - midnight).total_seconds() / 3600.0
        parts.append(
            ":".join((
                str(model_name).strip().lower(),
                _canonical_offset(offset_hours),
                coverage,
                f"{first_hour:g}-{last_hour:g}",
            ))
        )
    return "|".join(parts) if parts else None


def load_run_matched_normal_error_calibration(
    station: str,
    *,
    target_local_date: str,
    station_timezone: str,
    forecast_run_provenance: Mapping[str, Mapping[str, Any]],
    min_samples: int = 8,
) -> Optional[NormalErrorCalibration]:
    """Load only errors from the exact model run/horizon/coverage cohort."""

    station = str(station or "").strip().upper()
    target_date = _parse_date(target_local_date)
    signature = build_run_signature(
        forecast_run_provenance,
        target_local_date=target_local_date,
        station_timezone=station_timezone,
    )
    if not station or target_date is None or signature is None:
        return None
    path = _run_matched_error_path(station)
    if not _run_matched_artifact_verified(path, station):
        return None
    try:
        stream = path.open("r", encoding="utf-8")
    except OSError:
        return None
    used: list[tuple[date, float, datetime | None, str]] = []
    with stream:
        reader = csv.DictReader(stream)
        for row in reader:
            if str(row.get("schema_version") or "") != RUN_MATCHED_SCHEMA_VERSION:
                continue
            if str(row.get("run_signature") or "") != signature:
                continue
            row_date = _parse_date(row.get("local_date"))
            error = _safe_float(row.get("forecast_error_c"))
            available = _parse_datetime(row.get("official_available_at_utc"))
            timezone_name = str(row.get("station_timezone") or "").strip()
            if row_date is None or error is None or row_date >= target_date:
                continue
            try:
                cutoff = datetime.combine(
                    target_date, time.min, ZoneInfo(timezone_name),
                ).astimezone(timezone.utc)
            except (KeyError, ValueError):
                continue
            if available is None or available >= cutoff:
                continue
            used.append((row_date, float(error), available, timezone_name))
    if len(used) < int(min_samples):
        return None
    values = [row[1] for row in used]
    mean_err = _mean(values)
    std_err = max(_std(values, mean_err), 0.25)
    return NormalErrorCalibration(
        station=station,
        sample_size=len(values),
        mean_error_c=round(mean_err, 3),
        std_error_c=round(std_err, 3),
        method="run_matched_all_time",
        window=f"before:{target_date.isoformat()}",
        source_path=(
            str(path.relative_to(BASE_DIR)) if path.is_relative_to(BASE_DIR)
            else str(path)
        ),
        source_sha256=_file_sha256(path),
        anchor_models=tuple(sorted(forecast_run_provenance)),
        anchor_sources=("ecmwf_shadow_run_matched_ensemble",),
        anchor_runs=(RUN_MATCHED_ANCHOR_RUN,),
        run_signature=signature,
    )


def load_normal_error_calibration(
    station: str,
    *,
    target_local_date: Optional[str] = None,
    min_samples: int = 30,
) -> Optional[NormalErrorCalibration]:
    """Build a normal calibration from forecast-error memory archives.

    This is shadow/audit-only. Callers must not use this to place orders.
    """
    station = str(station or "").strip().upper()
    if not station:
        return None
    path = _station_error_path(station)
    errors = _load_station_errors(path)
    if not errors:
        return None

    target_month = None
    target_date = None
    if target_local_date:
        parsed = _parse_date(target_local_date)
        if parsed is not None:
            target_date = parsed
            target_month = parsed.month

    # Historical replay must not learn from the target day or any later
    # official outcome.  For current/future station-days this also freezes
    # calibration at the decision boundary.
    eligible_errors = []
    for row in errors:
        dt, available_at, timezone_name = row[0], row[5], row[6]
        if target_date is not None and dt >= target_date:
            continue
        if target_date is not None and available_at is not None:
            try:
                cutoff = datetime.combine(
                    target_date, time.min, ZoneInfo(timezone_name)
                ).astimezone(timezone.utc)
            except (KeyError, ValueError):
                continue
            if available_at >= cutoff:
                continue
        eligible_errors.append(row)
    month_errors = [
        row for row in eligible_errors
        for dt in [row[0]]
        if target_month is not None and dt.month == target_month
    ]
    if target_month is not None and len(month_errors) >= int(min_samples):
        used = month_errors
        method = "month"
        month = int(target_month)
        window = f"before:{target_date.isoformat()}" if target_date else None
    else:
        used = eligible_errors
        method = "all_time"
        month = None
        window = f"before:{target_date.isoformat()}" if target_date else None

    if len(used) < 8:
        return None

    used_errors = [row[1] for row in used]
    mean_err = _mean(used_errors)
    std_err = _std(used_errors, mean_err)
    std_err = max(float(std_err), 0.25)
    return NormalErrorCalibration(
        station=station,
        sample_size=len(used),
        mean_error_c=round(float(mean_err), 3),
        std_error_c=round(float(std_err), 3),
        method=method,
        month=month,
        window=window,
        source_path=str(path.relative_to(BASE_DIR)) if path.is_relative_to(BASE_DIR) else str(path),
        source_sha256=_file_sha256(path),
        anchor_models=tuple(sorted({
            model for row in used for model in row[2]
        })),
        anchor_sources=tuple(sorted({row[3] for row in used if row[3]})),
        anchor_runs=tuple(sorted({row[4] for row in used if row[4]})),
    )


def _normal_cdf(x: float, mean: float, std: float) -> float:
    if std <= 0:
        return 0.0 if x < mean else 1.0
    z = (x - mean) / (std * math.sqrt(2.0))
    return 0.5 * (1.0 + math.erf(z))


def _bucket_interval(bucket: float) -> Tuple[float, float]:
    center = float(bucket)
    return center - 0.5, center + 0.5


def bucket_probabilities_for_exact_strike(
    *,
    forecast_tmax_c: float,
    strike_c: float,
    calibration: NormalErrorCalibration,
) -> Dict[str, object]:
    """Return normal-calibrated exact-bucket probabilities for strike neighbors.

    Output keys are stable for downstream QRF/BMA-lite training surfaces.
    """
    mean_true = float(forecast_tmax_c) + float(calibration.mean_error_c)
    std_true = float(calibration.std_error_c)
    strike = float(strike_c)

    lower_bucket = strike - 1.0
    current_bucket = strike
    upper_bucket = strike + 1.0

    def bucket_prob(bucket: float) -> float:
        lo, hi = _bucket_interval(bucket)
        return max(0.0, min(1.0, _normal_cdf(hi, mean_true, std_true) - _normal_cdf(lo, mean_true, std_true)))

    p_lower = bucket_prob(lower_bucket)
    p_current = bucket_prob(current_bucket)
    p_upper = bucket_prob(upper_bucket)

    # EVT-tail diagnostic: flag if the strike center is deep in a calibrated tail.
    z = (strike - mean_true) / std_true if std_true > 0 else 0.0
    evt_tail_flag = abs(float(z)) >= 2.5
    evt_tail_side = "upper" if z > 0 else ("lower" if z < 0 else None)

    upper_tail_threshold = strike + 1.5
    lower_tail_threshold = strike - 1.5
    p_ge_strike_plus_2 = 1.0 - _normal_cdf(upper_tail_threshold, mean_true, std_true)
    p_le_strike_minus_2 = _normal_cdf(lower_tail_threshold, mean_true, std_true)

    return {
        "method": "normal_calibrated",
        "station": calibration.station,
        "calibration_method": calibration.method,
        "calibration_month": calibration.month,
        "calibration_sample_size": calibration.sample_size,
        "error_mean_c": calibration.mean_error_c,
        "error_std_c": calibration.std_error_c,
        "forecast_tmax_c": float(forecast_tmax_c),
        "mean_true_tmax_c": round(mean_true, 3),
        "std_true_tmax_c": round(std_true, 3),
        "strike_c": strike,
        "p_bucket_lower": round(p_lower, 4),
        "p_bucket_current": round(p_current, 4),
        "p_bucket_upper": round(p_upper, 4),
        "p_bucket_ge_strike_plus_2": round(max(0.0, min(1.0, p_ge_strike_plus_2)), 6),
        "p_bucket_le_strike_minus_2": round(max(0.0, min(1.0, p_le_strike_minus_2)), 6),
        "evt_tail_diagnostic_flag": bool(evt_tail_flag),
        "evt_tail_diagnostic_side": evt_tail_side,
        "evt_tail_diagnostic_z": round(float(z), 3),
    }
