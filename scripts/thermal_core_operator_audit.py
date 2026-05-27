#!/usr/bin/env python3
from __future__ import annotations

"""Build a physics-first operator audit for May 20 weather markets.

The goal is deliberately simple: read the day through the thermal core
(temperature, warming speed, time-to-peak, and source/weather quality) before
looking at market behaviour.  This script is report-only and never touches
live flags or order placement.
"""

import csv
import json
import math
import statistics
import sys
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.time_oracle import ICAO_TIMEZONES  # noqa: E402


TARGET_DATE = "2026-05-20"
EXCLUDED_ICAOS = {"LFPB", "LFPG", "LEMD", "EFHK", "LIMC", "EPWA", "UUWW"}

FEATURE_LOG = ROOT / "data" / "dry_run_feature_log.jsonl"
DAY_STATE = ROOT / "data" / "day_state.json"
OUT_DIR = ROOT / "reports" / "analysis"
OUT_CSV = OUT_DIR / f"thermal_core_operator_audit_{TARGET_DATE}.csv"
OUT_MD = OUT_DIR / f"thermal_core_operator_audit_{TARGET_DATE}.md"
OUT_SVG = OUT_DIR / f"thermal_core_operator_audit_{TARGET_DATE}.svg"


def _safe_float(value: Any) -> float | None:
    try:
        if value in (None, "", "—"):
            return None
        result = float(value)
    except Exception:
        return None
    return result if math.isfinite(result) else None


def _parse_utc(value: str | None) -> datetime | None:
    if not value:
        return None
    text = str(value).replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(text)
    except Exception:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _local_dt(icao: str, dt: datetime) -> datetime:
    tz_name = ICAO_TIMEZONES.get(icao, "UTC")
    try:
        return dt.astimezone(ZoneInfo(tz_name))
    except Exception:
        return dt


def _c_to_f(value: float | None) -> float | None:
    return None if value is None else value * 9.0 / 5.0 + 32.0


def _market_unit(icao: str, strike_values: Iterable[float]) -> str:
    strikes = [v for v in strike_values if v is not None]
    if icao.startswith("K"):
        return "F"
    if strikes and max(strikes) >= 45:
        return "F"
    return "C"


def _bucket(value: float | None) -> int | None:
    if value is None:
        return None
    return int(math.floor(value + 0.5))


def _load_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


@dataclass
class TempPoint:
    utc: datetime
    local: datetime
    current_c: float
    day_max_c: float | None


def load_feature_rows() -> dict[str, list[dict[str, Any]]]:
    by_city: dict[str, list[dict[str, Any]]] = defaultdict(list)
    with FEATURE_LOG.open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except Exception:
                continue
            if row.get("target_local_date") != TARGET_DATE:
                continue
            icao = str(row.get("icao") or "").upper()
            if not icao or icao in EXCLUDED_ICAOS:
                continue
            by_city[icao].append(row)
    return by_city


def unique_temp_points(icao: str, rows: list[dict[str, Any]]) -> list[TempPoint]:
    by_minute: dict[str, TempPoint] = {}
    for row in rows:
        dt = _parse_utc(row.get("timestamp_utc") or row.get("generated_at_utc"))
        temp = _safe_float(row.get("current_temp_c"))
        if dt is None or temp is None:
            continue
        key = dt.replace(second=0, microsecond=0).isoformat()
        day_max = _safe_float(row.get("day_max_c"))
        point = TempPoint(dt, _local_dt(icao, dt), temp, day_max)
        old = by_minute.get(key)
        if old is None or (point.day_max_c or -999) >= (old.day_max_c or -999):
            by_minute[key] = point
    return sorted(by_minute.values(), key=lambda p: p.utc)


def max_warm_rate(points: list[TempPoint], min_minutes: int, max_minutes: int) -> float | None:
    best: float | None = None
    for i, later in enumerate(points):
        for earlier in points[:i]:
            minutes = (later.utc - earlier.utc).total_seconds() / 60.0
            if minutes < min_minutes or minutes > max_minutes:
                continue
            delta = later.current_c - earlier.current_c
            rate = delta / (minutes / 60.0)
            if best is None or rate > best:
                best = rate
    return best


def first_peak_time(points: list[TempPoint], final_max: float | None) -> datetime | None:
    if final_max is None:
        return None
    for point in points:
        if point.day_max_c is not None and point.day_max_c >= final_max - 0.05:
            return point.local
    return None


def stall_after_peak_hours(points: list[TempPoint], final_max: float | None, peak: datetime | None) -> float | None:
    if final_max is None or peak is None:
        return None
    after = [p for p in points if p.local >= peak and p.day_max_c is not None and p.day_max_c >= final_max - 0.05]
    if len(after) < 2:
        return None
    return (after[-1].utc - after[0].utc).total_seconds() / 3600.0


def latest_by_time(rows: list[dict[str, Any]]) -> dict[str, Any]:
    def key(row: dict[str, Any]) -> str:
        return str(row.get("timestamp_utc") or row.get("generated_at_utc") or "")

    return sorted(rows, key=key)[-1]


def choose_market_opportunity(
    icao: str,
    rows: list[dict[str, Any]],
    *,
    actual_bucket: int | None,
    thermal_trace_ok: bool,
    source_blocked: bool,
) -> tuple[str, float | None, float | None, str]:
    """Return opportunity class, strike, price, and timestamp.

    Prices are YES probabilities.  For NO, high YES probability means cheap NO.
    """

    if source_blocked:
        return "source_conflict_shadow_only", None, None, ""
    if not thermal_trace_ok:
        return "insufficient_thermal_trace_shadow_only", None, None, ""
    if actual_bucket is None:
        return "needs_closeout", None, None, ""

    best_no: tuple[float, float, str] | None = None  # yes_prob, strike, timestamp
    best_yes: tuple[float, float, str] | None = None  # cheapness, strike, timestamp

    for row in rows:
        strike = _safe_float(row.get("strike_c"))
        yes = _safe_float(row.get("market_prob"))
        dt = _parse_utc(row.get("timestamp_utc") or row.get("generated_at_utc"))
        if dt is None:
            continue
        local = _local_dt(icao, dt)
        if local.date().isoformat() != TARGET_DATE:
            continue
        local_hour = local.hour + local.minute / 60.0
        if local_hour < 6.0 or local_hour > 17.5:
            continue
        if strike is None or yes is None:
            continue
        if yes > 1.0:
            yes /= 100.0
        if not (0.005 <= yes <= 0.985):
            continue
        ts = str(row.get("timestamp_utc") or row.get("generated_at_utc") or "")
        strike_bucket = int(round(strike))
        if strike_bucket == actual_bucket:
            cheapness = 1.0 - yes
            if cheapness >= 0.25 and (best_yes is None or cheapness > best_yes[0]):
                best_yes = (cheapness, strike, ts)
        else:
            if yes >= 0.30 and (best_no is None or yes > best_no[0]):
                best_no = (yes, strike, ts)

    if best_no and (not best_yes or best_no[0] >= best_yes[0]):
        return "missed_NO_overpriced_wrong_bucket", best_no[1], best_no[0], best_no[2]
    if best_yes:
        return "missed_YES_confirmed_bucket_lag", best_yes[1], 1.0 - best_yes[0], best_yes[2]
    return "no_clear_market_miss", None, None, ""


def condition_line(icao: str, state: dict[str, Any], latest: dict[str, Any]) -> tuple[str, str]:
    s = state.get(icao) if isinstance(state.get(icao), dict) else {}
    metar = s.get("last_good_metar") if isinstance(s, dict) else {}
    qc = s.get("last_source_qc_info") if isinstance(s, dict) else {}
    truth = str(latest.get("temperature_truth_status") or "")
    if not isinstance(metar, dict):
        metar = {}
    if not isinstance(qc, dict):
        qc = {}
    date_note = ""
    if s.get("date") and s.get("date") != TARGET_DATE:
        date_note = f"runtime date {s.get('date')}; "
    cloud = metar.get("cloud_cover_category") or "n/a"
    wind = metar.get("wind_kt")
    wx = metar.get("weather_description_ru") or ""
    flags = qc.get("source_conflict_flags") or []
    if isinstance(flags, list):
        flags_text = ",".join(str(x) for x in flags[:3])
    else:
        flags_text = str(flags or "")
    quality = qc.get("source_quality_grade") or "n/a"
    condition = f"{date_note}{cloud}, wind {wind if wind is not None else 'n/a'}kt, {wx}".strip(", ")
    risk = f"{truth}; Q={quality}; {flags_text}".strip("; ")
    return condition, risk


def classify_thermal(
    *,
    points_count: int,
    final_c: float | None,
    model_c: float | None,
    peak_hour: float | None,
    rate60: float | None,
    stall_h: float | None,
    source_risk: str,
) -> tuple[str, str]:
    flags: list[str] = []
    if points_count < 3:
        return "insufficient_thermal_trace", "not enough current-temperature points"
    if source_risk and ("source_divergence" in source_risk or "source_mismatch" in source_risk):
        flags.append("source_conflict")
    if model_c is not None and final_c is not None:
        err = final_c - model_c
        if err >= 2.0:
            flags.append("model_too_cold")
        elif err <= -2.0:
            flags.append("model_too_hot")
    if peak_hour is not None:
        if peak_hour < 11.5:
            flags.append("early_peak")
        elif peak_hour > 16.0:
            flags.append("late_peak")
    if rate60 is not None:
        if rate60 >= 3.0:
            flags.append("fast_warm")
        elif rate60 <= 0.4:
            flags.append("slow_warm")
    if stall_h is not None and stall_h >= 1.5:
        flags.append("post_peak_stall")
    if not flags:
        return "normal_day", "physics coherent"
    return "+".join(flags), "; ".join(flags)


def build_rows() -> list[dict[str, Any]]:
    feature_rows = load_feature_rows()
    day_state = _load_json(DAY_STATE)
    out: list[dict[str, Any]] = []

    for icao, rows in sorted(feature_rows.items()):
        points = unique_temp_points(icao, rows)
        latest = latest_by_time(rows)
        city = str(latest.get("city") or icao)
        strikes = [_safe_float(r.get("strike_c")) for r in rows]
        unit = _market_unit(icao, (s for s in strikes if s is not None))
        day_max_values = [v for v in (_safe_float(r.get("day_max_c")) for r in rows) if v is not None]
        final_c = max(day_max_values) if day_max_values else None
        if final_c is None and points:
            final_c = max(p.current_c for p in points)
        final_market = _c_to_f(final_c) if unit == "F" else final_c
        actual_bucket = _bucket(final_market)

        peak = first_peak_time(points, final_c)
        peak_hour = peak.hour + peak.minute / 60 if peak else None
        rate30 = max_warm_rate(points, 20, 45)
        rate60 = max_warm_rate(points, 45, 90)
        rate120 = max_warm_rate(points, 90, 150)
        stall_h = stall_after_peak_hours(points, final_c, peak)

        model_c = _safe_float(latest.get("model_max_avg_c") or latest.get("forecast_max_c"))
        model_error = None if final_c is None or model_c is None else final_c - model_c
        condition, source_risk = condition_line(icao, day_state, latest)
        thermal_class, thermal_note = classify_thermal(
            points_count=len(points),
            final_c=final_c,
            model_c=model_c,
            peak_hour=peak_hour,
            rate60=rate60,
            stall_h=stall_h,
            source_risk=source_risk,
        )
        source_blocked = "source_conflict" in thermal_class or "source_divergence" in source_risk
        opp_class, opp_strike, opp_yes_price, opp_time = choose_market_opportunity(
            icao,
            rows,
            actual_bucket=actual_bucket,
            thermal_trace_ok=len(points) >= 3,
            source_blocked=source_blocked,
        )

        if unit == "F" and any(s is not None and s >= 45 for s in strikes):
            unit_note = "US/F contract: market bucket in F, thermal core in C"
        else:
            unit_note = "C contract"

        out.append(
            {
                "icao": icao,
                "city": city,
                "unit": unit,
                "unit_note": unit_note,
                "points": len(points),
                "first_local": points[0].local.strftime("%H:%M") if points else "",
                "last_local": points[-1].local.strftime("%H:%M") if points else "",
                "first_temp_c": round(points[0].current_c, 2) if points else "",
                "last_temp_c": round(points[-1].current_c, 2) if points else "",
                "final_max_c": round(final_c, 2) if final_c is not None else "",
                "actual_market_bucket": actual_bucket if actual_bucket is not None else "",
                "peak_local": peak.strftime("%H:%M") if peak else "",
                "peak_hour": round(peak_hour, 2) if peak_hour is not None else "",
                "max_warm_rate_30m_c_h": round(rate30, 2) if rate30 is not None else "",
                "max_warm_rate_60m_c_h": round(rate60, 2) if rate60 is not None else "",
                "max_warm_rate_120m_c_h": round(rate120, 2) if rate120 is not None else "",
                "post_peak_stall_h": round(stall_h, 2) if stall_h is not None else "",
                "model_max_c": round(model_c, 2) if model_c is not None else "",
                "model_error_c": round(model_error, 2) if model_error is not None else "",
                "thermal_class": thermal_class,
                "thermal_note": thermal_note,
                "condition": condition,
                "source_risk": source_risk,
                "opportunity_class": opp_class,
                "opportunity_strike": opp_strike if opp_strike is not None else "",
                "opportunity_yes_price": round(opp_yes_price, 4) if opp_yes_price is not None else "",
                "opportunity_time_utc": opp_time,
            }
        )
    return out


def write_csv(rows: list[dict[str, Any]]) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    fields = list(rows[0].keys()) if rows else []
    with OUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def esc(text: Any) -> str:
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def write_svg(rows: list[dict[str, Any]]) -> None:
    width, height = 1260, 760
    left, right, top, bottom = 90, 40, 70, 110
    plot_w = width - left - right
    plot_h = height - top - bottom
    peak_values = [_safe_float(r.get("peak_hour")) for r in rows]
    rate_values = [_safe_float(r.get("max_warm_rate_60m_c_h")) for r in rows]
    max_rate = max([v for v in rate_values if v is not None] or [3.0])
    max_rate = max(3.0, min(8.0, max_rate + 0.5))

    def x(peak: float | None) -> float:
        value = 14.0 if peak is None else max(8.0, min(18.0, peak))
        return left + (value - 8.0) / 10.0 * plot_w

    def y(rate: float | None) -> float:
        value = 0.0 if rate is None else max(0.0, min(max_rate, rate))
        return top + plot_h - value / max_rate * plot_h

    def color(row: dict[str, Any]) -> str:
        opp = str(row.get("opportunity_class") or "")
        thermal = str(row.get("thermal_class") or "")
        risk = str(row.get("source_risk") or "")
        if "source_conflict" in thermal or "source_divergence" in risk:
            return "#ef4444"
        if "NO" in opp:
            return "#f59e0b"
        if "YES" in opp:
            return "#22c55e"
        return "#60a5fa"

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#101820"/>',
        '<text x="42" y="38" fill="#f8fafc" font-family="Arial" font-size="24" font-weight="700">Thermal Core Audit — May 20, 2026</text>',
        '<text x="42" y="62" fill="#94a3b8" font-family="Arial" font-size="14">x = local peak time, y = max 60m warming speed; color = missed edge / source risk</text>',
    ]
    for h in range(8, 19, 2):
        xx = x(float(h))
        lines.append(f'<line x1="{xx:.1f}" y1="{top}" x2="{xx:.1f}" y2="{height-bottom}" stroke="#253447" stroke-width="1"/>')
        lines.append(f'<text x="{xx-13:.1f}" y="{height-bottom+28}" fill="#94a3b8" font-family="Arial" font-size="13">{h}:00</text>')
    for r in range(0, int(math.ceil(max_rate)) + 1):
        yy = y(float(r))
        lines.append(f'<line x1="{left}" y1="{yy:.1f}" x2="{width-right}" y2="{yy:.1f}" stroke="#253447" stroke-width="1"/>')
        lines.append(f'<text x="28" y="{yy+4:.1f}" fill="#94a3b8" font-family="Arial" font-size="13">{r}°C/h</text>')
    lines.append(f'<line x1="{left}" y1="{height-bottom}" x2="{width-right}" y2="{height-bottom}" stroke="#64748b" stroke-width="2"/>')
    lines.append(f'<line x1="{left}" y1="{top}" x2="{left}" y2="{height-bottom}" stroke="#64748b" stroke-width="2"/>')

    for row in rows:
        peak = _safe_float(row.get("peak_hour"))
        rate = _safe_float(row.get("max_warm_rate_60m_c_h"))
        xx, yy = x(peak), y(rate)
        opp = str(row.get("opportunity_class") or "")
        radius = 7
        if "missed" in opp:
            radius = 11
        if "source_conflict" in str(row.get("thermal_class")):
            radius = 10
        lines.append(f'<circle cx="{xx:.1f}" cy="{yy:.1f}" r="{radius}" fill="{color(row)}" opacity="0.88"/>')
        label = esc(str(row.get("icao") or ""))
        lines.append(f'<text x="{xx+10:.1f}" y="{yy-8:.1f}" fill="#e2e8f0" font-family="Arial" font-size="12">{label}</text>')

    legend = [
        ("#f59e0b", "missed NO / overpriced wrong bucket"),
        ("#22c55e", "missed YES / confirmed-bucket lag"),
        ("#ef4444", "source/model inconsistency"),
        ("#60a5fa", "no clear market miss"),
    ]
    lx, ly = 760, 26
    for i, (c, text) in enumerate(legend):
        yy = ly + i * 22
        lines.append(f'<circle cx="{lx}" cy="{yy}" r="6" fill="{c}"/>')
        lines.append(f'<text x="{lx+14}" y="{yy+5}" fill="#cbd5e1" font-family="Arial" font-size="13">{esc(text)}</text>')
    lines.append("</svg>")
    OUT_SVG.write_text("\n".join(lines), encoding="utf-8")


def _fmt(value: Any) -> str:
    if value in (None, ""):
        return "—"
    return str(value)


def write_md(rows: list[dict[str, Any]]) -> None:
    opportunity_rows = [r for r in rows if str(r["opportunity_class"]).startswith("missed")]
    source_rows = [r for r in rows if "source_conflict" in str(r["thermal_class"]) or "source_divergence" in str(r["source_risk"])]
    fast_rows = [r for r in rows if (_safe_float(r.get("max_warm_rate_60m_c_h")) or 0.0) >= 3.0]

    lines = [
        f"# Thermal Core Operator Audit — {TARGET_DATE}",
        "",
        "Scope: all tracked cities except already dissected Paris, Madrid, Helsinki, Milan, Warsaw, and Moscow.",
        "This is report-only: no orders, no live flags, no kill-switch changes.",
        "",
        f"![Thermal core graph]({OUT_SVG.name})",
        "",
        "## Вывод",
        "",
        "- Да, часть edge лежит прямо в ядре прогрева: скорость, время до пика, факт погоды и момент плато.",
        "- Самая большая системная несостыковка: для US рынков bucket в Fahrenheit, а физика в Celsius. Это нельзя смешивать в одном поле без явного `unit`.",
        "- Второй провал: мы часто видели правильный post-peak/confirmed сценарий, но блокировали его как `WU open day` или `source divergence`, не отправляя в отдельный shadow-класс `thermal_core_candidate`.",
        "- Не надо расширять live вслепую. Надо копить и ранжировать эти thermal-core кейсы: `confirmed_bucket_lag`, `post_peak_upper_NO`, `fast_warm_breakout`, `source_conflict_do_not_trade`.",
        "",
        "## Где похожи упущенные возможности",
        "",
    ]
    if not opportunity_rows:
        lines.append("- Явных market-miss строк по локальному feature log не найдено.")
    for row in sorted(opportunity_rows, key=lambda r: str(r["opportunity_class"])):
        price = _fmt(row["opportunity_yes_price"])
        strike = _fmt(row["opportunity_strike"])
        lines.append(
            f"- `{row['icao']}` {row['city']}: `{row['opportunity_class']}` на bucket `{strike}{row['unit']}`; "
            f"YES≈`{price}` at `{_fmt(row['opportunity_time_utc'])}`. "
            f"Физика: final `{row['final_max_c']}C`, peak `{_fmt(row['peak_local'])}`, "
            f"60m warm `{_fmt(row['max_warm_rate_60m_c_h'])}C/h`, class `{row['thermal_class']}`."
        )

    lines.extend(["", "## Нелогичности / нельзя в live без ремонта", ""])
    if not source_rows:
        lines.append("- Критичных source-conflict строк среди оставшихся городов не найдено.")
    for row in source_rows:
        lines.append(
            f"- `{row['icao']}` {row['city']}: `{row['thermal_class']}`; source `{row['source_risk']}`; "
            f"weather `{row['condition']}`."
        )

    lines.extend(["", "## Быстрый прогрев", ""])
    if not fast_rows:
        lines.append("- Быстрых 60m-прогревов >=3C/h по оставшимся городам нет.")
    for row in sorted(fast_rows, key=lambda r: float(r["max_warm_rate_60m_c_h"]), reverse=True):
        lines.append(
            f"- `{row['icao']}` {row['city']}: max 60m warm `{row['max_warm_rate_60m_c_h']}C/h`, "
            f"peak `{_fmt(row['peak_local'])}`, final `{row['final_max_c']}C`, class `{row['thermal_class']}`."
        )

    lines.extend(["", "## City Matrix", ""])
    lines.append(
        "| City | Final | Bucket | Peak | 60m warm | Model err | Weather/source | Opportunity |"
    )
    lines.append("|---|---:|---:|---:|---:|---:|---|---|")
    for row in rows:
        lines.append(
            f"| `{row['icao']}` {row['city']} | {row['final_max_c']}C | {row['actual_market_bucket']}{row['unit']} | "
            f"{_fmt(row['peak_local'])} | {_fmt(row['max_warm_rate_60m_c_h'])} | {_fmt(row['model_error_c'])} | "
            f"{esc(row['thermal_class'])} / {esc(row['source_risk'])} | {esc(row['opportunity_class'])} |"
        )

    lines.extend(
        [
            "",
            "## Что навести в системе",
            "",
            "1. Ввести `thermal_core_snapshot` каждый цикл: current, slope 30/60/120, minutes_to_peak, post_peak_stall, weather brakes, expected_remaining_gain.",
            "2. Все market rows хранить с явным `market_unit` и `actual_market_bucket`; поле `strike_c` больше не должно использоваться как универсальная правда.",
            "3. Даже если live blocked, писать `thermal_core_candidate` в shadow firehose с классом причины: `post_peak_upper_NO`, `confirmed_bucket_lag`, `fast_warm_breakout`, `source_conflict_block`.",
            "4. Good trade detector должен сначала спрашивать thermal core: физика дня за сделку или против неё, и только потом смотреть price/edge/liquidity.",
        ]
    )
    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    rows = build_rows()
    write_csv(rows)
    write_svg(rows)
    write_md(rows)
    print(f"rows={len(rows)}")
    print(f"csv={OUT_CSV}")
    print(f"svg={OUT_SVG}")
    print(f"md={OUT_MD}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
