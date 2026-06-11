#!/usr/bin/env python3
from __future__ import annotations

"""
Timezone and liquidity profiler for Polymeteo weather markets.

This script is read-only. It fetches current Polymarket Gamma snapshots for the
tracked ICAO universe and groups liquidity by Kyiv-relative trading timezone.
"""

import argparse
import json
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.quant_intel.liquidity_event_matching import event_matches_city_date, normalize_market_kind
from scripts.quant_intel.liquidity_universe import (
    CITY_SLUGS,
    TIMEZONE_GROUPS,
    LiveMarketQuote,
    QuantMarketSnapshot,
    classify_phase,
    group_for_icao,
    local_time_for_offset,
)
from scripts.quant_intel.liquidity_market_quotes import (
    append_market_snapshot_rows,
    build_market_snapshot_rows,
    discover_gamma_weather_event,
    fetch_current_open_market,
    fetch_gamma_market_snapshot,
    fetch_live_market_quote,
    get_cached_market_quote,
    poll_market_quotes_once,
    safe_float,
    start_market_quote_background_poller,
    write_market_snapshot_from_quotes,
)


def profile_liquidity(
    *,
    now_utc: Optional[datetime] = None,
    sleep_sec: float = 0.25,
    fetcher: Optional[Callable[[str], Optional[str]]] = None,
) -> Dict[str, Any]:
    now_utc = now_utc or datetime.now(timezone.utc)
    rows: List[Dict[str, Any]] = []
    totals: Dict[str, Dict[str, float]] = {
        group_name: {"liquidity": 0.0, "volume_24h": 0.0, "markets": 0.0}
        for group_name in TIMEZONE_GROUPS
    }

    ordered_icaos: List[str] = []
    for _, icaos in TIMEZONE_GROUPS.values():
        ordered_icaos.extend(icaos)

    for index, icao in enumerate(ordered_icaos):
        city_slug = CITY_SLUGS[icao]
        group_name, offset = group_for_icao(icao)
        local_dt = local_time_for_offset(now_utc, offset)
        local_target_date = local_dt.date()
        snapshot = fetch_current_open_market(
            icao=icao,
            city_slug=city_slug,
            now_utc=now_utc,
            target_dates=(local_target_date, local_target_date + timedelta(days=1)),
            fetcher=fetcher,
        )
        liquidity = snapshot.liquidity
        volume_24h = snapshot.volume_24h
        if group_name in totals and snapshot.ok:
            totals[group_name]["liquidity"] += float(liquidity or 0.0)
            totals[group_name]["volume_24h"] += float(volume_24h or 0.0)
            totals[group_name]["markets"] += 1.0
        rows.append(
            {
                "city": f"{city_slug} ({icao})",
                "icao": icao,
                "group": group_name,
                "offset_vs_kyiv": offset,
                "local_time": local_dt.strftime("%Y-%m-%d %H:%M"),
                "phase": classify_phase(local_dt),
                "liquidity": liquidity,
                "volume_24h": volume_24h,
                "status": "OK" if snapshot.ok else f"ERR:{snapshot.error}",
                "event_url": snapshot.event_url,
            }
        )
        if sleep_sec and index < len(ordered_icaos) - 1:
            time.sleep(max(0.0, sleep_sec))

    return {
        "generated_at_utc": now_utc.isoformat(),
        "operator_timezone": "Europe/Kyiv",
        "rows": rows,
        "totals": totals,
    }


def _fmt_money(value: Any) -> str:
    number = safe_float(value)
    if number is None:
        return "n/a"
    return f"{number:,.0f}"


def _print_table(report: Mapping[str, Any]) -> None:
    rows = list(report.get("rows") or [])
    print("=" * 104)
    print("TIMEZONE & LIQUIDITY PROFILER | Polymeteo tracked weather markets | READ ONLY")
    print("=" * 104)
    print(f"{'City':<22} {'Group':<15} {'Offset':<8} {'Local Time':<17} {'Liquidity $':>13} {'24h Vol $':>11} {'Phase':<20} {'Status'}")
    print("-" * 104)
    for row in rows:
        print(
            f"{row['city']:<22} {row['group']:<15} {row['offset_vs_kyiv']:+d}h{'':<5} "
            f"{row['local_time']:<17} {_fmt_money(row.get('liquidity')):>13} "
            f"{_fmt_money(row.get('volume_24h')):>11} {row['phase']:<20} {row['status']}"
        )
    print("-" * 104)
    print(f"{'Gradation totals':<22} {'Liquidity $':>15} {'24h Volume $':>16} {'Markets':>10}")
    for group_name, totals in (report.get("totals") or {}).items():
        print(
            f"{group_name:<22} {_fmt_money(totals.get('liquidity')):>15} "
            f"{_fmt_money(totals.get('volume_24h')):>16} {int(totals.get('markets') or 0):>10}"
        )


def _parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Profile Polymarket liquidity by Kyiv-relative timezone group.")
    parser.add_argument("--sleep-sec", type=float, default=0.25, help="Delay between market fetches to avoid API spam.")
    parser.add_argument("--json", action="store_true", help="Print JSON instead of ASCII table.")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = _parse_args(argv)
    report = profile_liquidity(sleep_sec=args.sleep_sec)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        _print_table(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
