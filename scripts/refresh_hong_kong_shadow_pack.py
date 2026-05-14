#!/usr/bin/env python3
from __future__ import annotations

"""Run the local Hong Kong shadow evidence refresh pack.

This is intentionally research-only. It refreshes local evidence files and
readiness reports, but does not enable trade alerts or execution.
"""

import argparse
import csv
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from project_paths import BASE_DIR
from scripts.asian_history_scraper import month_start as iem_month_start
from scripts.asian_history_scraper import run_backfill
from scripts.audit_city_trade_bases import build_outputs as build_trade_base_audit
from scripts.build_hong_kong_readiness import (
    HKA_DAILY_PATH,
    HKO_DAILY_PATH,
    PASSPORT_PATH,
    SHADOW_JOURNAL_PATH,
    SOURCE_COMPARISON_PATH,
    VHHH_DAILY_PATH,
    VHHH_HOURLY_PATH,
    build_outputs as build_readiness_outputs,
)
from scripts.refresh_hong_kong_hko_history import refresh_hong_kong_hko_history
from scripts.refresh_hong_kong_market_history import DEFAULT_SINCE_DATE, REFRESH_CSV_PATH, refresh_hong_kong_market_history
from scripts.update_hong_kong_shadow_journal import update_shadow_journal


REPORT_PATH = BASE_DIR / "reports" / "analysis" / "hong_kong_local_shadow_refresh.md"
DEFAULT_HISTORY_START_DATE = date(2015, 1, 1)


def parse_date(value: str) -> date:
    return datetime.strptime(value, "%Y-%m-%d").date()


def read_csv(path: Path) -> List[Dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def csv_summary(path: Path, *, date_field: str = "local_date") -> Dict[str, Any]:
    rows = read_csv(path)
    dates = sorted(str(row.get(date_field) or "") for row in rows if row.get(date_field))
    return {
        "path": path,
        "rows": len(rows),
        "first_date": dates[0] if dates else "",
        "latest_date": dates[-1] if dates else "",
    }


def render_report(summary: Dict[str, Any]) -> str:
    hko = summary["hko_daily"]
    hka = summary["hka_daily"]
    vhhh_hourly = summary["vhhh_hourly"]
    vhhh_daily = summary["vhhh_daily"]
    market = summary["market_refresh"]
    journal = summary["journal"]
    return "\n".join(
        [
            "# Hong Kong Local Shadow Refresh",
            "",
            f"- Generated: `{datetime.now(timezone.utc).isoformat(timespec='seconds')}`.",
            "- Scope: local evidence only; no server deploy, no alerts, no execution.",
            f"- HKO request range: `{summary['hko_start']}` to `{summary['end_date']}`.",
            f"- HKO settlement rows: `{hko['rows']}`; range `{hko['first_date']}` to `{hko['latest_date']}`.",
            f"- HKA comparator rows: `{hka['rows']}`; range `{hka['first_date']}` to `{hka['latest_date']}`.",
            f"- VHHH hourly rows: `{vhhh_hourly['rows']}`.",
            f"- VHHH daily rows: `{vhhh_daily['rows']}`; range `{vhhh_daily['first_date']}` to `{vhhh_daily['latest_date']}`.",
            f"- Market rows after since-date: `{market.get('rows_after_since', 0)}`; latest `{market.get('latest_after_since', '')}`; cache `{str(market.get('used_cached_events', False)).lower()}`.",
            f"- Shadow journal: `{journal.get('status')}`; entries `{journal.get('entries', 0)}`; market vs HKO `{journal.get('market_hko_matches', 0)}/{journal.get('market_hko_sample', 0)}` = `{journal.get('market_hko_match_rate', 0.0)}`; forward snapshots `{journal.get('forward_snapshot_entries', 0)}`.",
            f"- Readiness passport: `{PASSPORT_PATH}`.",
            f"- Trade-base audit: `{summary['trade_audit_report']}`.",
            "",
            "Decision:",
            "",
            "- Hong Kong stays `shadow/research only` until forward forecast/live/market snapshots are collected and manually reviewed.",
            "- HKO Daily Extract is settlement truth; VHHH/HKA remains support/QM context only.",
            "",
        ]
    )


def refresh_pack(
    *,
    end_date: date,
    history_start_date: date,
    recent_days: int,
    full_history: bool,
    market_since_date: date,
    skip_vhhh: bool,
    vhhh_delay_sec: float,
    vhhh_jitter_sec: float,
) -> Dict[str, Any]:
    hko_start = history_start_date if full_history else max(history_start_date, end_date - timedelta(days=max(1, recent_days)))
    hko_summary = refresh_hong_kong_hko_history(start=hko_start, end=end_date, merge_existing=True)

    if not skip_vhhh:
        vhhh_start = history_start_date if full_history else iem_month_start(end_date)
        run_backfill(
            ["VHHH"],
            vhhh_start,
            end_date,
            vhhh_delay_sec,
            vhhh_jitter_sec,
            False,
            refresh_current_month=True,
        )

    market_summary = refresh_hong_kong_market_history(since_date=market_since_date)
    journal_summary = update_shadow_journal()
    readiness_outputs = build_readiness_outputs()
    audit_outputs = build_trade_base_audit()

    summary: Dict[str, Any] = {
        "end_date": end_date.isoformat(),
        "hko_start": hko_start.isoformat(),
        "full_history": full_history,
        "hko_refresh": hko_summary,
        "hko_daily": csv_summary(HKO_DAILY_PATH),
        "hka_daily": csv_summary(HKA_DAILY_PATH),
        "vhhh_hourly": csv_summary(VHHH_HOURLY_PATH, date_field="timestamp_utc"),
        "vhhh_daily": csv_summary(VHHH_DAILY_PATH),
        "source_comparison": csv_summary(SOURCE_COMPARISON_PATH),
        "market_refresh": {**market_summary, **csv_summary(REFRESH_CSV_PATH, date_field="contract_date_iso")},
        "journal": journal_summary,
        "shadow_journal": csv_summary(SHADOW_JOURNAL_PATH),
        "passport": readiness_outputs["passport"],
        "trade_audit_report": audit_outputs["report"],
    }
    REPORT_PATH.write_text(render_report(summary), encoding="utf-8")
    summary["report"] = REPORT_PATH
    return summary


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Refresh local Hong Kong shadow evidence without enabling alerts or trading.")
    parser.add_argument("--end-date", type=parse_date, default=datetime.now(timezone.utc).date())
    parser.add_argument("--history-start-date", type=parse_date, default=DEFAULT_HISTORY_START_DATE)
    parser.add_argument("--recent-days", type=int, default=21)
    parser.add_argument("--full-history", action="store_true", help="Refresh HKO and VHHH from --history-start-date instead of recent local days.")
    parser.add_argument("--market-since-date", type=parse_date, default=DEFAULT_SINCE_DATE)
    parser.add_argument("--skip-vhhh", action="store_true", help="Skip VHHH/IEM support refresh.")
    parser.add_argument("--vhhh-delay-sec", type=float, default=0.0)
    parser.add_argument("--vhhh-jitter-sec", type=float, default=0.0)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    summary = refresh_pack(
        end_date=args.end_date,
        history_start_date=args.history_start_date,
        recent_days=args.recent_days,
        full_history=bool(args.full_history),
        market_since_date=args.market_since_date,
        skip_vhhh=bool(args.skip_vhhh),
        vhhh_delay_sec=float(args.vhhh_delay_sec),
        vhhh_jitter_sec=float(args.vhhh_jitter_sec),
    )
    journal = summary["journal"]
    print(
        "Hong Kong local shadow refresh OK: "
        f"hko_latest={summary['hko_daily']['latest_date']} "
        f"vhhh_daily_latest={summary['vhhh_daily']['latest_date']} "
        f"market_latest={summary['market_refresh'].get('latest_after_since', '')} "
        f"journal={journal.get('status')} "
        f"forward={journal.get('forward_snapshot_entries', 0)}"
    )
    print(f"report: {summary['report']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
