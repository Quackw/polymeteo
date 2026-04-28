from __future__ import annotations

# ARCH_TAG: canonical-analysis
# ARCH_ROLE: nightly market repricing and lead-lag benchmark builder; not part of live runtime.

import csv
import json
import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from project_trading import contract_anchor_temperature, summarize_market_alignment


UTC = timezone.utc


def parse_utc(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    text = str(value).strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def round_half_up(value: Optional[float]) -> Optional[int]:
    if value is None:
        return None
    return int(math.floor(float(value) + 0.5))


def minutes_since_midnight(local_time: Optional[str]) -> Optional[int]:
    if not local_time or ":" not in str(local_time):
        return None
    raw = str(local_time).strip()
    try:
        hour, minute = raw.split(":", 1)
        return int(hour) * 60 + int(minute)
    except (TypeError, ValueError):
        return None


def format_minutes(delta_minutes: Optional[float]) -> str:
    if delta_minutes is None:
        return ""
    sign = "-" if delta_minutes < 0 else "+"
    return f"{sign}{abs(delta_minutes):.0f}m"


def market_key_signature(odds: Optional[Dict]) -> Optional[str]:
    if not odds:
        return None
    return "|".join(sorted(str(key) for key in odds))


def safe_float(value) -> Optional[float]:
    if value in (None, "", "?"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def market_state_from_row(row: Dict) -> Dict[str, Optional[float]]:
    market = row.get("market") or {}
    forecast = row.get("forecast") or {}
    odds = market.get("odds") or {}
    alignment = summarize_market_alignment(
        odds,
        forecast.get("final_max"),
        forecast.get("outcome"),
    ) or {}
    favorite_label = alignment.get("favorite_label")
    favorite_anchor = contract_anchor_temperature(favorite_label) if favorite_label is not None else None
    return {
        "favorite_label": favorite_label,
        "favorite_prob": safe_float(alignment.get("favorite_prob")),
        "favorite_anchor": safe_float(favorite_anchor),
        "implied_temp": safe_float(alignment.get("implied_temp")),
        "predicted_contract": market.get("predicted_contract"),
        "predicted_contract_price": safe_float(market.get("predicted_contract_price")),
        "odds_updated_at": market.get("odds_updated_at"),
        "key_signature": market_key_signature(odds),
    }


def load_backtest_rows(backtest_dir: Path, icao: str) -> Dict[str, List[Dict]]:
    grouped: Dict[str, List[Dict]] = defaultdict(list)
    for path in sorted(backtest_dir.glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get("icao") != icao:
                continue
            local_date = row.get("local_date")
            if not local_date:
                continue
            grouped[local_date].append(row)
    for local_date in grouped:
        grouped[local_date].sort(key=lambda item: item.get("timestamp_utc") or "")
    return grouped


def find_first_max_timestamp(rows: Sequence[Dict], settlement_proxy_temp: Optional[float]) -> Optional[datetime]:
    if settlement_proxy_temp is None:
        return None
    for row in rows:
        observed = row.get("observed") or {}
        if safe_float(observed.get("day_max")) == settlement_proxy_temp:
            return parse_utc(row.get("timestamp_utc"))
    return None


def find_first_persistent_alignment(
    rows: Sequence[Dict],
    predicate,
    min_snapshots: int = 2,
) -> Optional[datetime]:
    run_start: Optional[datetime] = None
    run_count = 0
    run_index = -1
    for index, row in enumerate(rows):
        if predicate(row):
            if run_start is None:
                run_start = parse_utc(row.get("timestamp_utc"))
                run_index = index
            run_count += 1
            remaining = len(rows) - index - 1
            if run_count >= min_snapshots or (run_count == 1 and remaining == 0):
                return run_start
        else:
            run_start = None
            run_count = 0
            run_index = -1
    if run_start is not None and run_count > 0 and run_index >= len(rows) - min_snapshots:
        return run_start
    return None


def classify_leadlag(
    signal_aligned_at: Optional[datetime],
    market_aligned_at: Optional[datetime],
    fact_obvious_at: Optional[datetime],
    signal_noise_score: int,
    market_noise_score: int,
    ambiguous_settlement: bool,
) -> str:
    if signal_noise_score >= 8 and market_noise_score >= 6:
        return "false positive signal"

    if signal_aligned_at and market_aligned_at:
        diff_min = (market_aligned_at - signal_aligned_at).total_seconds() / 60.0
        if diff_min >= 30:
            return "signal-led move"
        if diff_min <= -30:
            if fact_obvious_at and signal_aligned_at > fact_obvious_at:
                return "late signal"
            return "market-led move"
        return "no-trade" if ambiguous_settlement else "simultaneous move"

    if signal_aligned_at and fact_obvious_at and signal_aligned_at < fact_obvious_at:
        return "signal-led move"
    if market_aligned_at and fact_obvious_at and market_aligned_at < fact_obvious_at:
        return "market-led move"
    if signal_aligned_at and fact_obvious_at and signal_aligned_at >= fact_obvious_at:
        return "late signal"
    if market_aligned_at and signal_aligned_at and signal_aligned_at > market_aligned_at:
        return "late signal"
    return "no-trade"


def build_scenario_tags(
    first_signal_change_local_min: Optional[int],
    settlement_proxy_temp: Optional[float],
    open_forecast_max: Optional[float],
    boundary_shift: bool,
    max_market_jump_c: Optional[float],
    late_reset_gap_c: Optional[float],
) -> List[str]:
    tags: List[str] = []
    if (
        settlement_proxy_temp is not None
        and open_forecast_max is not None
        and settlement_proxy_temp <= open_forecast_max - 1.5
        and first_signal_change_local_min is not None
        and first_signal_change_local_min <= 9 * 60
    ):
        tags.append("morning cold")
    if (
        settlement_proxy_temp is not None
        and open_forecast_max is not None
        and settlement_proxy_temp >= open_forecast_max + 1.5
        and first_signal_change_local_min is not None
        and 9 * 60 <= first_signal_change_local_min <= 15 * 60
    ):
        tags.append("daytime warming")
    if boundary_shift:
        tags.append("boundary-day shift")
    if late_reset_gap_c is not None and late_reset_gap_c >= 1.0:
        tags.append("late-day correction")
    if max_market_jump_c is not None and max_market_jump_c >= 1.5:
        tags.append("large reset")
    return tags


@dataclass
class DayAnalysis:
    icao: str
    local_date: str
    settlement_proxy_temp: Optional[float]
    settlement_proxy_label: Optional[int]
    first_signal_aligned_at: Optional[datetime]
    first_market_aligned_at: Optional[datetime]
    fact_obvious_at: Optional[datetime]
    leadlag_verdict: str
    scenario_tags: Tuple[str, ...]
    open_forecast_max: Optional[float]
    open_market_implied_temp: Optional[float]
    open_market_favorite: Optional[str]
    close_forecast_max: Optional[float]
    close_market_implied_temp: Optional[float]
    close_market_favorite: Optional[str]
    first_forecast_change_at: Optional[datetime]
    first_market_move_at: Optional[datetime]
    first_obs_move_at: Optional[datetime]
    boundary_shift: bool
    late_reset_gap_c: Optional[float]
    max_market_jump_c: Optional[float]
    forecast_change_count: int
    market_move_count: int
    notes: Tuple[str, ...]


def analyze_local_day(icao: str, local_date: str, rows: Sequence[Dict]) -> Tuple[DayAnalysis, List[Dict]]:
    sorted_rows = sorted(rows, key=lambda item: item.get("timestamp_utc") or "")
    event_rows: List[Dict] = []

    if not sorted_rows:
        analysis = DayAnalysis(
            icao=icao,
            local_date=local_date,
            settlement_proxy_temp=None,
            settlement_proxy_label=None,
            first_signal_aligned_at=None,
            first_market_aligned_at=None,
            fact_obvious_at=None,
            leadlag_verdict="no-trade",
            scenario_tags=tuple(),
            open_forecast_max=None,
            open_market_implied_temp=None,
            open_market_favorite=None,
            close_forecast_max=None,
            close_market_implied_temp=None,
            close_market_favorite=None,
            first_forecast_change_at=None,
            first_market_move_at=None,
            first_obs_move_at=None,
            boundary_shift=False,
            late_reset_gap_c=None,
            max_market_jump_c=None,
            forecast_change_count=0,
            market_move_count=0,
            notes=("no rows",),
        )
        return analysis, event_rows

    market_states = [market_state_from_row(row) for row in sorted_rows]
    observed_max_values = [
        safe_float((row.get("observed") or {}).get("day_max"))
        for row in sorted_rows
        if safe_float((row.get("observed") or {}).get("day_max")) is not None
    ]
    settlement_proxy_temp = max(observed_max_values) if observed_max_values else None
    settlement_proxy_label = round_half_up(settlement_proxy_temp)
    fact_obvious_at = find_first_max_timestamp(sorted_rows, settlement_proxy_temp)
    last_observed_max = safe_float((sorted_rows[-1].get("observed") or {}).get("day_max"))
    late_reset_gap_c = (
        round(float(settlement_proxy_temp - last_observed_max), 2)
        if settlement_proxy_temp is not None and last_observed_max is not None
        else None
    )
    ambiguous_settlement = late_reset_gap_c is not None and late_reset_gap_c >= 1.0

    first_forecast_change_at: Optional[datetime] = None
    first_market_move_at: Optional[datetime] = None
    first_obs_move_at: Optional[datetime] = None
    forecast_change_count = 0
    market_move_count = 0
    max_market_jump_c: Optional[float] = None
    notes: List[str] = []
    fact_event_written = False

    prev_forecast_max = None
    prev_metar_temp = None
    prev_market_favorite = None
    prev_market_implied = None
    prev_market_signature = None
    first_market_signature = None
    boundary_shift = False

    for row, market_state in zip(sorted_rows, market_states):
        forecast = row.get("forecast") or {}
        metar = row.get("metar") or {}
        observed = row.get("observed") or {}
        timestamp_utc = row.get("timestamp_utc")
        local_time = row.get("local_time")

        forecast_max = safe_float(forecast.get("final_max"))
        metar_temp = safe_float(metar.get("temp"))
        market_favorite = market_state.get("favorite_label")
        market_implied = market_state.get("implied_temp")
        market_signature = market_state.get("key_signature")

        if first_market_signature is None and market_signature:
            first_market_signature = market_signature
        elif (
            not boundary_shift
            and first_market_signature
            and market_signature
            and market_signature != first_market_signature
        ):
            boundary_shift = True
            event_rows.append(
                {
                    "icao": icao,
                    "local_date": local_date,
                    "timestamp_utc": timestamp_utc,
                    "local_time": local_time,
                    "event_type": "market_contract_rollover",
                    "direction": "",
                    "forecast_max": forecast_max,
                    "forecast_outcome": forecast.get("outcome"),
                    "metar_temp": metar_temp,
                    "metar_time_utc": metar.get("time_utc"),
                    "observed_day_max": safe_float(observed.get("day_max")),
                    "market_favorite_label": market_favorite,
                    "market_favorite_prob": market_state.get("favorite_prob"),
                    "market_implied_temp": market_implied,
                    "market_odds_updated_at": market_state.get("odds_updated_at"),
                    "market_key_signature": market_signature,
                    "note": "bucket set changed; treat as boundary-day shift before reading repricing as pure edge",
                }
            )

        if prev_forecast_max is not None and forecast_max is not None and abs(forecast_max - prev_forecast_max) >= 0.75:
            forecast_change_count += 1
            if first_forecast_change_at is None:
                first_forecast_change_at = parse_utc(timestamp_utc)
            event_rows.append(
                {
                    "icao": icao,
                    "local_date": local_date,
                    "timestamp_utc": timestamp_utc,
                    "local_time": local_time,
                    "event_type": "forecast_update",
                    "direction": "higher" if forecast_max > prev_forecast_max else "lower",
                    "forecast_max": forecast_max,
                    "forecast_outcome": forecast.get("outcome"),
                    "metar_temp": metar_temp,
                    "metar_time_utc": metar.get("time_utc"),
                    "observed_day_max": safe_float(observed.get("day_max")),
                    "market_favorite_label": market_favorite,
                    "market_favorite_prob": market_state.get("favorite_prob"),
                    "market_implied_temp": market_implied,
                    "market_odds_updated_at": market_state.get("odds_updated_at"),
                    "market_key_signature": market_signature,
                    "note": f"forecast max moved by {forecast_max - prev_forecast_max:+.1f}C",
                }
            )

        if prev_metar_temp is not None and metar_temp is not None and abs(metar_temp - prev_metar_temp) >= 1.0:
            if first_obs_move_at is None:
                first_obs_move_at = parse_utc(timestamp_utc)
            event_rows.append(
                {
                    "icao": icao,
                    "local_date": local_date,
                    "timestamp_utc": timestamp_utc,
                    "local_time": local_time,
                    "event_type": "obs_update",
                    "direction": "higher" if metar_temp > prev_metar_temp else "lower",
                    "forecast_max": forecast_max,
                    "forecast_outcome": forecast.get("outcome"),
                    "metar_temp": metar_temp,
                    "metar_time_utc": metar.get("time_utc"),
                    "observed_day_max": safe_float(observed.get("day_max")),
                    "market_favorite_label": market_favorite,
                    "market_favorite_prob": market_state.get("favorite_prob"),
                    "market_implied_temp": market_implied,
                    "market_odds_updated_at": market_state.get("odds_updated_at"),
                    "market_key_signature": market_signature,
                    "note": f"airport obs moved by {metar_temp - prev_metar_temp:+.1f}C",
                }
            )

        market_move = False
        market_direction = ""
        market_note = ""
        if prev_market_favorite is not None and market_favorite is not None and market_favorite != prev_market_favorite:
            market_move = True
            market_direction = "repriced"
            market_note = f"favorite bucket {prev_market_favorite} -> {market_favorite}"
        elif (
            prev_market_implied is not None
            and market_implied is not None
            and abs(market_implied - prev_market_implied) >= 0.75
        ):
            market_move = True
            market_direction = "higher" if market_implied > prev_market_implied else "lower"
            market_note = f"implied temp moved by {market_implied - prev_market_implied:+.2f}C"
            jump = abs(market_implied - prev_market_implied)
            max_market_jump_c = jump if max_market_jump_c is None else max(max_market_jump_c, jump)

        if market_move:
            market_move_count += 1
            if first_market_move_at is None:
                first_market_move_at = parse_utc(timestamp_utc)
            event_rows.append(
                {
                    "icao": icao,
                    "local_date": local_date,
                    "timestamp_utc": timestamp_utc,
                    "local_time": local_time,
                    "event_type": "market_reprice",
                    "direction": market_direction,
                    "forecast_max": forecast_max,
                    "forecast_outcome": forecast.get("outcome"),
                    "metar_temp": metar_temp,
                    "metar_time_utc": metar.get("time_utc"),
                    "observed_day_max": safe_float(observed.get("day_max")),
                    "market_favorite_label": market_favorite,
                    "market_favorite_prob": market_state.get("favorite_prob"),
                    "market_implied_temp": market_implied,
                    "market_odds_updated_at": market_state.get("odds_updated_at"),
                    "market_key_signature": market_signature,
                    "note": market_note,
                }
            )

        if (
            not fact_event_written
            and settlement_proxy_temp is not None
            and safe_float(observed.get("day_max")) == settlement_proxy_temp
        ):
            fact_event_written = True
            event_rows.append(
                {
                    "icao": icao,
                    "local_date": local_date,
                    "timestamp_utc": timestamp_utc,
                    "local_time": local_time,
                    "event_type": "fact_obvious",
                    "direction": "",
                    "forecast_max": forecast_max,
                    "forecast_outcome": forecast.get("outcome"),
                    "metar_temp": metar_temp,
                    "metar_time_utc": metar.get("time_utc"),
                    "observed_day_max": safe_float(observed.get("day_max")),
                    "market_favorite_label": market_favorite,
                    "market_favorite_prob": market_state.get("favorite_prob"),
                    "market_implied_temp": market_implied,
                    "market_odds_updated_at": market_state.get("odds_updated_at"),
                    "market_key_signature": market_signature,
                    "note": "intraday observed max reached settlement proxy",
                }
            )

        prev_forecast_max = forecast_max
        prev_metar_temp = metar_temp
        prev_market_favorite = market_favorite
        prev_market_implied = market_implied
        prev_market_signature = market_signature

    def signal_aligned(row: Dict) -> bool:
        forecast_max = safe_float((row.get("forecast") or {}).get("final_max"))
        if forecast_max is None or settlement_proxy_temp is None:
            return False
        return abs(forecast_max - settlement_proxy_temp) <= 0.6

    def market_aligned(row: Dict) -> bool:
        market_state = market_state_from_row(row)
        if settlement_proxy_temp is None:
            return False
        favorite_anchor = market_state.get("favorite_anchor")
        implied_temp = market_state.get("implied_temp")
        if favorite_anchor is not None and abs(favorite_anchor - settlement_proxy_temp) <= 0.6:
            return True
        if implied_temp is not None and abs(implied_temp - settlement_proxy_temp) <= 0.9:
            return True
        return False

    first_signal_aligned_at = find_first_persistent_alignment(sorted_rows, signal_aligned, min_snapshots=2)
    first_market_aligned_at = find_first_persistent_alignment(sorted_rows, market_aligned, min_snapshots=2)

    open_row = sorted_rows[0]
    close_row = sorted_rows[-1]
    open_market_state = market_states[0]
    close_market_state = market_states[-1]

    verdict = classify_leadlag(
        signal_aligned_at=first_signal_aligned_at,
        market_aligned_at=first_market_aligned_at,
        fact_obvious_at=fact_obvious_at,
        signal_noise_score=forecast_change_count,
        market_noise_score=market_move_count,
        ambiguous_settlement=ambiguous_settlement,
    )

    first_signal_change_local_min = None
    if first_forecast_change_at is not None:
        first_row_for_change = next(
            (row for row in sorted_rows if parse_utc(row.get("timestamp_utc")) == first_forecast_change_at),
            None,
        )
        first_signal_change_local_min = minutes_since_midnight((first_row_for_change or {}).get("local_time"))

    scenario_tags = build_scenario_tags(
        first_signal_change_local_min=first_signal_change_local_min,
        settlement_proxy_temp=settlement_proxy_temp,
        open_forecast_max=safe_float((open_row.get("forecast") or {}).get("final_max")),
        boundary_shift=boundary_shift,
        max_market_jump_c=max_market_jump_c,
        late_reset_gap_c=late_reset_gap_c,
    )

    if ambiguous_settlement:
        notes.append(
            "intraday observed max and closeout max diverged; treat settlement as proxy-only and keep no-trade bias"
        )
    if boundary_shift:
        notes.append("market bucket set rolled during local morning; earliest market move is partly contract rollover")
    if first_signal_aligned_at and first_market_aligned_at:
        lead_minutes = (first_market_aligned_at - first_signal_aligned_at).total_seconds() / 60.0
        if lead_minutes >= 30:
            notes.append(f"weather signal led first durable market alignment by {lead_minutes:.0f}m")
        elif lead_minutes <= -30:
            notes.append(f"market aligned before the weather signal by {abs(lead_minutes):.0f}m")
    elif first_signal_aligned_at and not first_market_aligned_at:
        notes.append("signal aligned to settlement proxy before market ever showed a durable aligned state")
    elif first_market_aligned_at and not first_signal_aligned_at:
        notes.append("market showed aligned state before forecast chain produced a durable aligned state")

    analysis = DayAnalysis(
        icao=icao,
        local_date=local_date,
        settlement_proxy_temp=settlement_proxy_temp,
        settlement_proxy_label=settlement_proxy_label,
        first_signal_aligned_at=first_signal_aligned_at,
        first_market_aligned_at=first_market_aligned_at,
        fact_obvious_at=fact_obvious_at,
        leadlag_verdict=verdict,
        scenario_tags=tuple(scenario_tags),
        open_forecast_max=safe_float((open_row.get("forecast") or {}).get("final_max")),
        open_market_implied_temp=open_market_state.get("implied_temp"),
        open_market_favorite=open_market_state.get("favorite_label"),
        close_forecast_max=safe_float((close_row.get("forecast") or {}).get("final_max")),
        close_market_implied_temp=close_market_state.get("implied_temp"),
        close_market_favorite=close_market_state.get("favorite_label"),
        first_forecast_change_at=first_forecast_change_at,
        first_market_move_at=first_market_move_at,
        first_obs_move_at=first_obs_move_at,
        boundary_shift=boundary_shift,
        late_reset_gap_c=late_reset_gap_c,
        max_market_jump_c=max_market_jump_c,
        forecast_change_count=forecast_change_count,
        market_move_count=market_move_count,
        notes=tuple(notes),
    )
    return analysis, event_rows


def build_market_repricing_outputs(
    repo_root: Path,
    icao: str = "UUWW",
    start_date: str = "2026-04-14",
    end_date: str = "2026-04-21",
) -> Dict[str, Path]:
    backtest_dir = repo_root / "data" / "backtest_snapshots"
    report_dir = repo_root / "reports" / "analysis"
    report_dir.mkdir(parents=True, exist_ok=True)

    grouped_rows = load_backtest_rows(backtest_dir, icao)
    selected_dates = [day for day in sorted(grouped_rows) if start_date <= day <= end_date]

    all_events: List[Dict] = []
    analyses: List[DayAnalysis] = []
    for local_date in selected_dates:
        analysis, event_rows = analyze_local_day(icao=icao, local_date=local_date, rows=grouped_rows[local_date])
        analyses.append(analysis)
        all_events.extend(event_rows)

    timeline_path = report_dir / "market_repricing_timeline.csv"
    fieldnames = [
        "icao",
        "local_date",
        "timestamp_utc",
        "local_time",
        "event_type",
        "direction",
        "forecast_max",
        "forecast_outcome",
        "metar_temp",
        "metar_time_utc",
        "observed_day_max",
        "market_favorite_label",
        "market_favorite_prob",
        "market_implied_temp",
        "market_odds_updated_at",
        "market_key_signature",
        "note",
    ]
    with timeline_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in sorted(all_events, key=lambda item: (item["local_date"], item["timestamp_utc"], item["event_type"])):
            writer.writerow(row)

    leadlag_rows = []
    for analysis in analyses:
        lead_minutes = None
        if analysis.first_signal_aligned_at and analysis.first_market_aligned_at:
            lead_minutes = (
                analysis.first_market_aligned_at - analysis.first_signal_aligned_at
            ).total_seconds() / 60.0
        leadlag_rows.append(
            {
                "date": analysis.local_date,
                "verdict": analysis.leadlag_verdict,
                "scenario_tags": ", ".join(analysis.scenario_tags),
                "signal_aligned_at_utc": analysis.first_signal_aligned_at.isoformat(timespec="seconds")
                if analysis.first_signal_aligned_at
                else "",
                "market_aligned_at_utc": analysis.first_market_aligned_at.isoformat(timespec="seconds")
                if analysis.first_market_aligned_at
                else "",
                "fact_obvious_at_utc": analysis.fact_obvious_at.isoformat(timespec="seconds")
                if analysis.fact_obvious_at
                else "",
                "lead_minutes_market_minus_signal": "" if lead_minutes is None else round(lead_minutes, 1),
                "settlement_proxy_temp": "" if analysis.settlement_proxy_temp is None else analysis.settlement_proxy_temp,
                "open_forecast_max": "" if analysis.open_forecast_max is None else analysis.open_forecast_max,
                "open_market_implied_temp": ""
                if analysis.open_market_implied_temp is None
                else analysis.open_market_implied_temp,
                "close_forecast_max": "" if analysis.close_forecast_max is None else analysis.close_forecast_max,
                "close_market_implied_temp": ""
                if analysis.close_market_implied_temp is None
                else analysis.close_market_implied_temp,
                "boundary_shift": "yes" if analysis.boundary_shift else "no",
                "late_reset_gap_c": "" if analysis.late_reset_gap_c is None else analysis.late_reset_gap_c,
                "notes": " | ".join(analysis.notes),
            }
        )

    reaction_report_path = report_dir / "market_reaction_analysis.md"
    leadlag_report_path = report_dir / "signal_vs_market_leadlag.md"
    casebook_path = report_dir / "repricing_casebook.md"

    verdict_counts: Dict[str, int] = defaultdict(int)
    for analysis in analyses:
        verdict_counts[analysis.leadlag_verdict] += 1

    lag_days = [item for item in analyses if item.leadlag_verdict == "signal-led move"]
    market_days = [item for item in analyses if item.leadlag_verdict == "market-led move"]
    no_trade_days = [item for item in analyses if item.leadlag_verdict in {"false positive signal", "no-trade"}]

    reaction_lines = [
        "# Market Reaction Analysis",
        "",
        f"- Focus city: `{icao}` (Moscow) with adjacent local days `{start_date}`..`{end_date}` as control sample.",
        "- Settlement uses `intraday observed max` as a proxy instead of verification rows when backfill rows are visibly inconsistent.",
        f"- Day verdict counts: {', '.join(f'{key}={value}' for key, value in sorted(verdict_counts.items()))}.",
        "",
        "## What the sample shows",
        "",
    ]
    if lag_days:
        reaction_lines.append(
            f"- The cleanest edge window is `signal-led move`: {', '.join(day.local_date for day in lag_days)}."
        )
    if market_days:
        reaction_lines.append(
            f"- The market got there first on: {', '.join(day.local_date for day in market_days)}."
        )
    if no_trade_days:
        reaction_lines.append(
            f"- High-noise / do-not-trust days: {', '.join(day.local_date for day in no_trade_days)}."
        )
    reaction_lines.extend(
        [
            "",
            "## Daily summary",
            "",
            "| Local day | Verdict | Scenario tags | Signal aligned | Market aligned | Fact obvious | Notes |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
    )
    for analysis in analyses:
        reaction_lines.append(
            "| "
            + " | ".join(
                [
                    analysis.local_date,
                    analysis.leadlag_verdict,
                    ", ".join(analysis.scenario_tags) or "—",
                    analysis.first_signal_aligned_at.isoformat(timespec="minutes")
                    if analysis.first_signal_aligned_at
                    else "—",
                    analysis.first_market_aligned_at.isoformat(timespec="minutes")
                    if analysis.first_market_aligned_at
                    else "—",
                    analysis.fact_obvious_at.isoformat(timespec="minutes") if analysis.fact_obvious_at else "—",
                    " / ".join(analysis.notes[:2]) or "—",
                ]
            )
            + " |"
        )
    reaction_lines.extend(
        [
            "",
            "## Where the market lagged",
            "",
            "- `Morning cold`: the best edge candidate. Forecast and early airport cooling moved before durable repricing on `2026-04-19`.",
            "- `Late-day correction`: edge disappears fast if the market is already inside the right bucket or if observed day max starts resetting.",
            "- `Boundary-day shift`: do not read the first market move after midnight as pure repricing until the bucket set stabilizes.",
            "",
            "## Where not to trade",
            "",
            "- Any day with `boundary-day shift` plus `late-day correction` in the same session.",
            "- Days where forecast bucket flips more than ~8 times before lunch; that is signal noise, not edge.",
            "- Days where `observed day_max` later drops by `>=1°C`; settlement proxy is ambiguous and the safest verdict is `no-trade`.",
        ]
    )
    reaction_report_path.write_text("\n".join(reaction_lines) + "\n", encoding="utf-8")

    leadlag_lines = [
        "# Signal vs Market Lead-Lag",
        "",
        "This file answers a narrow question: who reached the settlement proxy first and by how much?",
        "",
        "| Local day | Verdict | Market minus signal | Forecast changes | Market moves | Boundary shift | Late reset gap |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in leadlag_rows:
        lead_minutes = row["lead_minutes_market_minus_signal"]
        leadlag_lines.append(
            "| "
            + " | ".join(
                [
                    row["date"],
                    row["verdict"],
                    format_minutes(lead_minutes if lead_minutes != "" else None) or "—",
                    str(next(a.forecast_change_count for a in analyses if a.local_date == row["date"])),
                    str(next(a.market_move_count for a in analyses if a.local_date == row["date"])),
                    row["boundary_shift"],
                    "" if row["late_reset_gap_c"] == "" else f"{row['late_reset_gap_c']}C",
                ]
            )
            + " |"
        )
    leadlag_lines.extend(
        [
            "",
            "## Interpretation rules",
            "",
            "- `signal-led move`: weather signal aligned to the settlement proxy at least 30m before the market did.",
            "- `market-led move`: market aligned at least 30m before the signal did.",
            "- `simultaneous move`: both aligned within 30m.",
            "- `false positive signal`: the signal oscillated too much to be tradable even if one snapshot looked right.",
            "- `late signal`: the signal aligned only after the market or after the fact was already obvious.",
            "",
            "## Best-effort caveats",
            "",
            "- `odds_updated_at` exists, but volume and order-book depth are not stored in snapshots, so `large reset` is a price-jump proxy, not a volume proof.",
            "- Some Moscow backfill verification rows contain stale closeout artifacts; for repricing analysis the safer settlement proxy is intraday `observed.day_max` rather than the backfill row.",
        ]
    )
    leadlag_report_path.write_text("\n".join(leadlag_lines) + "\n", encoding="utf-8")

    casebook_lines = [
        "# Repricing Casebook",
        "",
        "## 2026-04-19 — Morning cold, signal-led",
        "",
        "- Forecast cut from `5.6C` to `3.4C` at `00:20 local` while the market was still anchored to the prior day bucket.",
        "- The market did not show a durable `4C` favorite until `13:23 local`.",
        "- Intraday peak proxy reached `4.0C`; this is the cleanest best-effort example of weather signal leading repricing.",
        "",
        "## 2026-04-16 — Boundary-day shift, market-led",
        "",
        "- Market favorite snapped from `13` to `11` at `09:10 local` before the forecast chain stabilized around `10–11C`.",
        "- This is a case where market repriced faster than the forecast output; edge is weak and the right action is caution.",
        "",
        "## 2026-04-14 — Daytime warming, mostly simultaneous after obs",
        "",
        "- Airport obs jumped from `7C` to `12C` at `11:16 local`; market favorite moved to `12` in the same window and to `13` by `11:46 local`.",
        "- Forecast stayed broadly warm all day, so this is not a strong forecast-led edge; it is mostly an obs-driven repricing window.",
        "",
        "## 2026-04-20 — Mixed day with late-day correction risk",
        "",
        "- The midnight market row still reflected the prior contract set, then rolled into the correct bucket set by `00:20 local`.",
        "- Forecast and market both oscillated between `4C` and `5C`, and `observed.day_max` later reset lower in the closeout tail.",
        "- Treat this as `no-trade`: boundary-day shift plus settlement ambiguity is exactly the kind of day that produces persuasive but unsafe stories.",
        "",
        "## 2026-04-15 — False positive signal / no-trade",
        "",
        "- Forecast bucket flipped repeatedly before noon while the market only made a limited downward repricing.",
        "- This is the prototype of a day where a single “correct-looking” signal is not enough; the stable edge is not there.",
        "",
        "## Operational takeaway",
        "",
        "- Trade only when the signal reaches the likely bucket well before the market and then stays there.",
        "- Do not trade the open if the market bucket set is still rolling from yesterday’s contract.",
        "- Do not trust late-day edges on days where `observed.day_max` later drops; that is a verification-quality problem, not alpha.",
    ]
    casebook_path.write_text("\n".join(casebook_lines) + "\n", encoding="utf-8")

    return {
        "market_repricing_timeline": timeline_path,
        "market_reaction_analysis": reaction_report_path,
        "signal_vs_market_leadlag": leadlag_report_path,
        "repricing_casebook": casebook_path,
    }
