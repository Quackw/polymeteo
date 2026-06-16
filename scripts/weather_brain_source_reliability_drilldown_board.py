#!/usr/bin/env python3
"""Source reliability drilldown for blocked/noisy weather-brain cities.

Read-only root-cause board for source reliability and Telegram safety. It does
not change source policy, forecast logic, trading logic, Telegram sends, live
flags, or risk limits.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.source_brain_policy import SOURCE_REGISTRY_JSON, source_registry_entry  # noqa: E402
from scripts.weather_brain_source_detail import source_detail  # noqa: E402
from scripts.weather_brain_source_context_repairs import (  # noqa: E402,F401
    post_peak_closeout_repair_detail,
    preview_policy_detail,
    taf_conflict_repair_detail,
)
from scripts.weather_brain_current_flow_block import current_flow_block_detail  # noqa: E402
from scripts.weather_brain_hard_source_diagnostic import hard_source_diagnostic  # noqa: E402
from scripts.weather_brain_nowcast_repair import nowcast_repair_detail  # noqa: E402,F401
from scripts.weather_brain_source_lane_exposure import lane_exposure_detail  # noqa: E402
from scripts.weather_brain_source_replay_priority import (  # noqa: E402,F401
    source_repair_priority_item,
    source_replay_priority,
    source_replay_queue,
)
from scripts.weather_brain_source_replay_detail import (  # noqa: E402,F401
    replay_evidence_detail,
    replay_operator_detail,
)
from scripts.weather_brain_source_policy_context import (  # noqa: E402,F401
    policy_artifact_detail,
    settlement_status_for_icao,
)
from scripts.weather_brain_source_resolution import resolution_detail  # noqa: E402
from scripts.weather_brain_source_root_cause import root_cause  # noqa: E402
from scripts.weather_brain_source_split_journal import (  # noqa: E402,F401
    add_source_split_backfill_samples,
    add_source_split_sample,
    observed_source_split_sample,
    read_source_split_journal,
    source_split_sample_from_backtest_snapshot,
    write_source_split_journal,
)
from scripts.weather_brain_source_split_durability import observed_source_split_durable_detail  # noqa: E402
from scripts.weather_brain_source_split_detail import observed_source_split_detail  # noqa: E402
from scripts.weather_brain_source_reliability_outputs import (  # noqa: E402,F401
    CSV_FIELDS,
    render_markdown,
    write_outputs as write_source_reliability_outputs,
)
from scripts.weather_brain_source_reliability_candidates import (  # noqa: E402,F401
    collect_source_candidates,
    runtime_repair_next_action_detail,
)
from scripts.weather_brain_source_reliability_drilldown_support import (  # noqa: E402
    build_payload as build_source_reliability_payload,
)
from scripts.weather_brain_source_reliability_summary import build_source_reliability_summary  # noqa: E402
from scripts.weather_brain_source_reliability_io import (  # noqa: E402,F401
    by_icao,
    csv_icaos,
    now_utc,
    read_csv_rows,
    read_json,
    rows,
    rows_by_icao_multi,
    safe_float,
    source_truth_by_name,
)


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
CALIBRATION_JSON = ANALYSIS_DIR / "weather_brain_calibration_source_scoring_board.json"
SOURCE_RESPONSE_JSON = ANALYSIS_DIR / "source_response_integrity_audit.json"
SOURCE_CONFLICT_JSON = ANALYSIS_DIR / "source_conflict_resolution_board.json"
SOURCE_TRUTH_JSON = ANALYSIS_DIR / "source_truth_scoreboard.json"
SETTLEMENT_JSON = ANALYSIS_DIR / "polymarket_settlement_source_audit.json"
TG_BLOCKER_JSON = ANALYSIS_DIR / "weather_brain_telegram_blocker_board.json"
INTRADAY_REPLAY_JSON = ANALYSIS_DIR / "weather_brain_intraday_replay.json"
PAPER_SIM_JSON = ANALYSIS_DIR / "weather_brain_paper_trade_simulator.json"
STRICT_SIGNAL_JSON = ANALYSIS_DIR / "weather_brain_strict_paper_signal_board.json"
CITY_TIMING_JSON = ANALYSIS_DIR / "weather_brain_city_entry_timing_board.json"
SOURCE_REPAIR_PROGRESS_JSON = ANALYSIS_DIR / "source_runtime_repair_progress.json"
SOURCE_REPAIR_WORKLIST_JSON = ANALYSIS_DIR / "source_runtime_repair_worklist.json"
SOURCE_REPAIR_CLEARANCE_JSON = ANALYSIS_DIR / "source_runtime_repair_clearance_review.json"
POSITIONING_CSV = ANALYSIS_DIR / "current_positioning_matrix.csv"
CITY_STATUS_CSV = ANALYSIS_DIR / "city_status_matrix.csv"
READINESS_CSV = ANALYSIS_DIR / "confidence_activation_readiness.csv"
PROMOTION_REVIEW_CSV = ANALYSIS_DIR / "city_promotion_review.csv"
MATURITY_REPORT_CSV = ANALYSIS_DIR / "city_maturity_report.csv"
BACKTEST_SNAPSHOT_DIR = BASE_DIR / "data" / "backtest_snapshots"
SOURCE_SPLIT_BACKFILL_MAX_FILES = 14
OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_source_reliability_drilldown_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_source_reliability_drilldown_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_source_reliability_drilldown_board.csv"
SOURCE_SPLIT_JOURNAL_JSON = ANALYSIS_DIR / "weather_brain_source_split_evidence_journal.json"

def build_payload(
    *,
    calibration_json: Path = CALIBRATION_JSON,
    source_response_json: Path = SOURCE_RESPONSE_JSON,
    source_conflict_json: Path = SOURCE_CONFLICT_JSON,
    source_truth_json: Path = SOURCE_TRUTH_JSON,
    settlement_json: Path = SETTLEMENT_JSON,
    tg_blocker_json: Path = TG_BLOCKER_JSON,
    intraday_replay_json: Path = INTRADAY_REPLAY_JSON,
    paper_sim_json: Path = PAPER_SIM_JSON,
    strict_signal_json: Path = STRICT_SIGNAL_JSON,
    city_timing_json: Path = CITY_TIMING_JSON,
    source_repair_progress_json: Path | None = None,
    source_repair_worklist_json: Path | None = None,
    source_repair_clearance_json: Path | None = None,
    positioning_csv: Path = POSITIONING_CSV,
    city_status_csv: Path = CITY_STATUS_CSV,
    readiness_csv: Path = READINESS_CSV,
    promotion_review_csv: Path = PROMOTION_REVIEW_CSV,
    maturity_report_csv: Path = MATURITY_REPORT_CSV,
    source_registry_json: Path = SOURCE_REGISTRY_JSON,
    source_split_journal_json: Path | None = None,
    write_source_split_journal_enabled: bool = False,
    backtest_snapshot_dir: Path | None = None,
    source_split_backfill_enabled: bool = False,
    source_split_backfill_max_files: int = SOURCE_SPLIT_BACKFILL_MAX_FILES,
    source_split_backfill_icaos: set[str] | None = None,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    return build_source_reliability_payload(
        calibration_json=calibration_json,
        source_response_json=source_response_json,
        source_conflict_json=source_conflict_json,
        source_truth_json=source_truth_json,
        settlement_json=settlement_json,
        tg_blocker_json=tg_blocker_json,
        intraday_replay_json=intraday_replay_json,
        paper_sim_json=paper_sim_json,
        strict_signal_json=strict_signal_json,
        city_timing_json=city_timing_json,
        source_repair_progress_json=source_repair_progress_json,
        source_repair_worklist_json=source_repair_worklist_json,
        source_repair_clearance_json=source_repair_clearance_json,
        positioning_csv=positioning_csv,
        city_status_csv=city_status_csv,
        readiness_csv=readiness_csv,
        promotion_review_csv=promotion_review_csv,
        maturity_report_csv=maturity_report_csv,
        source_registry_json=source_registry_json,
        source_split_journal_json=source_split_journal_json,
        write_source_split_journal_enabled=write_source_split_journal_enabled,
        backtest_snapshot_dir=backtest_snapshot_dir,
        source_split_backfill_enabled=source_split_backfill_enabled,
        source_split_backfill_max_files=source_split_backfill_max_files,
        source_split_backfill_icaos=source_split_backfill_icaos,
        generated_at_utc=generated_at_utc,
    )


def write_outputs(payload: Mapping[str, Any]) -> None:
    write_source_reliability_outputs(
        payload,
        output_json=OUTPUT_JSON,
        output_md=OUTPUT_MD,
        output_csv=OUTPUT_CSV,
        csv_fields=CSV_FIELDS,
    )


def run_weather_brain_source_reliability_drilldown_board() -> dict[str, Any]:
    payload = build_payload(
        source_repair_progress_json=SOURCE_REPAIR_PROGRESS_JSON,
        source_repair_worklist_json=SOURCE_REPAIR_WORKLIST_JSON,
        source_repair_clearance_json=SOURCE_REPAIR_CLEARANCE_JSON,
        source_split_journal_json=SOURCE_SPLIT_JOURNAL_JSON,
        write_source_split_journal_enabled=True,
    )
    write_outputs(payload)
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--backfill-source-split",
        action="store_true",
        help="Also backfill source-split evidence from recent data/backtest_snapshots files.",
    )
    parser.add_argument(
        "--backfill-max-files",
        type=int,
        default=SOURCE_SPLIT_BACKFILL_MAX_FILES,
        help="Maximum recent backtest snapshot files to scan when --backfill-source-split is enabled.",
    )
    parser.add_argument(
        "--backfill-icaos",
        default="",
        help="Comma-separated ICAOs to backfill. Defaults to current candidate/high-risk ICAOs.",
    )
    args = parser.parse_args()
    backfill_icaos = {
        item.strip().upper()
        for item in str(args.backfill_icaos or "").replace(";", ",").split(",")
        if item.strip()
    }
    payload = build_payload(
        source_repair_progress_json=SOURCE_REPAIR_PROGRESS_JSON,
        source_repair_worklist_json=SOURCE_REPAIR_WORKLIST_JSON,
        source_repair_clearance_json=SOURCE_REPAIR_CLEARANCE_JSON,
        source_split_journal_json=SOURCE_SPLIT_JOURNAL_JSON,
        write_source_split_journal_enabled=True,
        backtest_snapshot_dir=BACKTEST_SNAPSHOT_DIR if args.backfill_source_split else None,
        source_split_backfill_enabled=args.backfill_source_split,
        source_split_backfill_max_files=args.backfill_max_files,
        source_split_backfill_icaos=backfill_icaos or None,
    )
    write_outputs(payload)
    print(json.dumps(payload.get("summary", {}), ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
