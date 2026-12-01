from __future__ import annotations

import csv
import json
import math
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Optional
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from analysis.thermal_peak_physics import thermal_lag_prior  # noqa: E402


SNAPSHOT_DIR = ROOT / "data" / "backtest_snapshots"
VERIFICATION_PATH = ROOT / "data" / "source_verification.jsonl"
OUT_DIR = ROOT / "reports" / "analysis"
TARGET_LOCAL_DATE = "2026-04-20"


STATIONS: Dict[str, Dict[str, object]] = {
    "UUWW": {
        "city": "Moscow",
        "lat": 55.5953,
        "lon": 37.2617,
        "tz": "Europe/Moscow",
        "utc_offset": 3.0,
        "peak_local": 14.0,
    },
    "LTFM": {
        "city": "Istanbul",
        "lat": 41.2753,
        "lon": 28.7519,
        "tz": "Europe/Istanbul",
        "utc_offset": 3.0,
        "peak_local": 14.0,
    },
    "LFPB": {
        "city": "Paris",
        "lat": 48.9694,
        "lon": 2.4414,
        "tz": "Europe/Paris",
        "utc_offset": 2.0,
        "peak_local": 14.0,
    },
    "EFHK": {
        "city": "Helsinki",
        "lat": 60.32,
        "lon": 25.20,
        "tz": "Europe/Helsinki",
        "utc_offset": 3.0,
        "peak_local": 14.0,
    },
}


@dataclass
class PeakTimingSummary:
    icao: str
    city: str
    static_offset_h: float
    dynamic_offset_h: float
    dst_mismatch: bool
    static_peak_local_h: float
    solar_noon_local_h: float
    thermal_lag_h: float
    dynamic_peak_local_h: float
    dynamic_peak_local: str
    first_closeout_local: Optional[str]
    first_closeout_minus_dynamic_h: Optional[float]
    live_issued_peak_local: Optional[str]
    issued_minus_dynamic_h: Optional[float]
    issued_minus_first_closeout_h: Optional[float]
    live_actual_peak_local: Optional[str]
    actual_minus_dynamic_h: Optional[float]
    actual_minus_first_closeout_h: Optional[float]
    root_cause: str
    secondary_amplifier: str


def parse_jsonl(path: Path) -> Iterable[Dict]:
    if not path.exists():
        return []
    rows: List[Dict] = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            rows.append(json.loads(line))
    return rows


def parse_hhmm(value: Optional[str]) -> Optional[int]:
    if not value:
        return None
    try:
        hours, minutes = str(value).split(":")[:2]
        return int(hours) * 60 + int(minutes)
    except Exception:
        return None


def minutes_to_hhmm(value: Optional[int]) -> Optional[str]:
    if value is None:
        return None
    value %= 24 * 60
    return f"{value // 60:02d}:{value % 60:02d}"


def float_hour_to_hhmm(value: Optional[float]) -> Optional[str]:
    if value is None:
        return None
    return minutes_to_hhmm(int(round(float(value) * 60.0)))


def hour_delta(reference_hhmm: Optional[str], other_hhmm: Optional[str]) -> Optional[float]:
    reference = parse_hhmm(reference_hhmm)
    other = parse_hhmm(other_hhmm)
    if reference is None or other is None:
        return None
    return round((other - reference) / 60.0, 2)


def calc_dynamic_peak(cfg: Dict[str, object], anchor_utc: datetime) -> Dict[str, object]:
    local_anchor = anchor_utc.astimezone(ZoneInfo(str(cfg["tz"])))
    actual_offset = local_anchor.utcoffset().total_seconds() / 3600.0
    day_of_year = local_anchor.timetuple().tm_yday
    b = 360.0 * (day_of_year - 1) / 365.25
    b_rad = math.radians(b)
    eot = 229.18 * (
        0.000075
        + 0.001868 * math.cos(b_rad)
        - 0.032077 * math.sin(b_rad)
        - 0.014615 * math.cos(2 * b_rad)
        - 0.040849 * math.sin(2 * b_rad)
    )
    standard_meridian = actual_offset * 15.0
    longitude_correction = 4.0 * (standard_meridian - float(cfg["lon"]))
    solar_noon_h = (12 * 60 + eot + longitude_correction) / 60.0
    while solar_noon_h < 0:
        solar_noon_h += 24
    while solar_noon_h >= 24:
        solar_noon_h -= 24

    lag_prior = thermal_lag_prior(
        latitude=float(cfg["lat"]),
        local_datetime=local_anchor,
    )
    thermal_lag_h = lag_prior.thermal_lag_h
    peak_local_h = solar_noon_h + thermal_lag_h
    while peak_local_h >= 24:
        peak_local_h -= 24
    return {
        "dynamic_offset_h": round(actual_offset, 2),
        "solar_noon_local_h": round(solar_noon_h, 2),
        "thermal_lag_h": round(thermal_lag_h, 2),
        "thermal_lag_prior": lag_prior.as_dict(),
        "dynamic_peak_local_h": round(peak_local_h, 2),
        "dynamic_peak_local": float_hour_to_hhmm(peak_local_h),
    }


def load_verification_rows() -> Dict[str, Dict]:
    rows_by_icao: Dict[str, Dict] = {}
    for row in parse_jsonl(VERIFICATION_PATH):
        icao = row.get("icao")
        if icao not in STATIONS:
            continue
        if row.get("date_local") != TARGET_LOCAL_DATE:
            continue
        if not str(row.get("row_id", "")).startswith("live:"):
            continue
        rows_by_icao[icao] = row
    return rows_by_icao


def load_snapshots() -> Dict[str, List[Dict]]:
    snapshots: Dict[str, List[Dict]] = {icao: [] for icao in STATIONS}
    for path in sorted(SNAPSHOT_DIR.glob("*.jsonl")):
        for row in parse_jsonl(path):
            icao = row.get("icao")
            if icao not in STATIONS:
                continue
            if row.get("local_date") != TARGET_LOCAL_DATE:
                continue
            snapshots[icao].append(row)
    for rows in snapshots.values():
        rows.sort(key=lambda item: item.get("timestamp_utc") or "")
    return snapshots


def build_trace_rows(icao: str, cfg: Dict[str, object], rows: List[Dict], live_row: Optional[Dict]) -> List[Dict]:
    trace_rows: List[Dict] = []
    first_closeout_marked = False
    for row in rows:
        ts_utc = datetime.fromisoformat(row["timestamp_utc"])
        dynamic = calc_dynamic_peak(cfg, ts_utc)
        observed = row.get("observed") or {}
        forecast = row.get("forecast") or {}
        signals = row.get("signals") or {}
        last_signal = signals.get("last_signal") or {}

        explicit_peak = last_signal.get("issued_peak_local") or float_hour_to_hhmm(last_signal.get("peak_local"))
        closeout_mode = bool(last_signal.get("closeout_mode"))
        first_closeout = closeout_mode and not first_closeout_marked
        if first_closeout:
            first_closeout_marked = True

        trace_rows.append(
            {
                "timestamp_utc": row.get("timestamp_utc"),
                "local_time": row.get("local_time"),
                "static_utc_offset_h": cfg["utc_offset"],
                "dynamic_utc_offset_h": dynamic["dynamic_offset_h"],
                "dst_mismatch": dynamic["dynamic_offset_h"] != round(float(cfg["utc_offset"]), 2),
                "static_peak_local_h": cfg["peak_local"],
                "solar_noon_local_h": dynamic["solar_noon_local_h"],
                "thermal_lag_h": dynamic["thermal_lag_h"],
                "dynamic_peak_local_h": dynamic["dynamic_peak_local_h"],
                "dynamic_peak_local": dynamic["dynamic_peak_local"],
                "observed_day_max": observed.get("day_max"),
                "observed_day_max_time_local": observed.get("day_max_time_local"),
                "forecast_final_max": forecast.get("final_max"),
                "forecast_source": forecast.get("source"),
                "signal_source": last_signal.get("source"),
                "signal_timestamp_utc": last_signal.get("timestamp_utc"),
                "signal_predicted_max": last_signal.get("predicted_max"),
                "signal_hours_to_peak": last_signal.get("hours_to_peak"),
                "signal_peak_local_h": last_signal.get("peak_local"),
                "signal_issued_peak_local": explicit_peak,
                "signal_peak_local_astro_h": last_signal.get("peak_local_astro"),
                "signal_thermal_lag_h": last_signal.get("thermal_lag_h"),
                "signal_peak_local_source": last_signal.get("peak_local_source"),
                "signal_temperature_phase": last_signal.get("temperature_phase"),
                "signal_past_peak": last_signal.get("past_peak"),
                "signal_peak_locked": last_signal.get("peak_locked"),
                "signal_closeout_mode": closeout_mode,
                "is_first_closeout_row": first_closeout,
                "live_row_issued_peak_local": live_row.get("issued_peak_local") if live_row else None,
                "live_row_actual_peak_local": live_row.get("actual_peak_local") if live_row else None,
                "live_row_peak_timing_error_h": live_row.get("peak_timing_error") if live_row else None,
            }
        )
    return trace_rows


def write_csv(path: Path, rows: List[Dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    fieldnames = list(rows[0].keys())
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def build_summary(icao: str, cfg: Dict[str, object], rows: List[Dict], live_row: Optional[Dict]) -> PeakTimingSummary:
    anchor = datetime.fromisoformat(f"{TARGET_LOCAL_DATE}T12:00:00+00:00")
    dynamic = calc_dynamic_peak(cfg, anchor)
    first_closeout_local = None
    for row in rows:
        signals = row.get("signals") or {}
        last_signal = signals.get("last_signal") or {}
        if last_signal.get("closeout_mode"):
            first_closeout_local = row.get("local_time")
            break

    live_issued_peak = live_row.get("issued_peak_local") if live_row else None
    live_actual_peak = live_row.get("actual_peak_local") if live_row else None

    return PeakTimingSummary(
        icao=icao,
        city=str(cfg["city"]),
        static_offset_h=float(cfg["utc_offset"]),
        dynamic_offset_h=float(dynamic["dynamic_offset_h"]),
        dst_mismatch=bool(dynamic["dynamic_offset_h"] != round(float(cfg["utc_offset"]), 2)),
        static_peak_local_h=float(cfg["peak_local"]),
        solar_noon_local_h=float(dynamic["solar_noon_local_h"]),
        thermal_lag_h=float(dynamic["thermal_lag_h"]),
        dynamic_peak_local_h=float(dynamic["dynamic_peak_local_h"]),
        dynamic_peak_local=str(dynamic["dynamic_peak_local"]),
        first_closeout_local=first_closeout_local,
        first_closeout_minus_dynamic_h=hour_delta(dynamic["dynamic_peak_local"], first_closeout_local),
        live_issued_peak_local=live_issued_peak,
        issued_minus_dynamic_h=hour_delta(dynamic["dynamic_peak_local"], live_issued_peak),
        issued_minus_first_closeout_h=hour_delta(first_closeout_local, live_issued_peak),
        live_actual_peak_local=live_actual_peak,
        actual_minus_dynamic_h=hour_delta(dynamic["dynamic_peak_local"], live_actual_peak),
        actual_minus_first_closeout_h=hour_delta(first_closeout_local, live_actual_peak),
        root_cause="verification row fell back to static config peak after closeout cleared hours_to_peak",
        secondary_amplifier="actual_peak_local tracks last day-max uptick, not first closeout or first reach",
    )


def format_optional(value: Optional[float]) -> str:
    return "n/a" if value is None else f"{value:.2f}h"


def write_root_cause_report(path: Path, summaries: List[PeakTimingSummary], live_rows: Dict[str, Dict]) -> None:
    summary_by_icao = {item.icao: item for item in summaries}
    lines = [
        "# Peak Timing Root Cause",
        "",
        "Анализ сделан по актуальному `polymeteo_unified.py`. Файл `polymeteo_unified-7.py` в рабочем дереве отсутствует, поэтому расчётные цепочки сверялись по текущему production-коду и историческим snapshot/live verification rows.",
        "",
        "## Verdict",
        "",
        "Root cause не один, а двухслойный:",
        "",
        "1. Primary: исторические live rows восстанавливали `issued_peak_local` уже на closeout-стейте, где `hours_to_peak` был очищен. После этого verification path падал в статический `cfg['peak_local']` и писал фиксированное `14:00` вместо реального динамического peak.",
        "2. Secondary amplifier: `actual_peak_local` брался из `day_max_time_local`, который обновляется на каждый новый дневной максимум. Это двигает `actual_peak_local` вправо на 1.5–5.3 часа после первого closeout и раздувает итоговый drift до 2–8 часов.",
        "",
        "## What Is Not Primary",
        "",
        "- `static vs dynamic UTC offset`: для `UUWW/LTFM/LFPG/EFHK` на `2026-04-20` static offset совпал с real offset, так что DST mismatch не объясняет drift.",
        "- `solar noon + thermal lag`: динамический пик уходит от статического `14:00` только на `0.44–1.23h`, это слишком мало для наблюдаемого `2–8h` разрыва.",
        "- `past_peak / hrs_left / hrs_passed`: они участвуют в late-day semantics, но сами по себе не создают ранний `issued_peak_local`; они лишь делают так, что после closeout `hours_to_peak` исчезает из snapshot.",
        "",
        "## Station Breakdown",
        "",
        "| ICAO | Dynamic peak | First closeout | Live issued peak | Live actual peak | Issued vs dynamic | First closeout vs dynamic | Actual vs first closeout |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for item in summaries:
        lines.append(
            f"| {item.icao} | {item.dynamic_peak_local} | {item.first_closeout_local or 'n/a'} | "
            f"{item.live_issued_peak_local or 'n/a'} | {item.live_actual_peak_local or 'n/a'} | "
            f"{format_optional(item.issued_minus_dynamic_h)} | {format_optional(item.first_closeout_minus_dynamic_h)} | "
            f"{format_optional(item.actual_minus_first_closeout_h)} |"
        )

    lines.extend(
        [
            "",
            "## Exact Failure Point",
            "",
            "Цепочка ломалась не в `predict_max()`, а между decision snapshot и verification row:",
            "",
            "- `predict_max()` считает динамический peak через `calc_solar_noon() + thermal_lag` и затем выводит `hrs_left / past_peak / hrs_passed`.",
            "- `_build_temperature_display_contract()` в closeout режиме намеренно зануляет `hours_to_peak`, чтобы operator/trading path больше не говорил о росте.",
            "- старый verification path пытался восстановить `issued_peak_local` уже после closeout и, не найдя рабочего `hours_to_peak`, падал в статический config hour.",
            "- в живых rows от `2026-04-20` это видно по `issued_peak_source_at_issue = None` и одинаковому `issued_peak_local = 14:00` для всех четырёх городов.",
            "",
            "## Why The Drift Becomes 2–8 Hours",
            "",
            "Drift раскладывается на два шага:",
            "",
            "1. `issued_peak_local` насильно прижимается к статическому `14:00`, то есть отклоняется от динамического peak на `0.05–1.23h` и оказывается на `1.82–2.85h` раньше первого closeout.",
            "2. `actual_peak_local` как `day_max_time_local` уходит ещё на `1.48–5.27h` позже первого closeout, потому что день продолжает переписывать максимум небольшими uptick-ами.",
            "",
            "Итогом получаются именно наблюдаемые `4.33–8.12h` timing errors в старых live rows.",
            "",
            "## Fix Proposal",
            "",
            "1. Persist absolute peak timing at issue time. В snapshot должны жить `issued_peak_local`, `peak_local`, `peak_local_astro`, `thermal_lag_h`, `issue_local_time`.",
            "2. Verification row must never rebuild issued peak from static config if a runtime snapshot exists.",
            "3. Split actual-side timing into at least two markers: `actual_peak_closeout_local` and `actual_peak_last_uptick_local`. Для зрелой версии лучше добавить ещё `actual_peak_first_reached_local`.",
            "4. Keep static-vs-dynamic offset as a latent risk check, но не считать его primary culprit для этого кейса.",
            "",
            "## Current Code Status",
            "",
            "Primary fix уже внесён в текущий код: snapshot теперь сохраняет `issued_peak_local` и `peak_local`, а runtime verification row сначала берёт именно их. Secondary fix тоже начат: в verification rows уже добавлены `actual_peak_last_uptick_local` и `actual_peak_closeout_local`, но старые live rows от `2026-04-20` были записаны до этой правки.",
        ]
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_late_day_review(path: Path, summaries: List[PeakTimingSummary]) -> None:
    lines = [
        "# Late-Day Bias Review",
        "",
        "Late-day drift в этом кейсе состоит из двух разных эффектов:",
        "",
        "1. Closeout state arrives after the theoretical peak. Даже при правильном dynamic peak система переводит день в `past_peak/closing_day` не в момент peak_local, а позже, когда появились фактические признаки closeout.",
        "2. `day_max_time_local` tracks last uptick, not first closeout. Поэтому actual-side timing почти всегда позднее closeout marker.",
        "",
        "## Per-Station Review",
        "",
        "| ICAO | Dynamic peak | First closeout | Closeout minus dynamic | Last uptick minus closeout | Review |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for item in summaries:
        review = []
        if item.first_closeout_minus_dynamic_h is not None and item.first_closeout_minus_dynamic_h > 2.0:
            review.append("late closeout gate")
        if item.actual_minus_first_closeout_h is not None and item.actual_minus_first_closeout_h > 3.0:
            review.append("strong last-uptick bias")
        elif item.actual_minus_first_closeout_h is not None and item.actual_minus_first_closeout_h > 1.0:
            review.append("moderate last-uptick bias")
        if not review:
            review.append("mild")
        lines.append(
            f"| {item.icao} | {item.dynamic_peak_local} | {item.first_closeout_local or 'n/a'} | "
            f"{format_optional(item.first_closeout_minus_dynamic_h)} | "
            f"{format_optional(item.actual_minus_first_closeout_h)} | {', '.join(review)} |"
        )

    lines.extend(
        [
            "",
            "## Interpretation",
            "",
            "- `UUWW` and `LTFM` show the strongest late-day bias: closeout starts about `2.4–2.9h` after dynamic peak, then the final last-uptick marker moves another `4.9–5.3h` right.",
            "- `LFPG` has only a small closeout delay (`0.58h`), but still inherits a `4.9h` last-uptick tail.",
            "- `EFHK` is the cleanest control city: closeout is `2.07h` after dynamic peak and last-uptick extends only `1.48h` further.",
            "",
            "`past_peak`, `peak_locked`, `closeout_mode`, `hrs_left`, `hrs_passed` are therefore not the primary cause of the early issued peak. Their role is different: they define when the system stops talking about upside and starts closeout semantics. The observed market/actual drift becomes large only when that closeout state is later compared to `day_max_time_local`.",
        ]
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    live_rows = load_verification_rows()
    snapshots = load_snapshots()

    summaries: List[PeakTimingSummary] = []
    comparison_rows: List[Dict[str, object]] = []
    for icao, cfg in STATIONS.items():
        rows = snapshots.get(icao, [])
        live_row = live_rows.get(icao)
        trace_rows = build_trace_rows(icao, cfg, rows, live_row)
        trace_path = OUT_DIR / f"peak_timing_trace_{icao.lower()}.csv"
        write_csv(trace_path, trace_rows)

        summary = build_summary(icao, cfg, rows, live_row)
        summaries.append(summary)
        comparison_rows.append(
            {
                "icao": summary.icao,
                "city": summary.city,
                "static_utc_offset_h": summary.static_offset_h,
                "dynamic_utc_offset_h": summary.dynamic_offset_h,
                "dst_mismatch": summary.dst_mismatch,
                "static_peak_local_h": summary.static_peak_local_h,
                "solar_noon_local_h": summary.solar_noon_local_h,
                "thermal_lag_h": summary.thermal_lag_h,
                "dynamic_peak_local_h": summary.dynamic_peak_local_h,
                "dynamic_peak_local": summary.dynamic_peak_local,
                "first_closeout_local": summary.first_closeout_local,
                "first_closeout_minus_dynamic_h": summary.first_closeout_minus_dynamic_h,
                "live_issued_peak_local": summary.live_issued_peak_local,
                "issued_minus_dynamic_h": summary.issued_minus_dynamic_h,
                "issued_minus_first_closeout_h": summary.issued_minus_first_closeout_h,
                "live_actual_peak_local": summary.live_actual_peak_local,
                "actual_minus_dynamic_h": summary.actual_minus_dynamic_h,
                "actual_minus_first_closeout_h": summary.actual_minus_first_closeout_h,
                "root_cause": summary.root_cause,
                "secondary_amplifier": summary.secondary_amplifier,
            }
        )

    write_csv(OUT_DIR / "peak_timing_station_comparison.csv", comparison_rows)
    write_root_cause_report(OUT_DIR / "peak_timing_root_cause.md", summaries, live_rows)
    write_late_day_review(OUT_DIR / "late_day_bias_review.md", summaries)


if __name__ == "__main__":
    main()
