from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from polymeteo_unified import STATIONS
from trading.project_trade_feed import load_trade_feed
from sources.project_wu_history_confirm import (
    build_wu_resolution_audit_rows,
    refresh_wu_history_confirm_cache,
    write_wu_resolution_audit_outputs,
)


REPORTS_DIR = Path("reports/analysis")
CSV_PATH = REPORTS_DIR / "wu_resolution_audit_matrix.csv"
REPORT_PATH = REPORTS_DIR / "wu_resolution_audit_report.md"


def main() -> int:
    target_date = sys.argv[1] if len(sys.argv) > 1 else datetime.now(timezone.utc).strftime("%Y-%m-%d")
    target_dates = {icao: target_date for icao in STATIONS}
    cache = refresh_wu_history_confirm_cache(
        STATIONS,
        state={},
        target_date_by_icao=target_dates,
        force_refresh=True,
        cache_ttl_minutes=0,
    )
    trade_feed = load_trade_feed()
    rows = build_wu_resolution_audit_rows(
        STATIONS,
        trade_feed,
        confirm_cache=cache,
        target_date_by_icao=target_dates,
    )
    write_wu_resolution_audit_outputs(
        rows,
        csv_path=CSV_PATH,
        report_path=REPORT_PATH,
        target_label=target_date,
    )
    print(f"Wrote {len(rows)} audit rows to {CSV_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
