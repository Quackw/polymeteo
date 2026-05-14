#!/usr/bin/env python3
from __future__ import annotations

"""Run the local Seattle/KSEA shadow evidence refresh pack.

This is research-only. It refreshes local evidence files and readiness reports,
but it does not enable trade alerts, execution, pushes, or server deploy.
"""

import argparse
import csv
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from project_paths import BASE_DIR
from scripts.asian_history_scraper import month_start as iem_month_start
from scripts.asian_history_scraper import run_backfill
from scripts.audit_city_trade_bases import build_outputs as build_trade_base_audit
from scripts.build_seattle_readiness import (
    DAILY_PATH,
    HOURLY_PATH,
    PASSPORT_PATH,
    SHADOW_JOURNAL_PATH,
    WU_WEB_PROBE_PATH,
    build_outputs as build_readiness_outputs,
)
from scripts.probe_seattle_wu_web_settlement import run_probe
from scripts.refresh_seattle_market_history import DEFAULT_SINCE_DATE, REFRESH_CSV_PATH, refresh_seattle_market_history
from scripts.update_seattle_shadow_journal import update_shadow_journal


REPORT_PATH = BASE_DIR / "reports" / "analysis" / "seattle_local_shadow_refresh.md"
DEFAULT_HISTORY_START_DATE = date(2023, 1, 1)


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
    history = summary["daily"]
    hourly = summary["hourly"]
    market = summary["market_refresh"]
    probe = summary["wu_probe"]
    journal = summary["journal"]
    return "\n".join(
        [
            "# Seattle Local Shadow Refresh",
            "",
            f"- Generated: `{datetime.now(timezone.utc).isoformat(timespec='seconds')}`.",
            "- Scope: local evidence only; no server deploy, no alerts, no execution.",
            f"- KSEA request range: `{summary['history_start']}` to `{summary['end_date']}`.",
            f"- KSEA hourly rows: `{hourly['rows']}`.",
            f"- KSEA daily rows: `{history['rows']}`; range `{history['first_date']}` to `{history['latest_date']}`.",
            f"- Market rows after since-date: `{market.get('rows_after_since', 0)}`; latest `{market.get('latest_after_since', '')}`; cache `{str(market.get('used_cached_events', False)).lower()}`.",
            f"- WU-web probe: rows `{probe.get('rows', 0)}`; market vs WU-web `{probe.get('market_wu_web_matches', 0)}/{probe.get('market_wu_web_sample', 0)}` = `{probe.get('market_wu_web_rate', 0.0)}`.",
            f"- Shadow journal: `{journal.get('status')}`; entries `{journal.get('entries', 0)}`; market vs WU-web `{journal.get('market_wu_web_matches', 0)}/{journal.get('market_wu_web_sample', 0)}` = `{journal.get('market_wu_web_match_rate', 0.0)}`; forward snapshots `{journal.get('forward_snapshot_entries', 0)}`.",
            f"- Readiness passport: `{PASSPORT_PATH}`.",
            f"- Trade-base audit: `{summary['trade_audit_report']}`.",
            "",
            "Decision:",
            "",
            "- Seattle stays `shadow/research only` until forward forecast/live/market snapshots are collected and manually reviewed.",
            "- WU-web KSEA whole-degree Fahrenheit is settlement truth; IEM/KSEA is support/QM context.",
            "",
        ]
    )


def refresh_pack(
    *,
    end_date: date,
    history_start_date: date,
    full_history: bool,
    market_since_date: date,
    journal_limit: Optional[int],
    skip_ksea: bool,
    ksea_delay_sec: float,
    ksea_jitter_sec: float,
) -> Dict[str, Any]:
    history_start = history_start_date if full_history else iem_month_start(end_date)
    if not skip_ksea:
        run_backfill(
            ["KSEA"],
            history_start,
            end_date,
            ksea_delay_sec,
            ksea_jitter_sec,
            False,
            refresh_current_month=True,
        )

    market_summary = refresh_seattle_market_history(since_date=market_since_date)
    probe_summary = run_probe(limit=journal_limit)
    journal_summary = update_shadow_journal(limit=journal_limit)
    readiness_outputs = build_readiness_outputs()
    audit_outputs = build_trade_base_audit()

    summary: Dict[str, Any] = {
        "end_date": end_date.isoformat(),
        "history_start": history_start.isoformat(),
        "full_history": full_history,
        "hourly": csv_summary(HOURLY_PATH, date_field="timestamp_utc"),
        "daily": csv_summary(DAILY_PATH),
        "market_refresh": {**market_summary, **csv_summary(REFRESH_CSV_PATH, date_field="contract_date_iso")},
        "wu_probe": {**probe_summary, **csv_summary(WU_WEB_PROBE_PATH)},
        "journal": journal_summary,
        "shadow_journal": csv_summary(SHADOW_JOURNAL_PATH),
        "passport": readiness_outputs["passport"],
        "trade_audit_report": audit_outputs["report"],
    }
    REPORT_PATH.write_text(render_report(summary), encoding="utf-8")
    summary["report"] = REPORT_PATH
    return summary


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Refresh local Seattle shadow evidence without enabling alerts or trading.")
    parser.add_argument("--end-date", type=parse_date, default=datetime.now(timezone.utc).date())
    parser.add_argument("--history-start-date", type=parse_date, default=DEFAULT_HISTORY_START_DATE)
    parser.add_argument("--full-history", action="store_true", help="Refresh KSEA from --history-start-date instead of only current month.")
    parser.add_argument("--market-since-date", type=parse_date, default=DEFAULT_SINCE_DATE)
    parser.add_argument("--journal-limit", type=int, default=120, help="Update the latest N market closeouts; use 0 for all.")
    parser.add_argument("--skip-ksea", action="store_true", help="Skip KSEA/IEM support refresh.")
    parser.add_argument("--ksea-delay-sec", type=float, default=0.0)
    parser.add_argument("--ksea-jitter-sec", type=float, default=0.0)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    journal_limit = None if int(args.journal_limit or 0) <= 0 else int(args.journal_limit)
    summary = refresh_pack(
        end_date=args.end_date,
        history_start_date=args.history_start_date,
        full_history=bool(args.full_history),
        market_since_date=args.market_since_date,
        journal_limit=journal_limit,
        skip_ksea=bool(args.skip_ksea),
        ksea_delay_sec=float(args.ksea_delay_sec),
        ksea_jitter_sec=float(args.ksea_jitter_sec),
    )
    journal = summary["journal"]
    print(
        "Seattle local shadow refresh OK: "
        f"ksea_latest={summary['daily']['latest_date']} "
        f"market_latest={summary['market_refresh'].get('latest_after_since', '')} "
        f"journal={journal.get('status')} "
        f"forward={journal.get('forward_snapshot_entries', 0)}"
    )
    print(f"report: {summary['report']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
