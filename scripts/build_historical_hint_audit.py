#!/usr/bin/env python3
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from forecast.project_historical_hint import (  # noqa: E402
    build_historical_hint_rows,
    render_backtest_support_audit,
    render_city_hist_pattern_map,
    render_historical_hint_calibration_report,
)
from trading.project_trade_feed import load_trade_feed  # noqa: E402
from scripts.polymeteo_backtest_post_analysis import write_csv  # noqa: E402


REPORTS_DIR = ROOT / "reports" / "analysis"
CALIBRATION_PATH = REPORTS_DIR / "historical_hint_calibration.md"
CASES_PATH = REPORTS_DIR / "historical_hint_cases.csv"
PATTERN_MAP_PATH = REPORTS_DIR / "city_hist_pattern_map.md"
BACKTEST_SUPPORT_AUDIT_PATH = REPORTS_DIR / "backtest_support_audit.md"


def build_historical_hint_audit(repo_root: Path = ROOT) -> dict[str, str]:
    payload = load_trade_feed()
    rows = build_historical_hint_rows(payload)

    write_csv(repo_root / CASES_PATH, rows)
    (repo_root / CALIBRATION_PATH).write_text(
        render_historical_hint_calibration_report(rows),
        encoding="utf-8",
    )
    (repo_root / PATTERN_MAP_PATH).write_text(
        render_city_hist_pattern_map(rows),
        encoding="utf-8",
    )
    (repo_root / BACKTEST_SUPPORT_AUDIT_PATH).write_text(
        render_backtest_support_audit(rows),
        encoding="utf-8",
    )

    return {
        "calibration_path": str(repo_root / CALIBRATION_PATH),
        "cases_path": str(repo_root / CASES_PATH),
        "pattern_map_path": str(repo_root / PATTERN_MAP_PATH),
        "backtest_support_audit_path": str(repo_root / BACKTEST_SUPPORT_AUDIT_PATH),
    }


def main() -> None:
    outputs = build_historical_hint_audit(ROOT)
    print(outputs["calibration_path"])
    print(outputs["cases_path"])
    print(outputs["pattern_map_path"])
    print(outputs["backtest_support_audit_path"])


if __name__ == "__main__":
    main()
