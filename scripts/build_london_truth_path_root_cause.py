from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


STATION_ICAO = "EGLC"
TARGET_DATES = ("2026-04-22", "2026-04-23")

ARCHIVE_PATH = Path("reports/analysis/london_hourly_archive.csv")
DAILY_RECONSTRUCTION_PATH = Path("reports/analysis/london_daily_max_reconstruction.csv")
SETTLEMENT_CROSSCHECK_PATH = Path("reports/analysis/london_settlement_crosscheck.csv")
SOURCE_VERIFICATION_PATH = Path("data/source_verification.jsonl")
SOURCE_CLOSEOUT_AUDIT_PATH = Path("data/source_closeout_audit.jsonl")
SNAPSHOT_DIR = Path("data/backtest_snapshots")

ROOT_CAUSE_REPORT_PATH = Path("reports/analysis/london_truth_path_root_cause.md")
ROOT_CAUSE_CASES_PATH = Path("reports/analysis/london_truth_path_cases.csv")
ACTIONS_PATH = Path("reports/analysis/london_truth_path_actions.md")
TIMELINE_TEMPLATE = "reports/analysis/london_truth_path_timeline_{date}.csv"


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


def _fmt_float(value: Optional[float], digits: int = 1) -> str:
    if value is None:
        return ""
    return f"{float(value):.{digits}f}"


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


def _iso_utc(value: Any) -> str:
    parsed = _parse_dt(value)
    if parsed is None:
        return _clean(value)
    return parsed.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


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
        for key in row:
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


def _load_jsonl(path: Path) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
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


def _nested(row: Dict[str, Any], *keys: str) -> Any:
    current: Any = row
    for key in keys:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    return current


def load_archive_rows(root: Path, target_date: str) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for row in _read_csv_rows(root / ARCHIVE_PATH):
        timestamp_local = _parse_dt(row.get("timestamp_local"))
        if timestamp_local is None or timestamp_local.date().isoformat() != target_date:
            continue
        out.append(
            {
                "timestamp_utc": _iso_utc(row.get("timestamp_utc")),
                "timestamp_local": timestamp_local.isoformat(timespec="seconds"),
                "temperature_c": _safe_float(row.get("temperature_c")),
                "dew_point_c": _safe_float(row.get("dew_point_c")),
                "pressure_hpa": _safe_float(row.get("pressure_hpa")),
                "wind_speed": _safe_float(row.get("wind_speed")),
                "wind_direction": _safe_float(row.get("wind_direction")),
                "source_name": _clean(row.get("source_name")),
                "source_quality": _clean(row.get("source_quality")),
                "source_conflict": _clean(row.get("source_conflict")),
                "raw_observation": _clean(row.get("raw_observation")),
            }
        )
    return sorted(out, key=lambda item: item["timestamp_utc"])


def _row_by_date(rows: Sequence[Dict[str, str]], date_key: str, target_date: str) -> Dict[str, str]:
    for row in rows:
        if _clean(row.get(date_key)) == target_date:
            return dict(row)
    return {}


def load_snapshot_rows(root: Path, target_date: str) -> List[Dict[str, Any]]:
    path = root / SNAPSHOT_DIR / f"{target_date}.jsonl"
    rows: List[Dict[str, Any]] = []
    for row in _load_jsonl(path):
        if _clean(row.get("icao")).upper() != STATION_ICAO:
            continue
        if _clean(row.get("local_date")) != target_date:
            continue
        rows.append(row)
    rows.sort(key=lambda row: _iso_utc(row.get("timestamp_utc")))
    return rows


def load_verification_rows(root: Path, target_date: str) -> List[Dict[str, Any]]:
    rows = [
        row
        for row in _load_jsonl(root / SOURCE_VERIFICATION_PATH)
        if _clean(row.get("icao")).upper() == STATION_ICAO and _clean(row.get("date_local")) == target_date
    ]
    rows.sort(key=lambda row: _iso_utc(row.get("issued_at_utc")))
    return rows


def load_closeout_rows(root: Path, target_date: str) -> List[Dict[str, Any]]:
    rows = [
        row
        for row in _load_jsonl(root / SOURCE_CLOSEOUT_AUDIT_PATH)
        if _clean(row.get("icao")).upper() == STATION_ICAO and _clean(row.get("date_local")) == target_date
    ]
    rows.sort(key=lambda row: _iso_utc(row.get("timestamp_utc")))
    return rows


def snapshot_point(row: Dict[str, Any]) -> Dict[str, Any]:
    last_signal = _nested(row, "signals", "last_signal") or {}
    source_qc = row.get("source_qc") or {}
    return {
        "timestamp_utc": _iso_utc(row.get("timestamp_utc")),
        "local_time": _clean(row.get("local_time")),
        "metar_temp_c": _safe_float(_nested(row, "metar", "temp")),
        "metar_raw_temp_c": _safe_float(_nested(row, "metar", "raw_temp")),
        "metar_time_utc": _clean(_nested(row, "metar", "time_utc")),
        "metar_source": _clean(_nested(row, "metar", "source")),
        "metar_age_min": _safe_float(_nested(row, "metar", "age_min")),
        "observed_day_max_c": _safe_float(_nested(row, "observed", "day_max")),
        "observed_day_max_time_local": _clean(_nested(row, "observed", "day_max_time_local")),
        "market_reference_max_c": _safe_float(_nested(row, "observed", "market_reference_max")),
        "temperature_truth_status": _clean(_nested(row, "observed", "temperature_truth_status")),
        "temperature_decision_ladder": _clean(_nested(row, "observed", "temperature_decision_ladder")),
        "forecast_final_max_c": _safe_float(_nested(row, "forecast", "final_max")),
        "resolution_mode": _clean(_nested(row, "forecast", "resolution_mode")),
        "display_tmax_c": _safe_float(last_signal.get("display_tmax")),
        "temperature_truth_max_c": _safe_float(last_signal.get("temperature_truth_max_c")),
        "signal_market_reference_max_c": _safe_float(last_signal.get("market_reference_max_c")),
        "wu_history_summary_max_c": _safe_float(last_signal.get("wu_history_summary_max_c")),
        "wu_history_confirm_status": _clean(last_signal.get("wu_history_confirm_status")),
        "source_conflict_flags": ";".join(source_qc.get("source_conflict_flags") or last_signal.get("source_conflict_flags") or []),
    }


def detect_non_monotonic_resets(points: Sequence[Dict[str, Any]], *, tolerance_c: float = 0.5) -> List[Dict[str, Any]]:
    resets: List[Dict[str, Any]] = []
    high_so_far: Optional[float] = None
    high_time = ""
    for point in points:
        current = _safe_float(point.get("observed_day_max_c"))
        if current is None:
            continue
        if high_so_far is None or current > high_so_far:
            high_so_far = current
            high_time = _clean(point.get("timestamp_utc"))
            continue
        if high_so_far - current > tolerance_c:
            resets.append(
                {
                    "timestamp_utc": point.get("timestamp_utc"),
                    "local_time": point.get("local_time"),
                    "previous_high_c": high_so_far,
                    "previous_high_timestamp_utc": high_time,
                    "reset_day_max_c": current,
                    "drop_c": round(high_so_far - current, 1),
                    "market_reference_max_c": point.get("market_reference_max_c"),
                    "temperature_truth_status": point.get("temperature_truth_status"),
                    "source_conflict_flags": point.get("source_conflict_flags"),
                }
            )
    return resets


def summarize_snapshot(points: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    def max_value(key: str) -> Optional[float]:
        values = [_safe_float(point.get(key)) for point in points]
        values = [value for value in values if value is not None]
        return max(values) if values else None

    latest = points[-1] if points else {}
    max_point = max(
        (point for point in points if _safe_float(point.get("observed_day_max_c")) is not None),
        key=lambda point: (_safe_float(point.get("observed_day_max_c")) or -999.0, point.get("timestamp_utc") or ""),
        default={},
    )
    resets = detect_non_monotonic_resets(points)
    snapshot_max = max_value("observed_day_max_c")
    peak_loss_reset = None
    if snapshot_max is not None:
        peak_loss_candidates = [
            reset
            for reset in resets
            if (previous_high := _safe_float(reset.get("previous_high_c"))) is not None
            and abs(previous_high - snapshot_max) <= 0.1
        ]
        if peak_loss_candidates:
            peak_loss_reset = max(peak_loss_candidates, key=lambda reset: _safe_float(reset.get("drop_c")) or 0.0)
    return {
        "snapshot_rows": len(points),
        "snapshot_max_observed_day_max_c": snapshot_max,
        "snapshot_max_observed_time_utc": max_point.get("timestamp_utc", ""),
        "snapshot_max_observed_time_local": max_point.get("local_time", ""),
        "snapshot_latest_observed_day_max_c": latest.get("observed_day_max_c"),
        "snapshot_latest_market_reference_max_c": latest.get("market_reference_max_c"),
        "snapshot_latest_temperature_truth_status": latest.get("temperature_truth_status"),
        "snapshot_latest_display_tmax_c": latest.get("display_tmax_c"),
        "snapshot_latest_truth_max_c": latest.get("temperature_truth_max_c"),
        "snapshot_max_market_reference_c": max_value("market_reference_max_c"),
        "snapshot_max_metar_temp_c": max_value("metar_temp_c"),
        "snapshot_max_raw_temp_c": max_value("metar_raw_temp_c"),
        "reset_count": len(resets),
        "first_reset_utc": resets[0].get("timestamp_utc", "") if resets else "",
        "first_reset_local": resets[0].get("local_time", "") if resets else "",
        "first_reset_drop_c": resets[0].get("drop_c", "") if resets else "",
        "peak_loss_reset_utc": peak_loss_reset.get("timestamp_utc", "") if peak_loss_reset else "",
        "peak_loss_reset_local": peak_loss_reset.get("local_time", "") if peak_loss_reset else "",
        "peak_loss_reset_drop_c": peak_loss_reset.get("drop_c", "") if peak_loss_reset else "",
        "largest_reset_drop_c": max((float(reset.get("drop_c") or 0.0) for reset in resets), default=0.0),
        "resets": resets,
    }


def classify_truth_path_case(
    *,
    archive_max: Optional[float],
    wu_max: Optional[float],
    snapshot_max: Optional[float],
    latest_snapshot_day_max: Optional[float],
    latest_market_reference: Optional[float],
    runtime_actual: Optional[float],
    closeout_day_max: Optional[float],
    reset_count: int,
) -> str:
    evidence_max = max(
        [value for value in (archive_max, wu_max, snapshot_max, latest_market_reference) if value is not None],
        default=None,
    )
    final_runtime = runtime_actual if runtime_actual is not None else closeout_day_max
    if reset_count and evidence_max is not None and latest_snapshot_day_max is not None and evidence_max - latest_snapshot_day_max > 1.0:
        if final_runtime is not None and evidence_max - final_runtime > 1.0:
            return "runtime_closeout_used_reset_day_max"
        return "non_monotonic_day_max_reset_detected"
    if evidence_max is not None and final_runtime is not None and evidence_max - final_runtime > 1.0:
        return "truth_path_loss_without_snapshot_reset"
    if archive_max is not None and wu_max is not None and abs(archive_max - wu_max) > 1.0:
        return "archive_wu_divergent"
    return "no_root_cause_mismatch_detected"


def _action_for_classification(classification: str) -> str:
    if classification == "runtime_closeout_used_reset_day_max":
        return "keep_do_not_touch_add_closeout_guard"
    if classification in {"non_monotonic_day_max_reset_detected", "truth_path_loss_without_snapshot_reset"}:
        return "keep_gated_require_monotonic_replay"
    if classification == "archive_wu_divergent":
        return "keep_shadow_settlement_review"
    return "support_only_monitor"


def build_case(root: Path, target_date: str) -> Dict[str, Any]:
    reconstruction = _row_by_date(_read_csv_rows(root / DAILY_RECONSTRUCTION_PATH), "local_date", target_date)
    settlement = _row_by_date(_read_csv_rows(root / SETTLEMENT_CROSSCHECK_PATH), "local_date", target_date)
    snapshot_points = [snapshot_point(row) for row in load_snapshot_rows(root, target_date)]
    snapshot_summary = summarize_snapshot(snapshot_points)
    verification_rows = load_verification_rows(root, target_date)
    closeout_rows = load_closeout_rows(root, target_date)
    live_verification = next((row for row in verification_rows if str(row.get("row_id", "")).startswith("live:")), verification_rows[-1] if verification_rows else {})
    latest_closeout = closeout_rows[-1] if closeout_rows else {}
    archive_max = _safe_float(reconstruction.get("raw_max_c") or settlement.get("archive_raw_max_c"))
    wu_max = _safe_float(settlement.get("wu_summary_max_c"))
    runtime_actual = _safe_float(live_verification.get("actual_daymax"))
    closeout_day_max = _safe_float(latest_closeout.get("day_max"))
    classification = classify_truth_path_case(
        archive_max=archive_max,
        wu_max=wu_max,
        snapshot_max=_safe_float(snapshot_summary.get("snapshot_max_observed_day_max_c")),
        latest_snapshot_day_max=_safe_float(snapshot_summary.get("snapshot_latest_observed_day_max_c")),
        latest_market_reference=_safe_float(snapshot_summary.get("snapshot_latest_market_reference_max_c")),
        runtime_actual=runtime_actual,
        closeout_day_max=closeout_day_max,
        reset_count=int(snapshot_summary.get("reset_count") or 0),
    )
    return {
        "local_date": target_date,
        "archive_raw_max_c": _fmt_float(archive_max),
        "archive_raw_max_time_local": reconstruction.get("raw_max_time_local") or settlement.get("archive_max_time_local", ""),
        "wu_summary_max_c": _fmt_float(wu_max),
        "wu_status": settlement.get("wu_status", ""),
        "snapshot_max_observed_day_max_c": _fmt_float(_safe_float(snapshot_summary.get("snapshot_max_observed_day_max_c"))),
        "snapshot_max_observed_time_utc": snapshot_summary.get("snapshot_max_observed_time_utc", ""),
        "snapshot_max_observed_time_local": snapshot_summary.get("snapshot_max_observed_time_local", ""),
        "snapshot_latest_observed_day_max_c": _fmt_float(_safe_float(snapshot_summary.get("snapshot_latest_observed_day_max_c"))),
        "snapshot_latest_market_reference_max_c": _fmt_float(_safe_float(snapshot_summary.get("snapshot_latest_market_reference_max_c"))),
        "snapshot_latest_truth_max_c": _fmt_float(_safe_float(snapshot_summary.get("snapshot_latest_truth_max_c"))),
        "runtime_actual_daymax_c": _fmt_float(runtime_actual),
        "runtime_row_id": live_verification.get("row_id", ""),
        "runtime_quality_grade": live_verification.get("verification_quality_grade", ""),
        "closeout_audit_day_max_c": _fmt_float(closeout_day_max),
        "closeout_audit_status": latest_closeout.get("audit_status", ""),
        "reset_count": snapshot_summary.get("reset_count", 0),
        "first_reset_utc": snapshot_summary.get("first_reset_utc", ""),
        "first_reset_local": snapshot_summary.get("first_reset_local", ""),
        "first_reset_drop_c": snapshot_summary.get("first_reset_drop_c", ""),
        "peak_loss_reset_utc": snapshot_summary.get("peak_loss_reset_utc", ""),
        "peak_loss_reset_local": snapshot_summary.get("peak_loss_reset_local", ""),
        "peak_loss_reset_drop_c": snapshot_summary.get("peak_loss_reset_drop_c", ""),
        "largest_reset_drop_c": _fmt_float(_safe_float(snapshot_summary.get("largest_reset_drop_c"))),
        "classification": classification,
        "action": _action_for_classification(classification),
    }


def _timeline_row(event_source: str, timestamp_utc: str, timestamp_local: str = "", **values: Any) -> Dict[str, Any]:
    return {"event_source": event_source, "timestamp_utc": timestamp_utc, "timestamp_local": timestamp_local, **values}


def build_timeline_rows(root: Path, target_date: str) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for row in load_archive_rows(root, target_date):
        rows.append(
            _timeline_row(
                "archive_observation",
                row["timestamp_utc"],
                row["timestamp_local"],
                temperature_c=_fmt_float(row.get("temperature_c")),
                source=row.get("source_name", ""),
                source_conflict=row.get("source_conflict", ""),
                raw_observation=row.get("raw_observation", ""),
                note="raw airport archive observation",
            )
        )

    snapshot_points = [snapshot_point(row) for row in load_snapshot_rows(root, target_date)]
    previous_key = None
    for point in snapshot_points:
        key = (
            point.get("metar_temp_c"),
            point.get("metar_raw_temp_c"),
            point.get("observed_day_max_c"),
            point.get("market_reference_max_c"),
            point.get("temperature_truth_status"),
            point.get("display_tmax_c"),
            point.get("wu_history_summary_max_c"),
            point.get("source_conflict_flags"),
        )
        if key == previous_key:
            continue
        previous_key = key
        rows.append(
            _timeline_row(
                "runtime_snapshot_transition",
                point["timestamp_utc"],
                point.get("local_time", ""),
                metar_temp_c=_fmt_float(point.get("metar_temp_c")),
                metar_raw_temp_c=_fmt_float(point.get("metar_raw_temp_c")),
                observed_day_max_c=_fmt_float(point.get("observed_day_max_c")),
                market_reference_max_c=_fmt_float(point.get("market_reference_max_c")),
                temperature_truth_status=point.get("temperature_truth_status", ""),
                display_tmax_c=_fmt_float(point.get("display_tmax_c")),
                temperature_truth_max_c=_fmt_float(point.get("temperature_truth_max_c")),
                wu_history_summary_max_c=_fmt_float(point.get("wu_history_summary_max_c")),
                flags=point.get("source_conflict_flags", ""),
                note="snapshot changed max/source state",
            )
        )

    for reset in detect_non_monotonic_resets(snapshot_points):
        rows.append(
            _timeline_row(
                "detected_day_max_reset",
                reset.get("timestamp_utc", ""),
                reset.get("local_time", ""),
                previous_high_c=_fmt_float(reset.get("previous_high_c")),
                reset_day_max_c=_fmt_float(reset.get("reset_day_max_c")),
                drop_c=_fmt_float(reset.get("drop_c")),
                market_reference_max_c=_fmt_float(reset.get("market_reference_max_c")),
                temperature_truth_status=reset.get("temperature_truth_status", ""),
                flags=reset.get("source_conflict_flags", ""),
                note="observed day_max moved down after a higher max had already been seen",
            )
        )

    for row in load_verification_rows(root, target_date):
        rows.append(
            _timeline_row(
                "source_verification",
                _iso_utc(row.get("issued_at_utc")),
                row.get("issue_local_time_at_issue", ""),
                actual_daymax_c=_fmt_float(_safe_float(row.get("actual_daymax"))),
                issued_display_tmax_c=_fmt_float(_safe_float(row.get("issued_display_tmax"))),
                issued_forecast_max_c=_fmt_float(_safe_float(row.get("issued_forecast_max"))),
                row_id=row.get("row_id", ""),
                quality=row.get("verification_quality_grade", ""),
                flags=";".join(row.get("source_conflict_flags_at_issue") or []),
                note="verification row written from closeout/log_entry",
            )
        )

    for row in load_closeout_rows(root, target_date):
        rows.append(
            _timeline_row(
                "closeout_audit",
                _iso_utc(row.get("timestamp_utc")),
                "",
                day_max_c=_fmt_float(_safe_float(row.get("day_max"))),
                predicted_max_c=_fmt_float(_safe_float(row.get("predicted_max"))),
                audit_status=row.get("audit_status", ""),
                reason=row.get("reason", ""),
                verification_row_id=row.get("verification_row_id", ""),
                note="midnight closeout audit row",
            )
        )

    return sorted(rows, key=lambda row: (row.get("timestamp_utc", ""), row.get("event_source", "")))


def render_root_cause_report(cases: Sequence[Dict[str, Any]]) -> str:
    lines = [
        "# London Truth-Path Root Cause",
        "",
        "Scope: `EGLC` London, focused on `2026-04-22` and `2026-04-23`. This is audit/shadow analysis only; live truth, alerts, settlement contract, and trading routes were not changed.",
        "",
        "## Verdict",
        "",
        "- London archive is structurally strong, and the runtime snapshot stream did see the intraday max.",
        "- The failure is downstream of detection: `observed.day_max` became non-monotonic late in the day and dropped from the already-seen peak to a lower evening value.",
        "- Closeout/source verification then used the reset `day_max` as `actual_daymax`, producing false `10.0°C` rows while WU/market-reference/archive still pointed to the higher max.",
        "- This is a truth-path persistence/closeout guard problem, not a normal forecast miss.",
        "",
        "## Cases",
        "",
        "| Date | Archive | WU | Snapshot saw | Latest day_max | Market ref | Runtime closeout | Reset | Classification | Action |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |",
    ]
    for row in cases:
        lines.append(
            f"| `{row['local_date']}` | {row['archive_raw_max_c'] or 'n/a'} | {row['wu_summary_max_c'] or 'n/a'} "
            f"| {row['snapshot_max_observed_day_max_c'] or 'n/a'} | {row['snapshot_latest_observed_day_max_c'] or 'n/a'} "
            f"| {row['snapshot_latest_market_reference_max_c'] or 'n/a'} | {row['runtime_actual_daymax_c'] or 'n/a'} "
            f"| {row.get('peak_loss_reset_drop_c') or row['largest_reset_drop_c'] or '0.0'} | `{row['classification']}` | `{row['action']}` |"
        )
    lines.extend(
        [
            "",
            "## Root Cause Chain",
            "",
            "1. Intraday runtime detected the rise and wrote a higher `observed.day_max`.",
            "2. Later in closeout mode, the proxy `observed.day_max` dropped to the current/evening temperature instead of staying monotonic.",
            "3. `market_reference_max` / WU summary still carried the settlement-aware higher value, so the truth contract had enough evidence to avoid a final low max.",
            "4. The closeout verifier/log path nevertheless used the reset proxy `day_max` for `actual_daymax` and finalized the wrong row.",
            "",
            "## Required Guardrail",
            "",
            "- Implemented guard: if same-day market/source evidence shows a max more than `1.0°C` above closeout `day_max`, the row is flagged `blocked_truth_path_loss` and is not treated as valid calibration truth.",
            "- For WU-settled London, `market_reference_max` must be preserved through closeout and must not be overwritten by a lower proxy max.",
            "- London remains `do_not_touch` for trading until this guard runs cleanly over fresh closeouts.",
            "",
        ]
    )
    return "\n".join(lines)


def render_actions(cases: Sequence[Dict[str, Any]]) -> str:
    risky = [row for row in cases if row.get("action") != "support_only_monitor"]
    lines = [
        "# London Truth-Path Actions",
        "",
        "This is the practical repair route for taking London from strong archive diagnostics toward a safe support/watch candidate.",
        "",
        "## Current Operational Status",
        "",
        "- Role: `SHADOW / DO_NOT_TOUCH` for trading.",
        "- Allowed now: nightly diagnostics, archive/WU/root-cause analysis, shadow calibration.",
        "- Not allowed now: market-confirmed alerts, trading watch promotion, calibration retune from the bad `10°C` closeout rows.",
        "",
        "## Immediate Fix Plan",
        "",
            "1. Done: closeout truth-path guard now blocks verification rows when closeout `day_max` is below preserved market/source reference by more than `1.0°C`.",
            "2. Exclude flagged London closeout rows from calibration/backtest scoring until reconciled.",
        "3. Persist monotonic intraday max separately from current temperature so restart/replay cannot lower the already-seen max.",
        "4. Keep `max_preserving` / `hybrid` archive policy for London diagnostics; keep `last_valid` out of hard max paths.",
        "5. Re-run fresh London closeouts for at least 7 stable days before considering `SHADOW → WATCH`.",
        "",
        "## Case-Specific Notes",
        "",
    ]
    if not risky:
        lines.append("- No risky London truth-path cases in this run.")
    for row in risky:
        lines.append(
            f"- `{row['local_date']}`: `{row['classification']}`. Snapshot saw `{row['snapshot_max_observed_day_max_c']}°C`, "
            f"peak-loss reset at `{row.get('peak_loss_reset_local') or row.get('first_reset_local')}` dropped by "
            f"`{row.get('peak_loss_reset_drop_c') or row.get('largest_reset_drop_c')}°C`; "
            f"latest proxy ended at `{row['snapshot_latest_observed_day_max_c']}°C`, closeout wrote `{row['runtime_actual_daymax_c']}°C`."
        )
    lines.extend(
        [
            "",
            "## Promotion Gate",
            "",
            "- `WATCH` only after no non-monotonic max resets and no WU/archive/runtime closeout mismatch for a sustained fresh window.",
            "- `SUPPORT` only after London cards can explain settlement/source state without using proxy as final truth.",
            "- `TRADING` remains out of scope for this repair cycle.",
            "",
        ]
    )
    return "\n".join(lines)


def build_outputs(root: Path, target_dates: Sequence[str] = TARGET_DATES) -> Dict[str, Any]:
    cases = [build_case(root, target_date) for target_date in target_dates]
    _write_csv_rows(root / ROOT_CAUSE_CASES_PATH, cases)
    _write_text(root / ROOT_CAUSE_REPORT_PATH, render_root_cause_report(cases))
    _write_text(root / ACTIONS_PATH, render_actions(cases))

    timeline_paths: List[str] = []
    for target_date in target_dates:
        timeline_path = root / TIMELINE_TEMPLATE.format(date=target_date)
        timeline_rows = build_timeline_rows(root, target_date)
        _write_csv_rows(timeline_path, timeline_rows)
        timeline_paths.append(str(timeline_path))

    return {
        "station": STATION_ICAO,
        "dates": list(target_dates),
        "cases": len(cases),
        "risky_cases": sum(1 for row in cases if row.get("action") != "support_only_monitor"),
        "classifications": {row["local_date"]: row["classification"] for row in cases},
        "paths": [
            str(root / ROOT_CAUSE_REPORT_PATH),
            str(root / ROOT_CAUSE_CASES_PATH),
            str(root / ACTIONS_PATH),
            *timeline_paths,
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Build London truth-path root-cause artifacts.")
    parser.add_argument("--dates", nargs="*", default=list(TARGET_DATES), help="Local dates to analyze.")
    args = parser.parse_args()
    outputs = build_outputs(REPO_ROOT, target_dates=args.dates)
    print(json.dumps(outputs, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
