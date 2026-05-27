#!/usr/bin/env python3
from __future__ import annotations

"""Build market-free weather core feature rows from Polymeteo snapshots.

This artifact is intentionally separate from QRF market/contract logs. It is
for weather-only backtests: can the core pick the right temperature bucket
before looking at Polymarket prices?
"""

import argparse
import json
import math
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.qrf_feature_logger import season_for_month, time_segment  # noqa: E402


DEFAULT_SNAPSHOT_DIR = BASE_DIR / "data" / "backtest_snapshots"
DEFAULT_OUTPUT_PATH = BASE_DIR / "data" / "weather_core_feature_log.jsonl"
DEFAULT_REPORT_PATH = BASE_DIR / "reports" / "analysis" / "weather_core_feature_log_report.md"

FEATURE_SCHEMA_VERSION = 1


def _safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "—"):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed):
        return None
    return parsed


def _round(value: Any, digits: int = 3) -> Optional[float]:
    number = _safe_float(value)
    if number is None:
        return None
    return round(number, digits)


def _round_half_up(value: Any) -> Optional[float]:
    number = _safe_float(value)
    if number is None:
        return None
    return float(math.floor(number + 0.5))


def _truth_bucket(snapshot: Mapping[str, Any]) -> Optional[float]:
    weather_core = snapshot.get("weather_core") if isinstance(snapshot.get("weather_core"), dict) else {}
    truth = weather_core.get("truth") if isinstance(weather_core.get("truth"), dict) else {}
    for value in (
        truth.get("bucket"),
        (snapshot.get("observed") or {}).get("temperature_truth_bucket"),
        (snapshot.get("observed") or {}).get("market_reference_bucket"),
    ):
        number = _safe_float(str(value).replace("°C", "") if isinstance(value, str) else value)
        if number is not None:
            return float(number)
    truth_max = _safe_float(
        truth.get("max_c")
        or (snapshot.get("observed") or {}).get("temperature_truth_max")
        or (snapshot.get("observed") or {}).get("market_reference_max")
        or (snapshot.get("observed") or {}).get("day_max")
    )
    return _round_half_up(truth_max)


def _month(local_date: Any) -> Optional[int]:
    text = str(local_date or "")
    if len(text) >= 7:
        try:
            return int(text[5:7])
        except ValueError:
            return None
    return None


def _confidence_band(value: Any) -> str:
    confidence = _safe_float(value)
    if confidence is None:
        return "unknown"
    if confidence >= 75:
        return "high"
    if confidence >= 60:
        return "medium"
    if confidence >= 45:
        return "low"
    return "very_low"


def _feature_key(snapshot: Mapping[str, Any]) -> str:
    return "|".join(
        [
            str(snapshot.get("timestamp_utc") or ""),
            str(snapshot.get("icao") or "").upper(),
            str(snapshot.get("local_date") or ""),
        ]
    )


def _compact_json(value: Any) -> str:
    if value in (None, "", []):
        return ""
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def extract_weather_core_row(snapshot: Mapping[str, Any]) -> Dict[str, Any]:
    weather_core = snapshot.get("weather_core") if isinstance(snapshot.get("weather_core"), dict) else {}
    metar = snapshot.get("metar") if isinstance(snapshot.get("metar"), dict) else {}
    observed = snapshot.get("observed") if isinstance(snapshot.get("observed"), dict) else {}
    forecast = snapshot.get("forecast") if isinstance(snapshot.get("forecast"), dict) else {}
    models = snapshot.get("models") if isinstance(snapshot.get("models"), dict) else {}
    signals = snapshot.get("signals") if isinstance(snapshot.get("signals"), dict) else {}
    source_qc = snapshot.get("source_qc") if isinstance(snapshot.get("source_qc"), dict) else {}
    source_reliability = snapshot.get("source_reliability") if isinstance(snapshot.get("source_reliability"), dict) else {}
    raw_metar_touch = snapshot.get("raw_metar_touch") if isinstance(snapshot.get("raw_metar_touch"), dict) else {}
    source_agreement = weather_core.get("source_agreement") if isinstance(weather_core.get("source_agreement"), dict) else {}
    bias_correction = weather_core.get("bias_correction") if isinstance(weather_core.get("bias_correction"), dict) else {}

    local_date = str(snapshot.get("local_date") or weather_core.get("local_date") or "")
    month = _month(local_date)
    forecast_max = _safe_float(weather_core.get("forecast_max_c") or forecast.get("final_max"))
    forecast_bucket = _safe_float(weather_core.get("forecast_bucket"))
    if forecast_bucket is None:
        forecast_bucket = _round_half_up(forecast_max)
    corrected_forecast_max = _safe_float(weather_core.get("corrected_forecast_max_c"))
    corrected_forecast_bucket = _safe_float(weather_core.get("corrected_forecast_bucket"))
    if corrected_forecast_bucket is None:
        corrected_forecast_bucket = _round_half_up(corrected_forecast_max)
    truth_bucket = _truth_bucket(snapshot)
    truth_max = _safe_float((weather_core.get("truth") or {}).get("max_c") if isinstance(weather_core.get("truth"), dict) else None)
    if truth_max is None:
        truth_max = _safe_float(observed.get("temperature_truth_max") or observed.get("market_reference_max") or observed.get("day_max"))
    model_avg = _safe_float(weather_core.get("model_avg_c") or models.get("avg"))
    confidence = _safe_float(weather_core.get("confidence") or forecast.get("confidence"))
    exact_hit = (
        int(round(float(forecast_bucket))) == int(round(float(truth_bucket)))
        if forecast_bucket is not None and truth_bucket is not None
        else None
    )
    bucket_error = (
        int(round(float(forecast_bucket))) - int(round(float(truth_bucket)))
        if forecast_bucket is not None and truth_bucket is not None
        else None
    )
    corrected_exact_hit = (
        int(round(float(corrected_forecast_bucket))) == int(round(float(truth_bucket)))
        if corrected_forecast_bucket is not None and truth_bucket is not None
        else None
    )
    corrected_bucket_error = (
        int(round(float(corrected_forecast_bucket))) - int(round(float(truth_bucket)))
        if corrected_forecast_bucket is not None and truth_bucket is not None
        else None
    )
    row: Dict[str, Any] = {
        "weather_core_feature_schema_version": FEATURE_SCHEMA_VERSION,
        "feature_key": _feature_key(snapshot),
        "timestamp_utc": snapshot.get("timestamp_utc") or weather_core.get("generated_at_utc"),
        "local_date": local_date,
        "local_time": snapshot.get("local_time") or weather_core.get("local_time"),
        "month": month,
        "season": season_for_month(month),
        "time_segment": time_segment(snapshot.get("local_time") or weather_core.get("local_time")),
        "icao": str(snapshot.get("icao") or weather_core.get("icao") or "").upper(),
        "city": snapshot.get("city"),
        "station_tz": snapshot.get("station_tz"),
        "market_free": bool(weather_core.get("market_free", True)),
        "current_temp_c": _round(weather_core.get("current_temp_c") or metar.get("temp"), 1),
        "metar_raw_temp_c": _round(metar.get("raw_temp"), 1),
        "raw_metar_touch_active": int(bool(raw_metar_touch.get("active"))),
        "raw_metar_touch_severity": raw_metar_touch.get("severity"),
        "raw_metar_touch_temp_c": _round(raw_metar_touch.get("raw_temp_c"), 1),
        "raw_metar_touch_bucket": _round(raw_metar_touch.get("raw_bucket"), 1),
        "raw_metar_touch_reference_bucket": _round(raw_metar_touch.get("reference_bucket"), 1),
        "raw_metar_touch_delta_c": _round(raw_metar_touch.get("delta_c"), 1),
        "day_max_c": _round(weather_core.get("day_max_c") or observed.get("day_max"), 1),
        "forecast_max_c": _round(forecast_max, 1),
        "forecast_bucket": _round(forecast_bucket, 1),
        "corrected_forecast_max_c": _round(corrected_forecast_max, 1),
        "corrected_forecast_bucket": _round(corrected_forecast_bucket, 1),
        "bias_correction_c": _round(bias_correction.get("correction_c"), 2),
        "bias_correction_scope": bias_correction.get("scope"),
        "bias_correction_training_rows": bias_correction.get("training_rows"),
        "truth_max_c": _round(truth_max, 1),
        "truth_bucket": _round(truth_bucket, 1),
        "exact_bucket_hit": None if exact_hit is None else int(exact_hit),
        "bucket_error": bucket_error,
        "abs_bucket_error": abs(bucket_error) if bucket_error is not None else None,
        "forecast_error_c": _round((forecast_max - truth_max) if forecast_max is not None and truth_max is not None else None, 2),
        "corrected_exact_bucket_hit": None if corrected_exact_hit is None else int(corrected_exact_hit),
        "corrected_bucket_error": corrected_bucket_error,
        "corrected_abs_bucket_error": abs(corrected_bucket_error) if corrected_bucket_error is not None else None,
        "corrected_forecast_error_c": _round(
            (corrected_forecast_max - truth_max)
            if corrected_forecast_max is not None and truth_max is not None
            else None,
            2,
        ),
        "model_avg_c": _round(model_avg, 1),
        "model_avg_error_c": _round((model_avg - truth_max) if model_avg is not None and truth_max is not None else None, 2),
        "confidence": _round(confidence, 1),
        "confidence_band": weather_core.get("confidence_band") or _confidence_band(confidence),
        "scenario_center_c": _round(weather_core.get("scenario_center_c"), 1),
        "scenario_center_bucket": _round(weather_core.get("scenario_center_bucket"), 1),
        "forecast_source": weather_core.get("forecast_source") or forecast.get("source"),
        "locked": bool(weather_core.get("locked") or forecast.get("locked")),
        "day_state": weather_core.get("day_state") or signals.get("day_state"),
        "day_state_bias": weather_core.get("day_state_bias") or signals.get("day_state_bias"),
        "regime": weather_core.get("regime"),
        "nowcast_status": weather_core.get("nowcast_status") or signals.get("nowcast_status"),
        "boundary_risk_status": weather_core.get("boundary_risk_status") or signals.get("boundary_risk_status"),
        "source_agreement_status": source_agreement.get("status"),
        "source_quality_grade": source_agreement.get("quality_grade") or source_qc.get("source_quality_grade"),
        "source_reliability_score": _round((weather_core.get("source_reliability") or {}).get("score") if isinstance(weather_core.get("source_reliability"), dict) else source_reliability.get("reliability_score"), 3),
        "source_reliability_bucket": (weather_core.get("source_reliability") or {}).get("bucket") if isinstance(weather_core.get("source_reliability"), dict) else source_reliability.get("reliability_bucket"),
        "source_conflict_flags": _compact_json(source_agreement.get("conflict_flags") or source_qc.get("source_conflict_flags") or []),
        "truth_status": ((weather_core.get("truth") or {}).get("status") if isinstance(weather_core.get("truth"), dict) else observed.get("temperature_truth_status")),
        "truth_divergence_status": ((weather_core.get("truth") or {}).get("divergence_status") if isinstance(weather_core.get("truth"), dict) else observed.get("temperature_source_divergence_status")),
    }
    return row


def iter_jsonl(path: Path) -> Iterable[Dict[str, Any]]:
    if not path.exists():
        return []
    rows: List[Dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict):
            rows.append(payload)
    return rows


def snapshot_paths(snapshot_dir: Path, *, dates: Sequence[str] = ()) -> List[Path]:
    if dates:
        return [snapshot_dir / f"{date}.jsonl" for date in dates]
    return sorted(snapshot_dir.glob("*.jsonl"))


def build_weather_core_rows(paths: Sequence[Path]) -> List[Dict[str, Any]]:
    rows_by_key: Dict[str, Dict[str, Any]] = {}
    for path in paths:
        for snapshot in iter_jsonl(path):
            row = extract_weather_core_row(snapshot)
            key = str(row.get("feature_key") or "")
            if key:
                rows_by_key[key] = row
    return [rows_by_key[key] for key in sorted(rows_by_key)]


def write_jsonl(rows: Sequence[Mapping[str, Any]], path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(dict(row), ensure_ascii=False, sort_keys=True) + "\n")
    return path


def render_report(rows: Sequence[Mapping[str, Any]], *, output_path: Path, paths: Sequence[Path]) -> str:
    by_city = Counter(str(row.get("icao") or "") for row in rows)
    by_season = Counter(str(row.get("season") or "unknown") for row in rows)
    resolved = [row for row in rows if row.get("exact_bucket_hit") is not None]
    hits = sum(1 for row in resolved if row.get("exact_bucket_hit") == 1)
    hit_rate = hits / len(resolved) * 100.0 if resolved else None
    mae_rows = [abs(float(row["forecast_error_c"])) for row in rows if row.get("forecast_error_c") is not None]
    mae = sum(mae_rows) / len(mae_rows) if mae_rows else None
    lines = [
        "# Weather Core Feature Log",
        "",
        f"- Generated at UTC: `{datetime.now(timezone.utc).isoformat(timespec='seconds')}`.",
        f"- Input snapshot files: **{len(paths)}**.",
        f"- Output: `{output_path}`.",
        f"- Rows: **{len(rows)}**.",
        f"- Resolved weather rows: **{len(resolved)}**.",
        f"- Exact bucket hit: **{hit_rate:.1f}%**." if hit_rate is not None else "- Exact bucket hit: **n/a**.",
        f"- Forecast MAE: **{mae:.2f}C**." if mae is not None else "- Forecast MAE: **n/a**.",
        "",
        "## City coverage",
    ]
    for icao, count in sorted(by_city.items()):
        if icao:
            lines.append(f"- `{icao}`: **{count}** rows")
    lines.extend(["", "## Season coverage"])
    for season, count in sorted(by_season.items()):
        lines.append(f"- `{season}`: **{count}** rows")
    lines.extend(
        [
            "",
            "## Guardrails",
            "- No Polymarket odds, prices, market contracts, edge, BUY/WAIT/NO decision fields.",
            "- This file is for weather-core backtests, seasonal memory, BMA-lite diagnostics, and probability calibration.",
        ]
    )
    return "\n".join(lines) + "\n"


def run_weather_core_feature_logging(
    *,
    snapshot_dir: Path = DEFAULT_SNAPSHOT_DIR,
    output_path: Path = DEFAULT_OUTPUT_PATH,
    report_path: Path = DEFAULT_REPORT_PATH,
    dates: Sequence[str] = (),
) -> Dict[str, Any]:
    paths = [path for path in snapshot_paths(snapshot_dir, dates=dates) if path.exists()]
    rows = build_weather_core_rows(paths)
    write_jsonl(rows, output_path)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(render_report(rows, output_path=output_path, paths=paths), encoding="utf-8")
    return {
        "status": "ok",
        "snapshot_file_count": len(paths),
        "row_count": len(rows),
        "resolved_count": sum(1 for row in rows if row.get("exact_bucket_hit") is not None),
        "exact_hit_count": sum(1 for row in rows if row.get("exact_bucket_hit") == 1),
        "output_path": str(output_path),
        "report_path": str(report_path),
    }


def _parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build market-free weather core feature log from backtest snapshots.")
    parser.add_argument("--snapshot-dir", type=Path, default=DEFAULT_SNAPSHOT_DIR)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_PATH)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT_PATH)
    parser.add_argument("--date", action="append", default=[], help="Optional YYYY-MM-DD snapshot date. Can be repeated.")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = _parse_args(argv)
    result = run_weather_core_feature_logging(
        snapshot_dir=args.snapshot_dir,
        output_path=args.output,
        report_path=args.report,
        dates=args.date,
    )
    print(
        "weather_core_feature_logger "
        f"status={result['status']} rows={result['row_count']} "
        f"resolved={result['resolved_count']} hits={result['exact_hit_count']} output={result['output_path']}"
    )
    print(f"report={result['report_path']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
