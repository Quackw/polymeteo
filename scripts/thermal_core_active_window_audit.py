#!/usr/bin/env python3
"""Historical active-temperature windows for thermal-core trading.

Read-only report.  It converts the warming-speed archive into city-local
thermal windows: active warm-up, peak/plateau, and post-peak NO/lag review.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from statistics import median
from typing import Any, Iterable, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from core.time_oracle import ICAO_TIMEZONES, SNIPER_WINDOWS  # noqa: E402
from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
CITY_MATRIX_CSV = ANALYSIS_DIR / "polymeteo_2_0_warming_speed_city_matrix.csv"
DAILY_CSV = ANALYSIS_DIR / "polymeteo_2_0_warming_speed_daily.csv"
THERMAL_BACKTEST_CSV = ANALYSIS_DIR / "thermal_core_historical_backtest.csv"
PROFILE_AUDIT_JSON = ANALYSIS_DIR / "thermal_core_city_profile_audit.json"
OUTPUT_JSON = ANALYSIS_DIR / "thermal_core_active_window_audit.json"
OUTPUT_MD = ANALYSIS_DIR / "thermal_core_active_window_audit.md"
OUTPUT_CSV = ANALYSIS_DIR / "thermal_core_active_window_audit.csv"

SEASON_MONTHS = {4, 5, 6, 7, 8, 9}
MIN_SEASON_DAYS = 20
STATION_ALIASES = {"LFPG": "LFPB"}
ALIAS_NOTES = {"LFPG": "normalized_to_LFPB_for_current_Paris_Tmax_core"}


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def safe_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    if value in (None, "", "—"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    if not math.isfinite(parsed):
        return default
    return parsed


def safe_int(value: Any, default: int = 0) -> int:
    parsed = safe_float(value)
    return int(parsed) if parsed is not None else default


def read_csv_rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default
    return payload if isinstance(payload, type(default)) else default


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]], fieldnames: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(row))


def parse_month(value: Any) -> Optional[int]:
    text = str(value or "")
    try:
        return datetime.strptime(text[:10], "%Y-%m-%d").month
    except ValueError:
        return None


def percentile(values: Sequence[float], q: float) -> Optional[float]:
    clean = sorted(value for value in values if math.isfinite(value))
    if not clean:
        return None
    if len(clean) == 1:
        return clean[0]
    pos = (len(clean) - 1) * q
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return clean[lo]
    return clean[lo] + (clean[hi] - clean[lo]) * (pos - lo)


def fmt_hour(value: Optional[float]) -> str:
    if value is None:
        return ""
    value = max(0.0, min(23.99, float(value)))
    hour = int(math.floor(value))
    minute = int(round((value - hour) * 60))
    if minute >= 60:
        hour += 1
        minute -= 60
    return f"{hour:02d}:{minute:02d}"


def hour_from_clock(value: Any) -> Optional[float]:
    text = str(value or "").strip()
    if not text or ":" not in text:
        return None
    try:
        hour, minute = text.split(":", 1)
        return float(int(hour)) + float(int(minute[:2])) / 60.0
    except (TypeError, ValueError):
        return None


def round_hour(value: Optional[float]) -> Optional[float]:
    if value is None:
        return None
    return round(float(value), 2)


def group_by_icao(rows: Iterable[Mapping[str, Any]]) -> dict[str, list[Mapping[str, Any]]]:
    grouped: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        icao = normalize_icao(row.get("icao"))
        if icao:
            grouped[icao].append(row)
    return grouped


def normalize_icao(value: Any) -> str:
    raw = str(value or "").strip().upper()
    return STATION_ALIASES.get(raw, raw)


def seasonal_rows(rows: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    scoped = [row for row in rows if parse_month(row.get("local_date")) in SEASON_MONTHS]
    return scoped if len(scoped) >= MIN_SEASON_DAYS else list(rows)


def latest_profile_rows(path: Path = PROFILE_AUDIT_JSON) -> dict[str, Mapping[str, Any]]:
    payload = read_json(path, {})
    rows = payload.get("rows") if isinstance(payload, Mapping) else None
    if not isinstance(rows, list):
        return {}
    output: dict[str, Mapping[str, Any]] = {}
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        icao = normalize_icao(row.get("icao"))
        if icao:
            output[icao] = row
    return output


def class_checkpoint_stats(rows: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    grouped: dict[str, dict[str, dict[float, dict[str, float]]]] = defaultdict(lambda: defaultdict(dict))
    for row in rows:
        icao = normalize_icao(row.get("icao"))
        label = str(row.get("thermal_core_label") or "")
        checkpoint = safe_float(row.get("checkpoint_hour"))
        if not icao or not label or checkpoint is None:
            continue
        bucket = grouped[icao][label].setdefault(checkpoint, {"n": 0, "wins": 0, "touches": 0})
        bucket["n"] += 1
        if str(row.get("status") or "") == "win":
            bucket["wins"] += 1
        if str(row.get("touched_next_bucket") or "").lower() == "true":
            bucket["touches"] += 1

    output: dict[str, dict[str, Any]] = {}
    for icao, by_label in grouped.items():
        output[icao] = {}
        for label, by_checkpoint in by_label.items():
            best = None
            for checkpoint, item in by_checkpoint.items():
                n = int(item["n"])
                if n < 3:
                    continue
                win_rate = item["wins"] / n if n else 0.0
                touch_rate = item["touches"] / n if n else 0.0
                score = touch_rate if label == "fast_warm_breakout" else win_rate
                candidate = {
                    "checkpoint_hour": checkpoint,
                    "n": n,
                    "win_rate": round(win_rate, 4),
                    "touch_rate": round(touch_rate, 4),
                    "score": round(score, 4),
                }
                if best is None or (candidate["score"], candidate["n"]) > (best["score"], best["n"]):
                    best = candidate
            if best is not None:
                output[icao][label] = best
    return output


def active_window_from_history(
    *,
    matrix_row: Mapping[str, Any],
    daily_rows: Sequence[Mapping[str, Any]],
    checkpoint_stats: Mapping[str, Any],
    profile_row: Mapping[str, Any],
) -> dict[str, Any]:
    raw_icao = str(matrix_row.get("icao") or "").strip().upper()
    icao = normalize_icao(raw_icao)
    city = str(matrix_row.get("city") or icao)
    if raw_icao == "LFPG":
        city = "Paris / LFPB"
    scoped = seasonal_rows(daily_rows)
    peak_hours = [value for value in (safe_float(row.get("peak_hour_local")) for row in scoped) if value is not None]

    matrix_peak = safe_float(matrix_row.get("median_peak_hour_local"))
    p25 = percentile(peak_hours, 0.25) if peak_hours else None
    p50 = median(peak_hours) if peak_hours else matrix_peak
    p75 = percentile(peak_hours, 0.75) if peak_hours else None
    if p50 is None:
        p50 = matrix_peak
    if p25 is None and p50 is not None:
        p25 = p50 - 0.75
    if p75 is None and p50 is not None:
        p75 = p50 + 0.75

    avg_range = safe_float(matrix_row.get("avg_daily_range_c"), 7.0) or 7.0
    morning_slope = safe_float(matrix_row.get("avg_morning_slope_c_per_h"), 0.8) or 0.8
    fast_rate = safe_float(matrix_row.get("fast_warm_rate"), 0.0) or 0.0
    stall_rate = safe_float(matrix_row.get("stall_day_rate"), 0.0) or 0.0
    ramp_hours = max(2.5, min(6.5, avg_range / max(0.9, morning_slope + 0.35)))
    if fast_rate >= 0.4:
        ramp_hours = max(2.5, ramp_hours - 0.75)
    if stall_rate >= 0.35:
        ramp_hours = min(6.5, ramp_hours + 0.5)

    active_start = max(6.5, (p25 or p50 or 13.5) - ramp_hours)
    active_end = max(active_start + 1.5, (p50 or 13.5) - 0.25)
    peak_start = max(active_end - 0.25, (p25 or p50 or 13.5) - 0.5)
    peak_end = min(19.5, (p75 or p50 or 13.5) + 0.75)
    post_peak_start = min(20.0, peak_end + 0.25)
    post_peak_end = min(21.0, post_peak_start + (2.5 if stall_rate < 0.45 else 3.0))

    fast_stat = checkpoint_stats.get("fast_warm_breakout") or {}
    no_stat = checkpoint_stats.get("post_peak_upper_NO") or {}
    lag_stat = checkpoint_stats.get("confirmed_bucket_lag") or {}
    current_phase = str(profile_row.get("phase") or "")
    current_action = str(profile_row.get("action") or "")

    confidence = "high"
    if safe_int(matrix_row.get("days")) < 60 or len(scoped) < 30:
        confidence = "low"
    elif safe_int(matrix_row.get("recent_days")) < 7:
        confidence = "medium"

    return {
        "icao": icao,
        "source_icao": raw_icao,
        "alias_note": ALIAS_NOTES.get(raw_icao, ""),
        "city": city,
        "timezone": ICAO_TIMEZONES.get(icao) or "",
        "history_days": safe_int(matrix_row.get("days")),
        "seasonal_days_used": len(scoped),
        "obs_count": safe_int(matrix_row.get("obs_count")),
        "recent_days": safe_int(matrix_row.get("recent_days")),
        "data_quality": matrix_row.get("data_quality") or "",
        "dominant_regime": matrix_row.get("dominant_regime") or "",
        "avg_daily_range_c": round_hour(avg_range),
        "avg_morning_slope_c_h": round_hour(morning_slope),
        "p75_warm60_c_h": round_hour(safe_float(matrix_row.get("p75_max_warm_rate_60m_c_per_h"))),
        "peak_p25_hour": round_hour(p25),
        "peak_median_hour": round_hour(p50),
        "peak_p75_hour": round_hour(p75),
        "active_warm_start_hour": round_hour(active_start),
        "active_warm_end_hour": round_hour(active_end),
        "peak_plateau_start_hour": round_hour(peak_start),
        "peak_plateau_end_hour": round_hour(peak_end),
        "post_peak_review_start_hour": round_hour(post_peak_start),
        "post_peak_review_end_hour": round_hour(post_peak_end),
        "active_warm_window_local": f"{fmt_hour(active_start)}-{fmt_hour(active_end)}",
        "peak_plateau_window_local": f"{fmt_hour(peak_start)}-{fmt_hour(peak_end)}",
        "post_peak_review_window_local": f"{fmt_hour(post_peak_start)}-{fmt_hour(post_peak_end)}",
        "best_fast_warm_checkpoint": fmt_hour(safe_float(fast_stat.get("checkpoint_hour"))),
        "fast_warm_touch_rate": fast_stat.get("touch_rate"),
        "fast_warm_exact_win_rate": fast_stat.get("win_rate"),
        "best_post_peak_no_checkpoint": fmt_hour(safe_float(no_stat.get("checkpoint_hour"))),
        "post_peak_no_win_rate": no_stat.get("win_rate"),
        "best_confirmed_lag_checkpoint": fmt_hour(safe_float(lag_stat.get("checkpoint_hour"))),
        "confirmed_lag_win_rate": lag_stat.get("win_rate"),
        "current_phase": current_phase,
        "current_action": current_action,
        "confidence": confidence,
        "operator_rule": operator_rule(
            active=f"{fmt_hour(active_start)}-{fmt_hour(active_end)}",
            plateau=f"{fmt_hour(peak_start)}-{fmt_hour(peak_end)}",
            post=f"{fmt_hour(post_peak_start)}-{fmt_hour(post_peak_end)}",
            confidence=confidence,
        ),
    }


def operator_rule(*, active: str, plateau: str, post: str, confidence: str) -> str:
    prefix = "use city-specific windows" if confidence != "low" else "collect more history before live"
    return (
        f"{prefix}: fast_warm only {active}; confirmed lag around {plateau}; "
        f"upper-neighbor NO only {post} with fresh actual and stall/plateau proof"
    )


def active_window_from_sniper_fallback(icao: str, config: Mapping[str, Any]) -> dict[str, Any]:
    watch_end = hour_from_clock(config.get("watch_phase_end")) or 12.0
    peak = hour_from_clock(config.get("median_peak_time")) or hour_from_clock(config.get("average_peak_time")) or 14.0
    close = hour_from_clock(config.get("temporal_gate_close")) or min(21.0, peak + 2.5)
    active_start = max(6.5, watch_end - 4.0)
    active_end = max(active_start + 1.5, watch_end)
    peak_start = max(active_end, peak - 0.5)
    peak_end = min(19.5, max(peak_start + 1.0, peak + 1.0))
    post_peak_start = min(20.0, peak_end + 0.25)
    post_peak_end = max(post_peak_start + 1.0, close)
    active = f"{fmt_hour(active_start)}-{fmt_hour(active_end)}"
    plateau = f"{fmt_hour(peak_start)}-{fmt_hour(peak_end)}"
    post = f"{fmt_hour(post_peak_start)}-{fmt_hour(post_peak_end)}"
    return {
        "icao": icao,
        "source_icao": icao,
        "alias_note": "",
        "city": icao,
        "timezone": str(config.get("timezone") or ICAO_TIMEZONES.get(icao) or ""),
        "history_days": 0,
        "seasonal_days_used": 0,
        "obs_count": 0,
        "recent_days": 0,
        "data_quality": "sniper_window_config_fallback",
        "dominant_regime": str(config.get("operator_override") or "shadow_collect"),
        "avg_daily_range_c": None,
        "avg_morning_slope_c_h": None,
        "p75_warm60_c_h": None,
        "peak_p25_hour": None,
        "peak_median_hour": round_hour(peak),
        "peak_p75_hour": None,
        "active_warm_start_hour": round_hour(active_start),
        "active_warm_end_hour": round_hour(active_end),
        "peak_plateau_start_hour": round_hour(peak_start),
        "peak_plateau_end_hour": round_hour(peak_end),
        "post_peak_review_start_hour": round_hour(post_peak_start),
        "post_peak_review_end_hour": round_hour(post_peak_end),
        "active_warm_window_local": active,
        "peak_plateau_window_local": plateau,
        "post_peak_review_window_local": post,
        "best_fast_warm_checkpoint": "",
        "fast_warm_touch_rate": None,
        "fast_warm_exact_win_rate": None,
        "best_post_peak_no_checkpoint": "",
        "post_peak_no_win_rate": None,
        "best_confirmed_lag_checkpoint": "",
        "confirmed_lag_win_rate": None,
        "current_phase": "",
        "current_action": "",
        "confidence": "low",
        "operator_rule": operator_rule(active=active, plateau=plateau, post=post, confidence="low"),
    }


def build_rows(
    *,
    city_matrix_csv: Path = CITY_MATRIX_CSV,
    daily_csv: Path = DAILY_CSV,
    thermal_backtest_csv: Path = THERMAL_BACKTEST_CSV,
    profile_json: Path = PROFILE_AUDIT_JSON,
    include_sniper_fallbacks: Optional[bool] = None,
) -> list[dict[str, Any]]:
    matrix_rows = read_csv_rows(city_matrix_csv)
    daily_by_icao = group_by_icao(read_csv_rows(daily_csv))
    checkpoint_by_icao = class_checkpoint_stats(read_csv_rows(thermal_backtest_csv))
    profile_by_icao = latest_profile_rows(profile_json)
    output: list[dict[str, Any]] = []
    for matrix_row in matrix_rows:
        icao = normalize_icao(matrix_row.get("icao"))
        if not icao:
            continue
        output.append(
            active_window_from_history(
                matrix_row=matrix_row,
                daily_rows=daily_by_icao.get(icao, []),
                checkpoint_stats=checkpoint_by_icao.get(icao, {}),
                profile_row=profile_by_icao.get(icao, {}),
            )
        )
    if include_sniper_fallbacks is None:
        include_sniper_fallbacks = (
            city_matrix_csv == CITY_MATRIX_CSV
            and daily_csv == DAILY_CSV
            and thermal_backtest_csv == THERMAL_BACKTEST_CSV
            and profile_json == PROFILE_AUDIT_JSON
        )
    if include_sniper_fallbacks:
        present = {str(row.get("icao") or "") for row in output}
        for raw_icao, config in sorted(SNIPER_WINDOWS.items()):
            icao = normalize_icao(raw_icao)
            if icao in present or not isinstance(config, Mapping):
                continue
            output.append(active_window_from_sniper_fallback(icao, config))
            present.add(icao)
    output.sort(key=lambda row: (str(row.get("timezone") or ""), str(row.get("icao") or "")))
    return output


def summarize(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    live_ready_timing = [
        row.get("icao")
        for row in rows
        if row.get("confidence") in {"high", "medium"} and row.get("post_peak_no_win_rate") not in (None, "")
    ]
    return {
        "cities": len(rows),
        "high_confidence": sum(1 for row in rows if row.get("confidence") == "high"),
        "medium_confidence": sum(1 for row in rows if row.get("confidence") == "medium"),
        "low_confidence": sum(1 for row in rows if row.get("confidence") == "low"),
        "timing_ready_for_post_peak_no": live_ready_timing,
    }


def build_payload(
    *,
    city_matrix_csv: Path = CITY_MATRIX_CSV,
    daily_csv: Path = DAILY_CSV,
    thermal_backtest_csv: Path = THERMAL_BACKTEST_CSV,
    profile_json: Path = PROFILE_AUDIT_JSON,
    generated_at_utc: Optional[str] = None,
    include_sniper_fallbacks: Optional[bool] = None,
) -> dict[str, Any]:
    rows = build_rows(
        city_matrix_csv=city_matrix_csv,
        daily_csv=daily_csv,
        thermal_backtest_csv=thermal_backtest_csv,
        profile_json=profile_json,
        include_sniper_fallbacks=include_sniper_fallbacks,
    )
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "thermal_core_active_window_audit",
        "read_only": True,
        "source_paths": {
            "city_matrix_csv": str(city_matrix_csv),
            "daily_csv": str(daily_csv),
            "thermal_backtest_csv": str(thermal_backtest_csv),
            "profile_json": str(profile_json),
        },
        "summary": summarize(rows),
        "rows": rows,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Thermal Core Active Window Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only timing passport**. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Cities: **{summary.get('cities')}**",
        f"- Confidence: high `{summary.get('high_confidence')}`, medium `{summary.get('medium_confidence')}`, low `{summary.get('low_confidence')}`",
        f"- Timing-ready for post-peak NO: `{summary.get('timing_ready_for_post_peak_no')}`",
        "",
        "## City Windows",
        "",
        "| City | TZ | Active warm | Peak/plateau | Post-peak review | Peak median | Best stats | Rule |",
        "|---|---|---:|---:|---:|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        stats = (
            f"NO {row.get('best_post_peak_no_checkpoint') or 'n/a'} wr={row.get('post_peak_no_win_rate')}; "
            f"lag {row.get('best_confirmed_lag_checkpoint') or 'n/a'} wr={row.get('confirmed_lag_win_rate')}; "
            f"fast {row.get('best_fast_warm_checkpoint') or 'n/a'} touch={row.get('fast_warm_touch_rate')}"
        )
        lines.append(
            f"| {row.get('city')} / {row.get('icao')} | {row.get('timezone') or 'n/a'} | "
            f"{row.get('active_warm_window_local')} | {row.get('peak_plateau_window_local')} | "
            f"{row.get('post_peak_review_window_local')} | {fmt_hour(safe_float(row.get('peak_median_hour')))} | "
            f"{stats} | {row.get('operator_rule')} |"
        )
    lines.extend(
        [
            "",
            "## How To Use",
            "",
            "- `fast_warm_breakout`: only inside `Active warm`; treat as touch/repricing, not hold-to-settlement YES.",
            "- `confirmed_bucket_lag`: only around `Peak/plateau` after the actual bucket is printed and quote is still cheap.",
            "- `post_peak_upper_NO`: only inside `Post-peak review` with fresh actual temperature plus stall/plateau proof.",
            "- Cities with low confidence stay shadow until more same-season history and paper closeout rows arrive.",
        ]
    )
    return "\n".join(lines).rstrip() + "\n"


def run_thermal_core_active_window_audit(
    *,
    city_matrix_csv: Path = CITY_MATRIX_CSV,
    daily_csv: Path = DAILY_CSV,
    thermal_backtest_csv: Path = THERMAL_BACKTEST_CSV,
    profile_json: Path = PROFILE_AUDIT_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload(
        city_matrix_csv=city_matrix_csv,
        daily_csv=daily_csv,
        thermal_backtest_csv=thermal_backtest_csv,
        profile_json=profile_json,
    )
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    fieldnames = [
        "icao",
        "source_icao",
        "alias_note",
        "city",
        "timezone",
        "history_days",
        "seasonal_days_used",
        "recent_days",
        "data_quality",
        "dominant_regime",
        "active_warm_window_local",
        "peak_plateau_window_local",
        "post_peak_review_window_local",
        "peak_median_hour",
        "best_fast_warm_checkpoint",
        "fast_warm_touch_rate",
        "fast_warm_exact_win_rate",
        "best_post_peak_no_checkpoint",
        "post_peak_no_win_rate",
        "best_confirmed_lag_checkpoint",
        "confirmed_lag_win_rate",
        "current_phase",
        "current_action",
        "confidence",
        "operator_rule",
    ]
    write_csv(output_csv, payload.get("rows") or [], fieldnames)
    return payload


def main() -> int:
    payload = run_thermal_core_active_window_audit()
    summary = payload.get("summary") or {}
    print(
        "thermal_core_active_window_audit "
        f"cities={summary.get('cities')} "
        f"high={summary.get('high_confidence')} "
        f"medium={summary.get('medium_confidence')} "
        f"low={summary.get('low_confidence')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
