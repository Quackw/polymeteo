from __future__ import annotations

# ARCH_TAG: canonical-analysis
# ARCH_ROLE: nightly multi-city lead-lag study for weather-vs-market edge windows.

import csv
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from statistics import median
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from analysis.project_market_repricing import DayAnalysis, analyze_local_day, load_backtest_rows, market_state_from_row, safe_float
from trading.project_trading import contract_anchor_temperature


def _direction_from_delta(delta: Optional[float]) -> Optional[str]:
    if delta is None or abs(delta) < 1e-9:
        return None
    return "higher" if delta > 0 else "lower"


def _minutes_between(start, end) -> Optional[float]:
    if start is None or end is None:
        return None
    return (end - start).total_seconds() / 60.0


@dataclass
class EdgeTimelineRow:
    icao: str
    local_date: str
    scenario_tags: Tuple[str, ...]
    leadlag_verdict: str
    first_signal_aligned_at_utc: Optional[str]
    first_market_aligned_at_utc: Optional[str]
    fact_obvious_at_utc: Optional[str]
    lead_minutes_market_minus_signal: Optional[float]
    first_forecast_change_at_utc: Optional[str]
    first_obs_change_at_utc: Optional[str]
    first_market_move_at_utc: Optional[str]
    settlement_proxy_temp: Optional[float]
    open_forecast_max: Optional[float]
    close_forecast_max: Optional[float]
    open_market_implied_temp: Optional[float]
    close_market_implied_temp: Optional[float]
    monetizable_window: str
    notes: str


def _extract_signal_market_windows(
    icao: str,
    local_date: str,
    rows: Sequence[Dict],
) -> List[Dict[str, object]]:
    windows: List[Dict[str, object]] = []
    sorted_rows = sorted(rows, key=lambda item: item.get("timestamp_utc") or "")
    prev_forecast_max = None
    prev_metar_temp = None
    prev_market_implied = None
    prev_market_favorite_anchor = None

    signal_events: List[Dict[str, object]] = []
    market_events: List[Dict[str, object]] = []

    for row in sorted_rows:
        ts = row.get("timestamp_utc")
        local_time = row.get("local_time")
        forecast = row.get("forecast") or {}
        metar = row.get("metar") or {}
        market_state = market_state_from_row(row)

        forecast_max = safe_float(forecast.get("final_max"))
        metar_temp = safe_float(metar.get("temp"))
        market_implied = safe_float(market_state.get("implied_temp"))
        favorite_anchor = safe_float(market_state.get("favorite_anchor"))

        if prev_forecast_max is not None and forecast_max is not None:
            delta = forecast_max - prev_forecast_max
            if abs(delta) >= 0.75:
                signal_events.append(
                    {
                        "timestamp_utc": ts,
                        "local_time": local_time,
                        "signal_type": "forecast_delta",
                        "direction": _direction_from_delta(delta),
                        "delta_c": round(delta, 2),
                    }
                )
        if prev_metar_temp is not None and metar_temp is not None:
            delta = metar_temp - prev_metar_temp
            if abs(delta) >= 1.0:
                signal_events.append(
                    {
                        "timestamp_utc": ts,
                        "local_time": local_time,
                        "signal_type": "obs_delta",
                        "direction": _direction_from_delta(delta),
                        "delta_c": round(delta, 2),
                    }
                )

        market_delta = None
        market_direction = None
        if prev_market_implied is not None and market_implied is not None and abs(market_implied - prev_market_implied) >= 0.75:
            market_delta = market_implied - prev_market_implied
            market_direction = _direction_from_delta(market_delta)
        elif (
            prev_market_favorite_anchor is not None
            and favorite_anchor is not None
            and abs(favorite_anchor - prev_market_favorite_anchor) >= 1.0
        ):
            market_delta = favorite_anchor - prev_market_favorite_anchor
            market_direction = _direction_from_delta(market_delta)

        if market_delta is not None and market_direction is not None:
            market_events.append(
                {
                    "timestamp_utc": ts,
                    "local_time": local_time,
                    "direction": market_direction,
                    "delta_c": round(market_delta, 2),
                    "favorite_label": market_state.get("favorite_label"),
                }
            )

        prev_forecast_max = forecast_max
        prev_metar_temp = metar_temp
        prev_market_implied = market_implied
        prev_market_favorite_anchor = favorite_anchor

    for signal in signal_events:
        signal_ts = signal["timestamp_utc"]
        signal_dt = None
        from analysis.project_market_repricing import parse_utc  # local import to avoid cycle in type checker

        signal_dt = parse_utc(signal_ts)  # type: ignore[arg-type]
        if signal_dt is None:
            continue
        for market in market_events:
            market_dt = parse_utc(market["timestamp_utc"])  # type: ignore[arg-type]
            if market_dt is None or market_dt < signal_dt:
                continue
            lag_min = _minutes_between(signal_dt, market_dt)
            if lag_min is None or lag_min > 60:
                break
            if signal.get("direction") != market.get("direction"):
                continue
            windows.append(
                {
                    "icao": icao,
                    "local_date": local_date,
                    "signal_type": signal["signal_type"],
                    "signal_timestamp_utc": signal["timestamp_utc"],
                    "signal_local_time": signal["local_time"],
                    "signal_direction": signal["direction"],
                    "signal_delta_c": signal["delta_c"],
                    "market_timestamp_utc": market["timestamp_utc"],
                    "market_local_time": market["local_time"],
                    "market_direction": market["direction"],
                    "market_delta_c": market["delta_c"],
                    "lag_minutes": round(lag_min, 1),
                    "five_minute_window": lag_min <= 5.0,
                    "favorite_label_after_move": market["favorite_label"],
                }
            )
            break

    return windows


def _monetizable_window_label(
    analysis: DayAnalysis,
    shortest_signal_lag: Optional[float],
) -> str:
    if analysis.leadlag_verdict == "signal-led move":
        if shortest_signal_lag is not None and shortest_signal_lag <= 5.0:
            return "micro_window_only"
        if shortest_signal_lag is not None and shortest_signal_lag <= 15.0:
            return "tight_window"
        return "open_window"
    if analysis.leadlag_verdict == "simultaneous move":
        return "too_tight"
    if analysis.leadlag_verdict in {"market-led move", "late signal"}:
        return "market_faster"
    return "no_trade"


def build_market_edge_study_outputs(
    repo_root: Path,
    start_date: str = "2026-04-14",
    end_date: str = "2026-04-21",
) -> Dict[str, Path]:
    report_dir = repo_root / "reports" / "analysis"
    report_dir.mkdir(parents=True, exist_ok=True)

    reliability_path = report_dir / "source_city_reliability.csv"
    icaos: List[str] = []
    with reliability_path.open(encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            icaos.append(row["icao"])

    timeline_rows: List[EdgeTimelineRow] = []
    all_windows: List[Dict[str, object]] = []
    regime_rows: List[Dict[str, object]] = []

    for icao in icaos:
        grouped = load_backtest_rows(repo_root / "data" / "backtest_snapshots", icao)
        per_city_analyses: List[DayAnalysis] = []
        per_city_windows: List[Dict[str, object]] = []
        for local_date in sorted(day for day in grouped if start_date <= day <= end_date):
            analysis, _ = analyze_local_day(icao, local_date, grouped[local_date])
            windows = _extract_signal_market_windows(icao, local_date, grouped[local_date])
            all_windows.extend(windows)
            per_city_windows.extend(windows)
            per_city_analyses.append(analysis)
            signal_windows = [window for window in windows if window["signal_type"] in {"forecast_delta", "obs_delta"}]
            shortest_signal_lag = min((float(window["lag_minutes"]) for window in signal_windows), default=None)
            timeline_rows.append(
                EdgeTimelineRow(
                    icao=icao,
                    local_date=local_date,
                    scenario_tags=analysis.scenario_tags,
                    leadlag_verdict=analysis.leadlag_verdict,
                    first_signal_aligned_at_utc=analysis.first_signal_aligned_at.isoformat(timespec="seconds")
                    if analysis.first_signal_aligned_at
                    else None,
                    first_market_aligned_at_utc=analysis.first_market_aligned_at.isoformat(timespec="seconds")
                    if analysis.first_market_aligned_at
                    else None,
                    fact_obvious_at_utc=analysis.fact_obvious_at.isoformat(timespec="seconds") if analysis.fact_obvious_at else None,
                    lead_minutes_market_minus_signal=round(
                        (analysis.first_market_aligned_at - analysis.first_signal_aligned_at).total_seconds() / 60.0, 1
                    )
                    if analysis.first_signal_aligned_at and analysis.first_market_aligned_at
                    else None,
                    first_forecast_change_at_utc=analysis.first_forecast_change_at.isoformat(timespec="seconds")
                    if analysis.first_forecast_change_at
                    else None,
                    first_obs_change_at_utc=analysis.first_obs_move_at.isoformat(timespec="seconds")
                    if analysis.first_obs_move_at
                    else None,
                    first_market_move_at_utc=analysis.first_market_move_at.isoformat(timespec="seconds")
                    if analysis.first_market_move_at
                    else None,
                    settlement_proxy_temp=analysis.settlement_proxy_temp,
                    open_forecast_max=analysis.open_forecast_max,
                    close_forecast_max=analysis.close_forecast_max,
                    open_market_implied_temp=analysis.open_market_implied_temp,
                    close_market_implied_temp=analysis.close_market_implied_temp,
                    monetizable_window=_monetizable_window_label(analysis, shortest_signal_lag),
                    notes=" / ".join(analysis.notes),
                )
            )

        verdict_counts = Counter(analysis.leadlag_verdict for analysis in per_city_analyses)
        tag_counts = Counter(tag for analysis in per_city_analyses for tag in analysis.scenario_tags)
        signal_led_lags = [
            row.lead_minutes_market_minus_signal
            for row in timeline_rows
            if row.icao == icao and row.leadlag_verdict == "signal-led move" and row.lead_minutes_market_minus_signal is not None
        ]
        five_min_count = sum(1 for window in per_city_windows if bool(window["five_minute_window"]))
        obs_windows = [window for window in per_city_windows if window["signal_type"] == "obs_delta"]
        forecast_windows = [window for window in per_city_windows if window["signal_type"] == "forecast_delta"]
        regime_rows.append(
            {
                "icao": icao,
                "sample_days": len(per_city_analyses),
                "signal_led_days": verdict_counts.get("signal-led move", 0),
                "market_led_days": verdict_counts.get("market-led move", 0),
                "simultaneous_days": verdict_counts.get("simultaneous move", 0),
                "late_signal_days": verdict_counts.get("late signal", 0),
                "no_trade_days": verdict_counts.get("no-trade", 0) + verdict_counts.get("false positive signal", 0),
                "signal_led_rate": round(verdict_counts.get("signal-led move", 0) / len(per_city_analyses), 3)
                if per_city_analyses
                else 0.0,
                "median_lead_minutes_when_signal_led": round(median(signal_led_lags), 1) if signal_led_lags else "",
                "five_minute_reprice_windows": five_min_count,
                "fastest_regime_tag": tag_counts.most_common(1)[0][0] if tag_counts else "",
                "obs_window_count": len(obs_windows),
                "forecast_window_count": len(forecast_windows),
                "obs_median_lag": round(median(float(window["lag_minutes"]) for window in obs_windows), 1) if obs_windows else "",
                "forecast_median_lag": round(median(float(window["lag_minutes"]) for window in forecast_windows), 1)
                if forecast_windows
                else "",
            }
        )

    timeline_path = report_dir / "market_edge_timeline.csv"
    with timeline_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "icao",
                "local_date",
                "scenario_tags",
                "leadlag_verdict",
                "first_signal_aligned_at_utc",
                "first_market_aligned_at_utc",
                "fact_obvious_at_utc",
                "lead_minutes_market_minus_signal",
                "first_forecast_change_at_utc",
                "first_obs_change_at_utc",
                "first_market_move_at_utc",
                "settlement_proxy_temp",
                "open_forecast_max",
                "close_forecast_max",
                "open_market_implied_temp",
                "close_market_implied_temp",
                "monetizable_window",
                "notes",
            ],
        )
        writer.writeheader()
        for row in timeline_rows:
            writer.writerow(
                {
                    "icao": row.icao,
                    "local_date": row.local_date,
                    "scenario_tags": ", ".join(row.scenario_tags),
                    "leadlag_verdict": row.leadlag_verdict,
                    "first_signal_aligned_at_utc": row.first_signal_aligned_at_utc or "",
                    "first_market_aligned_at_utc": row.first_market_aligned_at_utc or "",
                    "fact_obvious_at_utc": row.fact_obvious_at_utc or "",
                    "lead_minutes_market_minus_signal": row.lead_minutes_market_minus_signal or "",
                    "first_forecast_change_at_utc": row.first_forecast_change_at_utc or "",
                    "first_obs_change_at_utc": row.first_obs_change_at_utc or "",
                    "first_market_move_at_utc": row.first_market_move_at_utc or "",
                    "settlement_proxy_temp": row.settlement_proxy_temp or "",
                    "open_forecast_max": row.open_forecast_max or "",
                    "close_forecast_max": row.close_forecast_max or "",
                    "open_market_implied_temp": row.open_market_implied_temp or "",
                    "close_market_implied_temp": row.close_market_implied_temp or "",
                    "monetizable_window": row.monetizable_window,
                    "notes": row.notes,
                }
            )

    windows_path = report_dir / "market_edge_five_minute_windows.csv"
    with windows_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "icao",
                "local_date",
                "signal_type",
                "signal_timestamp_utc",
                "signal_local_time",
                "signal_direction",
                "signal_delta_c",
                "market_timestamp_utc",
                "market_local_time",
                "market_direction",
                "market_delta_c",
                "lag_minutes",
                "five_minute_window",
                "favorite_label_after_move",
            ],
        )
        writer.writeheader()
        for row in sorted(all_windows, key=lambda item: (item["icao"], item["local_date"], item["signal_timestamp_utc"])):
            if not bool(row["five_minute_window"]):
                continue
            writer.writerow(row)

    regime_path = report_dir / "market_edge_city_regime_matrix.csv"
    with regime_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "icao",
                "sample_days",
                "signal_led_days",
                "market_led_days",
                "simultaneous_days",
                "late_signal_days",
                "no_trade_days",
                "signal_led_rate",
                "median_lead_minutes_when_signal_led",
                "five_minute_reprice_windows",
                "fastest_regime_tag",
                "obs_window_count",
                "forecast_window_count",
                "obs_median_lag",
                "forecast_median_lag",
            ],
        )
        writer.writeheader()
        for row in sorted(regime_rows, key=lambda item: (-(item["signal_led_rate"] or 0.0), item["icao"])):
            writer.writerow(row)

    study_path = report_dir / "lead_lag_market_edge_study.md"
    green_candidates = [row for row in regime_rows if row["signal_led_days"] >= 2 and row["signal_led_rate"] >= 0.35]
    micro_windows = [row for row in all_windows if bool(row["five_minute_window"])]
    five_minute_by_city = Counter(row["icao"] for row in micro_windows)
    lines = [
        "# Lead-Lag Market Edge Study",
        "",
        "- This study focuses on one thing: where a weather delta arrives before the market reprices it, and whether that lead window is actually actionable.",
        "- A city/day is `signal-led` only when the weather signal reaches the settlement proxy at least 30m before the market does.",
        "- `Monetizable` here means the lead window is not already gone in a sub-5-minute repricing burst and the day is not blocked by `no-trade` style ambiguity.",
        "",
        "## Topline",
        "",
        f"- Best current city-level edge candidates: {', '.join(row['icao'] for row in green_candidates[:5]) if green_candidates else 'none clearly repeatable yet'}.",
        f"- Cities with the most `<=5m` repricing windows: {', '.join(f'{icao} ({count})' for icao, count in five_minute_by_city.most_common(5)) if five_minute_by_city else 'none'}.",
        "",
        "## What the study shows",
        "",
        "- `signal-led` windows do exist, but they are uneven by city and often contaminated by boundary-day shifts.",
        "- The cleanest monetizable edge remains in slower repricing windows, not in microstructure bursts where the market catches up in 5 minutes.",
        "- `obs_delta` windows are generally faster and more actionable than noisy forecast flips.",
        "- If repricing happens within `<=5m`, that is usually too tight for a comfortable operational edge unless the signal is already in hand before the market snapshot moves.",
        "",
        "## City / regime highlights",
        "",
        "| ICAO | Signal-led days | Market-led days | 5m windows | Best regime tag | Median lead when signal-led | Verdict |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in sorted(regime_rows, key=lambda item: (-(item["signal_led_rate"] or 0.0), item["icao"])):
        if row["signal_led_days"] >= 2 and row["five_minute_reprice_windows"] <= 2:
            verdict = "candidate"
        elif row["signal_led_days"] > row["market_led_days"]:
            verdict = "tentative"
        elif row["five_minute_reprice_windows"] >= 4:
            verdict = "micro-window risk"
        else:
            verdict = "market faster"
        lines.append(
            "| "
            + " | ".join(
                [
                    str(row["icao"]),
                    str(row["signal_led_days"]),
                    str(row["market_led_days"]),
                    str(row["five_minute_reprice_windows"]),
                    str(row["fastest_regime_tag"] or "—"),
                    str(row["median_lead_minutes_when_signal_led"] or "—"),
                    verdict,
                ]
            )
            + " |"
        )

    lines.extend(
        [
            "",
            "## Short-window study (`<=5m` repricing)",
            "",
            "- These windows are where the market catches up almost immediately after a weather delta.",
            "- They are useful for understanding micro-edge decay, but they are usually poor candidates for a relaxed manual workflow.",
            "- Treat them as `execution-sensitive`: by the time the operator reads the brief, the edge may already be gone.",
            "",
            "## Practical interpretation",
            "",
            "- Use `signal-led` cities with low 5-minute burst counts as the best manual candidates.",
            "- Treat cities with many `<=5m` bursts as monitoring-only unless execution is already prepared.",
            "- Boundary-day shifts and late-day correction regimes should still be treated as mostly `no-trade`, even if one short edge window existed intraday.",
        ]
    )
    study_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    return {
        "market_edge_timeline": timeline_path,
        "market_edge_city_regime_matrix": regime_path,
        "market_edge_five_minute_windows": windows_path,
        "lead_lag_market_edge_study": study_path,
    }
