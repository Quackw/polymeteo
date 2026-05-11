#!/usr/bin/env python3
from __future__ import annotations

"""Build shadow QRF-ready feature rows from Polymeteo backtest snapshots.

The output is training/audit material only. It deliberately does not feed
BUY/WAIT/NO logic; it captures the weather, model, market, season, and regime
state needed to calibrate exact-bucket probabilities later.
"""

import argparse
import json
import math
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


DEFAULT_SNAPSHOT_DIR = BASE_DIR / "data" / "backtest_snapshots"
DEFAULT_OUTPUT_PATH = BASE_DIR / "data" / "qrf_feature_log.jsonl"
DEFAULT_REPORT_PATH = BASE_DIR / "reports" / "analysis" / "qrf_feature_log_report.md"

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


def _safe_int(value: Any) -> Optional[int]:
    number = _safe_float(value)
    if number is None:
        return None
    return int(number)


def _round(value: Any, digits: int = 3) -> Optional[float]:
    number = _safe_float(value)
    if number is None:
        return None
    return round(float(number), digits)


def _json_compact(value: Any) -> str:
    if value in (None, "", []):
        return ""
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _csv_list(value: Any) -> str:
    if not isinstance(value, list):
        return ""
    return ",".join(str(item) for item in value if item not in (None, ""))


def season_for_month(month: Optional[int]) -> str:
    if month in (12, 1, 2):
        return "winter"
    if month in (3, 4, 5):
        return "spring"
    if month in (6, 7, 8):
        return "summer"
    if month in (9, 10, 11):
        return "autumn"
    return "unknown"


def time_segment(local_time: Any) -> str:
    text = str(local_time or "").strip()
    match = re.match(r"^(\d{1,2}):(\d{2})", text)
    if not match:
        return "unknown"
    hour = int(match.group(1))
    if hour < 6:
        return "night"
    if hour < 10:
        return "morning"
    if hour < 14:
        return "midday"
    if hour < 18:
        return "afternoon"
    if hour < 22:
        return "evening"
    return "night"


def parse_contract_label(label: Any) -> Tuple[str, Optional[float]]:
    text = str(label or "").strip().replace("°C", "")
    if not text:
        return "", None
    if text.startswith("≤") or text.startswith("<="):
        return "lte", _safe_float(text.lstrip("≤").lstrip("<=").strip())
    if text.startswith("≥") or text.startswith(">="):
        return "gte", _safe_float(text.lstrip("≥").lstrip(">=").strip())
    return "exact", _safe_float(text)


def contract_hit(operator: str, contract_bucket: Optional[float], truth_bucket: Optional[float]) -> Optional[bool]:
    if operator not in {"exact", "gte", "lte"} or contract_bucket is None or truth_bucket is None:
        return None
    if operator == "exact":
        return int(round(float(truth_bucket))) == int(round(float(contract_bucket)))
    if operator == "gte":
        return float(truth_bucket) >= float(contract_bucket)
    return float(truth_bucket) <= float(contract_bucket)


def _snapshot_feature_key(snapshot: Mapping[str, Any]) -> str:
    return "|".join(
        [
            str(snapshot.get("timestamp_utc") or ""),
            str(snapshot.get("icao") or "").upper(),
            str(snapshot.get("local_date") or ""),
            str((snapshot.get("market") or {}).get("predicted_contract") or ""),
        ]
    )


def _truth_bucket(snapshot: Mapping[str, Any]) -> Optional[float]:
    observed = snapshot.get("observed") or {}
    for value in (
        observed.get("temperature_truth_bucket"),
        observed.get("market_reference_bucket"),
        observed.get("current_outcome"),
    ):
        if isinstance(value, str) and "°" in value:
            value = value.replace("°C", "").strip()
        number = _safe_float(value)
        if number is not None:
            return float(number)
    truth_max = _safe_float(observed.get("temperature_truth_max") or observed.get("market_reference_max") or observed.get("day_max"))
    if truth_max is None:
        return None
    return float(round(truth_max))


def _model_fields(models: Mapping[str, Any]) -> Dict[str, Any]:
    model_range = models.get("range") if isinstance(models.get("range"), list) else []
    low = _safe_float(model_range[0]) if len(model_range) >= 1 else None
    high = _safe_float(model_range[1]) if len(model_range) >= 2 else None
    maxes = models.get("maxes") if isinstance(models.get("maxes"), dict) else {}
    values = [_safe_float(value) for value in maxes.values()]
    values = [value for value in values if value is not None]
    if low is None and values:
        low = min(values)
    if high is None and values:
        high = max(values)
    fields: Dict[str, Any] = {
        "model_avg_c": _round(models.get("avg")),
        "model_low_c": _round(low),
        "model_high_c": _round(high),
        "model_spread_c": _round((high - low) if high is not None and low is not None else None),
        "model_count": len(values),
        "model_maxes_json": _json_compact(maxes),
    }
    for model_name, value in sorted(maxes.items()):
        safe_name = re.sub(r"[^a-z0-9]+", "_", str(model_name).lower()).strip("_")
        if safe_name:
            fields[f"model_{safe_name}_c"] = _round(value)
    return fields


def extract_feature_row(snapshot: Mapping[str, Any]) -> Dict[str, Any]:
    metar = snapshot.get("metar") if isinstance(snapshot.get("metar"), dict) else {}
    observed = snapshot.get("observed") if isinstance(snapshot.get("observed"), dict) else {}
    forecast = snapshot.get("forecast") if isinstance(snapshot.get("forecast"), dict) else {}
    models = snapshot.get("models") if isinstance(snapshot.get("models"), dict) else {}
    market = snapshot.get("market") if isinstance(snapshot.get("market"), dict) else {}
    signals = snapshot.get("signals") if isinstance(snapshot.get("signals"), dict) else {}
    source_qc = snapshot.get("source_qc") if isinstance(snapshot.get("source_qc"), dict) else {}
    source_reliability = snapshot.get("source_reliability") if isinstance(snapshot.get("source_reliability"), dict) else {}
    weather_core = snapshot.get("weather_core") if isinstance(snapshot.get("weather_core"), dict) else {}

    local_date = str(snapshot.get("local_date") or "")
    month = None
    if len(local_date) >= 7:
        month = _safe_int(local_date[5:7])
    predicted_contract = market.get("predicted_contract")
    operator, contract_bucket = parse_contract_label(predicted_contract)
    truth_bucket = _truth_bucket(snapshot)
    truth_max = _safe_float(observed.get("temperature_truth_max") or observed.get("market_reference_max") or observed.get("day_max"))
    forecast_max = _safe_float(forecast.get("final_max") or forecast.get("raw_forecast"))
    model_avg = _safe_float(models.get("avg"))
    scenario_center = _safe_float(weather_core.get("scenario_center_c"))
    hit = contract_hit(operator, contract_bucket, truth_bucket)

    row: Dict[str, Any] = {
        "feature_schema_version": FEATURE_SCHEMA_VERSION,
        "feature_key": _snapshot_feature_key(snapshot),
        "snapshot_schema_version": snapshot.get("schema_version"),
        "timestamp_utc": snapshot.get("timestamp_utc"),
        "local_date": local_date,
        "local_time": snapshot.get("local_time"),
        "month": month,
        "season": season_for_month(month),
        "time_segment": time_segment(snapshot.get("local_time")),
        "icao": str(snapshot.get("icao") or "").upper(),
        "city": snapshot.get("city"),
        "station_tz": snapshot.get("station_tz"),
        "metar_temp_c": _round(metar.get("temp")),
        "metar_raw_temp_c": _round(metar.get("raw_temp")),
        "metar_dewpoint_c": _round(metar.get("dewpoint")),
        "metar_wind_kt": _round(metar.get("wind_kt")),
        "metar_age_min": _round(metar.get("age_min")),
        "metar_source": metar.get("source"),
        "metar_time_utc": metar.get("time_utc"),
        "metar_sky_count": len(metar.get("sky") or []) if isinstance(metar.get("sky"), list) else 0,
        "metar_phenomena_count": len(metar.get("phenomena") or []) if isinstance(metar.get("phenomena"), list) else 0,
        "observed_day_max_c": _round(observed.get("day_max")),
        "observed_day_max_time_local": observed.get("day_max_time_local"),
        "peak_lock_first_local": observed.get("peak_lock_first_local"),
        "market_reference_max_c": _round(observed.get("market_reference_max")),
        "market_reference_bucket": _round(observed.get("market_reference_bucket")),
        "market_reference_source": observed.get("market_reference_source"),
        "market_reference_status": observed.get("market_reference_status"),
        "truth_max_c": _round(truth_max),
        "truth_bucket": _round(truth_bucket),
        "truth_status": observed.get("temperature_truth_status"),
        "truth_contract_status": observed.get("temperature_truth_contract_status"),
        "temperature_decision_ladder": observed.get("temperature_decision_ladder"),
        "temperature_source_divergence_status": observed.get("temperature_source_divergence_status"),
        "forecast_final_max_c": _round(forecast_max),
        "forecast_raw_max_c": _round(forecast.get("raw_forecast")),
        "forecast_model_ref_c": _round(forecast.get("model_ref")),
        "forecast_confidence": _round(forecast.get("confidence")),
        "forecast_source": forecast.get("source"),
        "forecast_locked": bool(forecast.get("locked")),
        "resolution_mode": forecast.get("resolution_mode"),
        "resolution_status": forecast.get("resolution_status"),
        "resolution_guard_blocked": bool(forecast.get("resolution_guard_blocked")),
        "market_predicted_contract": predicted_contract,
        "market_contract_operator": operator,
        "market_contract_bucket_c": _round(contract_bucket),
        "market_predicted_contract_price": _round(market.get("predicted_contract_price"), 6),
        "market_odds_updated_at": market.get("odds_updated_at"),
        "market_url": market.get("polymarket_url"),
        "market_odds_json": _json_compact(market.get("odds") if isinstance(market.get("odds"), dict) else {}),
        "contract_hit": hit,
        "contract_hit_int": None if hit is None else int(hit),
        "bucket_distance_c": _round((truth_bucket - contract_bucket) if truth_bucket is not None and contract_bucket is not None else None),
        "forecast_error_c": _round((truth_max - forecast_max) if truth_max is not None and forecast_max is not None else None),
        "model_avg_error_c": _round((truth_max - model_avg) if truth_max is not None and model_avg is not None else None),
        "regime": weather_core.get("regime"),
        "regime_title": weather_core.get("regime_title"),
        "scenario_center_c": _round(scenario_center),
        "scenario_center_bucket": _round(weather_core.get("scenario_center_bucket")),
        "scenario_center_source": weather_core.get("scenario_center_source"),
        "scenario_center_delta_vs_model_avg_c": _round((scenario_center - model_avg) if scenario_center is not None and model_avg is not None else None),
        "remaining_gain_c": _round(weather_core.get("remaining_gain_c")),
        "decision": signals.get("decision"),
        "decision_reason": signals.get("decision_reason"),
        "decision_score": _round(signals.get("decision_score")),
        "edge_pct": _round(signals.get("edge_pct"), 6),
        "contract_label": signals.get("contract_label"),
        "consensus_status": signals.get("consensus_status"),
        "nowcast_status": signals.get("nowcast_status"),
        "boundary_risk_status": signals.get("boundary_risk_status"),
        "day_state": signals.get("day_state"),
        "day_state_bias": signals.get("day_state_bias"),
        "issue_local_time": signals.get("issue_local_time"),
        "hours_to_peak": _round(signals.get("hours_to_peak")),
        "peak_local": _round(signals.get("peak_local")),
        "past_peak": bool(signals.get("past_peak")),
        "closeout_mode": bool(signals.get("closeout_mode")),
        "safety_status": signals.get("safety_status"),
        "source_quality_grade": source_qc.get("source_quality_grade") or signals.get("source_quality_grade"),
        "source_conflict_flags": _csv_list(source_qc.get("source_conflict_flags") or signals.get("source_conflict_flags")),
        "observation_trust_score": _round(source_qc.get("observation_trust_score")),
        "source_reliability_score": _round(source_reliability.get("reliability_score")),
        "source_reliability_bucket": source_reliability.get("reliability_bucket"),
        "source_sample_size": _safe_int(source_reliability.get("sample_size")),
        "taf_present": bool(source_qc.get("taf_present")),
        "taf_parse_ok": bool(source_qc.get("taf_parse_ok")),
        "forecast_loaded": bool(source_qc.get("forecast_loaded")),
        "primary_forecast_loaded": bool(source_qc.get("primary_forecast_loaded")),
        "ensemble_loaded": bool(source_qc.get("ensemble_loaded")),
        "wu_present": bool(source_qc.get("wu_present")),
        "pws_present": bool(source_qc.get("pws_present")),
        "nearby_count": _safe_int(source_qc.get("nearby_count")),
        "nearby_fresh_count": _safe_int(source_qc.get("nearby_fresh_count")),
        "source_qc_model_spread_c": _round(source_qc.get("model_spread")),
    }
    row.update(_model_fields(models))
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


def build_feature_rows(paths: Sequence[Path]) -> List[Dict[str, Any]]:
    rows_by_key: Dict[str, Dict[str, Any]] = {}
    for path in paths:
        for snapshot in iter_jsonl(path):
            row = extract_feature_row(snapshot)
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
    by_regime = Counter(str(row.get("regime") or "unknown") for row in rows if row.get("regime") is not None)
    by_nowcast = Counter(str(row.get("nowcast_status") or "unknown") for row in rows if row.get("nowcast_status") is not None)
    by_boundary_risk = Counter(
        str(row.get("boundary_risk_status") or "unknown") for row in rows if row.get("boundary_risk_status") is not None
    )
    by_scenario_center_source = Counter(
        str(row.get("scenario_center_source") or "unknown") for row in rows if row.get("scenario_center_source") is not None
    )
    by_truth_contract = Counter(
        str(row.get("truth_contract_status") or "unknown") for row in rows if row.get("truth_contract_status") is not None
    )
    by_temperature_ladder = Counter(
        str(row.get("temperature_decision_ladder") or "unknown") for row in rows if row.get("temperature_decision_ladder") is not None
    )
    resolved = [row for row in rows if row.get("contract_hit_int") is not None]
    exact = [row for row in resolved if row.get("market_contract_operator") == "exact"]
    resolution_guard_blocked = sum(1 for row in rows if row.get("resolution_guard_blocked") is True)
    latest_run = datetime.now(timezone.utc).isoformat(timespec="seconds")
    lines = [
        "# QRF Feature Log",
        "",
        f"- Generated at UTC: `{latest_run}`.",
        f"- Input snapshot files: **{len(paths)}**.",
        f"- Output: `{output_path}`.",
        f"- Rows: **{len(rows)}**.",
        f"- Resolved contract labels: **{len(resolved)}**.",
        f"- Exact-bucket labels: **{len(exact)}**.",
        f"- Resolution guard blocked: **{resolution_guard_blocked}**.",
        "",
        "## City coverage",
    ]
    for icao, count in sorted(by_city.items()):
        if icao:
            lines.append(f"- `{icao}`: **{count}** rows")
    lines.extend(["", "## Season coverage"])
    for season, count in sorted(by_season.items()):
        lines.append(f"- `{season}`: **{count}** rows")
    if by_regime:
        lines.extend(["", "## Regime coverage"])
        for label, count in sorted(by_regime.items()):
            lines.append(f"- `{label}`: **{count}** rows")
    if by_nowcast:
        lines.extend(["", "## Nowcast coverage"])
        for label, count in sorted(by_nowcast.items()):
            lines.append(f"- `{label}`: **{count}** rows")
    if by_boundary_risk:
        lines.extend(["", "## Boundary risk coverage"])
        for label, count in sorted(by_boundary_risk.items()):
            lines.append(f"- `{label}`: **{count}** rows")
    if by_scenario_center_source:
        lines.extend(["", "## Scenario center coverage"])
        for label, count in sorted(by_scenario_center_source.items()):
            lines.append(f"- `{label}`: **{count}** rows")
    if by_truth_contract:
        lines.extend(["", "## Truth contract status coverage"])
        for label, count in sorted(by_truth_contract.items()):
            lines.append(f"- `{label}`: **{count}** rows")
    if by_temperature_ladder:
        lines.extend(["", "## Temperature decision ladder coverage"])
        for label, count in sorted(by_temperature_ladder.items()):
            lines.append(f"- `{label}`: **{count}** rows")
    lines.extend(
        [
            "",
            "## Safety",
            "- This artifact is shadow-only and must not directly alter BUY/WAIT/NO.",
            "- Use it for QRF training, exact-bucket calibration, BMA diagnostics, and seasonal/regime memory.",
        ]
    )
    return "\n".join(lines) + "\n"


def run_qrf_feature_logging(
    *,
    snapshot_dir: Path = DEFAULT_SNAPSHOT_DIR,
    output_path: Path = DEFAULT_OUTPUT_PATH,
    report_path: Path = DEFAULT_REPORT_PATH,
    dates: Sequence[str] = (),
) -> Dict[str, Any]:
    paths = [path for path in snapshot_paths(snapshot_dir, dates=dates) if path.exists()]
    rows = build_feature_rows(paths)
    write_jsonl(rows, output_path)
    report = render_report(rows, output_path=output_path, paths=paths)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(report, encoding="utf-8")
    return {
        "status": "ok",
        "snapshot_file_count": len(paths),
        "row_count": len(rows),
        "resolved_count": sum(1 for row in rows if row.get("contract_hit_int") is not None),
        "exact_count": sum(1 for row in rows if row.get("market_contract_operator") == "exact" and row.get("contract_hit_int") is not None),
        "output_path": str(output_path),
        "report_path": str(report_path),
    }


def _parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build shadow QRF feature log from backtest snapshots.")
    parser.add_argument("--snapshot-dir", type=Path, default=DEFAULT_SNAPSHOT_DIR)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_PATH)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT_PATH)
    parser.add_argument("--date", action="append", default=[], help="Optional YYYY-MM-DD snapshot date. Can be repeated.")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = _parse_args(argv)
    result = run_qrf_feature_logging(
        snapshot_dir=args.snapshot_dir,
        output_path=args.output,
        report_path=args.report,
        dates=args.date,
    )
    print(
        "qrf_feature_logger "
        f"status={result['status']} rows={result['row_count']} "
        f"resolved={result['resolved_count']} exact={result['exact_count']} output={result['output_path']}"
    )
    print(f"report={result['report_path']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
