#!/usr/bin/env python3
from __future__ import annotations

"""Historical replay backtest for physical Polymeteo risk filters.

The engine is intentionally read-only: it loads historical hourly/daily CSV
archives, replays observations chronologically, emits one virtual card per
strategy/day, then settles against the recorded daily Tmax.
"""

import argparse
import csv
import math
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterable, Optional

try:
    from scripts.signal_alerter import (
        FALSE_CAP_CLEAR_SKY_CODES,
        FALSE_CAP_DEWPOINT_DROP_C,
        FALSE_CAP_TEMP_DIP_LIMIT_C,
        FALSE_CAP_TEMP_PLATEAU_MAX_C,
        FALSE_CAP_WIND_INCREASE_KT,
    )
except Exception:  # pragma: no cover - keeps the script runnable standalone.
    FALSE_CAP_CLEAR_SKY_CODES = {"CAVOK", "CLR", "SKC", "NSC", "NCD", "FEW"}
    FALSE_CAP_DEWPOINT_DROP_C = 1.0
    FALSE_CAP_TEMP_DIP_LIMIT_C = -1.0
    FALSE_CAP_TEMP_PLATEAU_MAX_C = 0.3
    FALSE_CAP_WIND_INCREASE_KT = 2.0


BASE_DIR = Path(__file__).resolve().parents[1]
ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
DEFAULT_ENTRY_PRICE = 0.40
KMH_PER_KT = 1.852


@dataclass(frozen=True)
class HourlyObservation:
    icao: str
    local_date: str
    local_dt: datetime
    temp_c: float
    dewpoint_c: Optional[float]
    wind_speed_kt: Optional[float]
    wind_dir_deg: Optional[float]
    cloud_cover_category: str
    raw_metar: str


@dataclass(frozen=True)
class VirtualCard:
    strategy: str
    icao: str
    local_date: str
    local_time: str
    action: str
    strike: float
    entry_price: float
    current_temp: float
    daily_tmax: Optional[float]
    win: Optional[bool]
    pnl: Optional[float]
    reason: str


def _safe_float(value: object) -> Optional[float]:
    try:
        text = str(value).strip()
        if text == "" or text.lower() in {"nan", "none", "null", "m"}:
            return None
        return float(text)
    except Exception:
        return None


def _parse_local_dt(value: object) -> Optional[datetime]:
    text = str(value or "").strip()
    match = re.search(r"(\d{4}-\d{2}-\d{2})[ T](\d{2}):(\d{2})", text)
    if not match:
        return None
    try:
        return datetime.fromisoformat(f"{match.group(1)}T{match.group(2)}:{match.group(3)}:00")
    except ValueError:
        return None


def _read_hourly(path: Path) -> list[HourlyObservation]:
    rows: list[HourlyObservation] = []
    with path.open("r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            local_dt = _parse_local_dt(row.get("timestamp_local"))
            temp = _safe_float(row.get("temp_c") or row.get("temperature_c"))
            if local_dt is None or temp is None:
                continue
            rows.append(
                HourlyObservation(
                    icao=str(row.get("icao") or "").strip().upper(),
                    local_date=local_dt.date().isoformat(),
                    local_dt=local_dt,
                    temp_c=temp,
                    dewpoint_c=_safe_float(row.get("dewpoint_c") or row.get("dew_point_c")),
                    wind_speed_kt=_safe_float(row.get("wind_speed_kt") or row.get("wind_kt")),
                    wind_dir_deg=_safe_float(row.get("wind_dir_deg") or row.get("wind_dir")),
                    cloud_cover_category=str(row.get("cloud_cover_category") or "").strip().upper(),
                    raw_metar=str(row.get("raw_metar") or "").strip(),
                )
            )
    rows.sort(key=lambda item: item.local_dt)
    return rows


def _read_daily(path: Path) -> dict[str, float]:
    daily: dict[str, float] = {}
    with path.open("r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            local_date = str(row.get("local_date") or row.get("date") or "").strip()
            value = _safe_float(row.get("daily_max_c") or row.get("tmax_c") or row.get("tmax"))
            if local_date and value is not None:
                daily[local_date] = value
    return daily


def _phase_for_hour(hour: int) -> str:
    if 6 <= hour < 10:
        return "morning"
    if 10 <= hour < 14:
        return "midday"
    if 14 <= hour < 18:
        return "afternoon"
    return "off_window"


def _is_false_cap(previous: HourlyObservation, current: HourlyObservation) -> bool:
    if previous.local_date != current.local_date:
        return False
    if _phase_for_hour(current.local_dt.hour) not in {"morning", "midday", "afternoon"}:
        return False
    if current.dewpoint_c is None or previous.dewpoint_c is None:
        return False
    if current.wind_speed_kt is None or previous.wind_speed_kt is None:
        return False

    temp_delta = current.temp_c - previous.temp_c
    dew_delta = current.dewpoint_c - previous.dewpoint_c
    wind_delta = current.wind_speed_kt - previous.wind_speed_kt
    clear_sky = current.cloud_cover_category in FALSE_CAP_CLEAR_SKY_CODES
    return (
        FALSE_CAP_TEMP_DIP_LIMIT_C <= temp_delta <= FALSE_CAP_TEMP_PLATEAU_MAX_C
        and dew_delta <= -FALSE_CAP_DEWPOINT_DROP_C
        and wind_delta >= FALSE_CAP_WIND_INCREASE_KT
        and clear_sky
    )


def _is_northerly_or_nne(direction: Optional[float]) -> bool:
    if direction is None:
        return False
    value = float(direction) % 360.0
    return value >= 315.0 or value <= 60.0


def _is_wellington_wind_cap(current: HourlyObservation) -> bool:
    if current.local_dt.hour < 13 or current.local_dt.hour > 17:
        return False
    if current.wind_speed_kt is None:
        return False
    wind_kmh = current.wind_speed_kt * KMH_PER_KT
    return (
        wind_kmh >= 25.0
        and _is_northerly_or_nne(current.wind_dir_deg)
        and current.cloud_cover_category in {"BKN", "OVC"}
    )


def _is_wellington_post_peak_cap_guard(current: HourlyObservation, previous_day_max: Optional[float]) -> bool:
    if current.local_dt.hour < 15 or current.local_dt.hour > 17:
        return False
    if current.wind_speed_kt is None:
        return False
    strike = _next_integer_strike(current.temp_c)
    if previous_day_max is not None and previous_day_max >= strike:
        return False
    wind_kmh = current.wind_speed_kt * KMH_PER_KT
    return (
        wind_kmh >= 25.0
        and _is_northerly_or_nne(current.wind_dir_deg)
        and current.cloud_cover_category in {"BKN", "OVC"}
    )


def _next_integer_strike(temp_c: float) -> float:
    return float(math.floor(float(temp_c)) + 1)


def _settle(action: str, strike: float, daily_tmax: Optional[float], entry_price: float) -> tuple[Optional[bool], Optional[float]]:
    if daily_tmax is None:
        return None, None
    yes_resolves = daily_tmax >= strike
    win = yes_resolves if action == "BUY_YES" else not yes_resolves
    pnl = (1.0 - entry_price) if win else -entry_price
    return win, pnl


def replay_false_cap(icao: str, hourly: list[HourlyObservation], daily: dict[str, float], entry_price: float) -> list[VirtualCard]:
    cards: list[VirtualCard] = []
    fired_dates: set[str] = set()
    previous: Optional[HourlyObservation] = None
    for current in hourly:
        if previous is None:
            previous = current
            continue
        if current.local_date not in fired_dates and _is_false_cap(previous, current):
            strike = _next_integer_strike(current.temp_c)
            daily_tmax = daily.get(current.local_date)
            win, pnl = _settle("BUY_YES", strike, daily_tmax, entry_price)
            cards.append(
                VirtualCard(
                    strategy="Coastal False Cap",
                    icao=icao,
                    local_date=current.local_date,
                    local_time=current.local_dt.strftime("%H:%M"),
                    action="BUY_YES",
                    strike=strike,
                    entry_price=entry_price,
                    current_temp=current.temp_c,
                    daily_tmax=daily_tmax,
                    win=win,
                    pnl=pnl,
                    reason=(
                        "temp plateau/dip + dew point drop + wind increase + clear sky; "
                        "virtual bet expects next integer breakout"
                    ),
                )
            )
            fired_dates.add(current.local_date)
        previous = current
    return cards


def replay_wind_cap(icao: str, hourly: list[HourlyObservation], daily: dict[str, float], entry_price: float) -> list[VirtualCard]:
    cards: list[VirtualCard] = []
    fired_dates: set[str] = set()
    for current in hourly:
        if current.local_date in fired_dates:
            continue
        if _is_wellington_wind_cap(current):
            strike = _next_integer_strike(current.temp_c)
            daily_tmax = daily.get(current.local_date)
            win, pnl = _settle("BUY_NO", strike, daily_tmax, entry_price)
            cards.append(
                VirtualCard(
                    strategy="Wellington Wind Cap",
                    icao=icao,
                    local_date=current.local_date,
                    local_time=current.local_dt.strftime("%H:%M"),
                    action="BUY_NO",
                    strike=strike,
                    entry_price=entry_price,
                    current_temp=current.temp_c,
                    daily_tmax=daily_tmax,
                    win=win,
                    pnl=pnl,
                    reason=(
                        "after 13:00 local: N/NNE wind >=25 km/h with BKN/OVC; "
                        "virtual bet expects next integer strike to stay capped"
                    ),
                )
            )
            fired_dates.add(current.local_date)
    return cards


def replay_wellington_post_peak_cap_guard(
    icao: str,
    hourly: list[HourlyObservation],
    daily: dict[str, float],
    entry_price: float,
) -> list[VirtualCard]:
    cards: list[VirtualCard] = []
    fired_dates: set[str] = set()
    day_max_so_far: dict[str, float] = {}
    for current in hourly:
        previous_day_max = day_max_so_far.get(current.local_date)
        day_max_so_far[current.local_date] = max(previous_day_max if previous_day_max is not None else current.temp_c, current.temp_c)
        if current.local_date in fired_dates:
            continue
        if _is_wellington_post_peak_cap_guard(current, previous_day_max):
            strike = _next_integer_strike(current.temp_c)
            daily_tmax = daily.get(current.local_date)
            win, pnl = _settle("BUY_NO", strike, daily_tmax, entry_price)
            cards.append(
                VirtualCard(
                    strategy="Wellington Post-Peak Cap Guard",
                    icao=icao,
                    local_date=current.local_date,
                    local_time=current.local_dt.strftime("%H:%M"),
                    action="BUY_NO",
                    strike=strike,
                    entry_price=entry_price,
                    current_temp=current.temp_c,
                    daily_tmax=daily_tmax,
                    win=win,
                    pnl=pnl,
                    reason=(
                        "after 15:00 local: N/NNE wind >=25 km/h with BKN/OVC; "
                        "skip if the next integer strike was already tagged earlier"
                    ),
                )
            )
            fired_dates.add(current.local_date)
    return cards


def _summarize(strategy_name: str, cards: list[VirtualCard], entry_price: float) -> dict[str, object]:
    settled = [card for card in cards if card.win is not None and card.pnl is not None]
    wins = sum(1 for card in settled if card.win)
    losses = len(settled) - wins
    total_pnl = sum(float(card.pnl or 0.0) for card in settled)
    capital = len(settled) * entry_price
    winrate = (wins / len(settled) * 100.0) if settled else 0.0
    roi = (total_pnl / capital * 100.0) if capital else 0.0
    return {
        "strategy": strategy_name,
        "cards": len(cards),
        "settled": len(settled),
        "wins": wins,
        "losses": losses,
        "winrate_pct": winrate,
        "roi_pct": roi,
        "total_pnl_units": total_pnl,
        "examples": cards[:5],
        "loss_examples": [card for card in cards if card.win is False][:5],
    }


def _format_card(card: VirtualCard) -> str:
    result = "WIN" if card.win else "LOSS" if card.win is False else "PENDING"
    tmax = "n/a" if card.daily_tmax is None else f"{card.daily_tmax:.1f}°C"
    return (
        f"{card.local_date} {card.local_time} {card.icao} {card.action} "
        f"{card.strike:.0f}°C @ {card.entry_price:.0%} | temp={card.current_temp:.1f}°C "
        f"| tmax={tmax} | {result}"
    )


def _brutal_read(summary: dict[str, object]) -> str:
    strategy = str(summary["strategy"])
    losses = summary.get("loss_examples") or []
    if strategy == "Wellington Post-Peak Cap Guard":
        if not losses:
            return "Clean guarded cap slice: post-peak cloud/wind cap held after the next integer had not yet been tagged."
        return "Guard removes the early already-tagged failures, but remaining losses are late rebounds that still punch through the next integer."
    if strategy == "Wellington Wind Cap":
        if not losses:
            return "Clean cap filter in this archive slice: when it fired, N/NNE ventilation plus BKN/OVC usually killed the next integer breakout."
        return "Losses are mainly timing failures: the cap often fires after the day has already tagged the next integer, or before a later rebound punches through despite BKN/OVC."
    if not losses:
        return "Clean breakout filter in this archive slice: dry mixing under clear sky converted fake plateaus into next-integer tags."
    return "Losses came from false dry-mixing reads: wind/dew improved, but the remaining solar window was too short or the next integer was already too far above current temp."


def run_backtest(entry_price: float = DEFAULT_ENTRY_PRICE) -> list[dict[str, object]]:
    jobs = [
        (
            "NZWN",
            "Wellington Post-Peak Cap Guard",
            ANALYSIS_DIR / "NZWN_hourly_archive.csv",
            ANALYSIS_DIR / "NZWN_daily_max_series.csv",
            replay_wellington_post_peak_cap_guard,
        ),
        (
            "NZWN",
            "Wellington Wind Cap",
            ANALYSIS_DIR / "NZWN_hourly_archive.csv",
            ANALYSIS_DIR / "NZWN_daily_max_series.csv",
            replay_wind_cap,
        ),
        (
            "EFHK",
            "Coastal False Cap",
            ANALYSIS_DIR / "EFHK_hourly_archive.csv",
            ANALYSIS_DIR / "EFHK_daily_max_series.csv",
            replay_false_cap,
        ),
    ]
    summaries = []
    for icao, strategy_name, hourly_path, daily_path, replay_fn in jobs:
        if not hourly_path.exists() or not daily_path.exists():
            summaries.append(
                {
                    "strategy": strategy_name,
                    "cards": 0,
                    "settled": 0,
                    "wins": 0,
                    "losses": 0,
                    "winrate_pct": 0.0,
                    "roi_pct": 0.0,
                    "total_pnl_units": 0.0,
                    "examples": [],
                    "loss_examples": [],
                    "missing": f"missing {hourly_path if not hourly_path.exists() else daily_path}",
                }
            )
            continue
        hourly = _read_hourly(hourly_path)
        daily = _read_daily(daily_path)
        cards = replay_fn(icao, hourly, daily, entry_price)
        summaries.append(_summarize(strategy_name, cards, entry_price))
    return summaries


def print_report(summaries: Iterable[dict[str, object]]) -> None:
    for summary in summaries:
        print(f"*   **Strategy Name:** {summary['strategy']}")
        if summary.get("missing"):
            print(f"*   **Total Virtual Cards Fired:** 0")
            print(f"*   **Winrate (%):** 0.0%")
            print(f"*   **Expected ROI (assuming 40c average entry):** 0.0%")
            print(f"*   **Brutal Read:** BLOCKED: {summary['missing']}")
            print()
            continue
        print(f"*   **Total Virtual Cards Fired:** {summary['cards']} ({summary['settled']} settled)")
        print(f"*   **Winrate (%):** {float(summary['winrate_pct']):.1f}%")
        print(f"*   **Expected ROI (assuming 40c average entry):** {float(summary['roi_pct']):+.1f}%")
        print(f"*   **Brutal Read:** {_brutal_read(summary)}")
        examples = summary.get("examples") or []
        if examples:
            print("*   **Sample Cards:**")
            for card in examples:
                print(f"    - {_format_card(card)}")
        losses = summary.get("loss_examples") or []
        if losses:
            print("*   **Loss Examples:**")
            for card in losses:
                print(f"    - {_format_card(card)}")
        print()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Backtest Polymeteo physical filters against hourly archives.")
    parser.add_argument("--entry-price", type=float, default=DEFAULT_ENTRY_PRICE, help="Flat virtual entry price, default 0.40.")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    print_report(run_backtest(entry_price=float(args.entry_price)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
