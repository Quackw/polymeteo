"""Input/backfill helpers for polymeteo_source_upgrade_package.

These helpers prepare source verification and freshness inputs for the nightly
source-upgrade orchestrator. They do not run the full package or change the
orchestrator entrypoint.
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict

from evidence.project_backtest_verification import (
    SOURCE_VERIFICATION_FILE,
    append_source_verification_row,
    load_source_verification_rows,
)
from evidence.project_source_verification import build_historical_source_verification_row
from scripts.build_source_freshness_reports import (
    SOURCE_SPECS as FRESHNESS_SOURCE_SPECS,
    build_local_signal_rows,
    derive_row_for_spec,
    read_runtime_sources,
    write_freshness_sla_spec,
    write_runtime_report,
    write_source_health_policy,
)
from scripts.polymeteo_backtest_post_analysis import (
    join_station_day_data,
    load_daily_stats,
    load_intraday_snapshots,
    load_station_thresholds,
    write_csv,
)
from scripts.polymeteo_source_upgrade_package_helpers import load_json_file
from scripts.polymeteo_source_upgrade_package_paths import (
    FRESHNESS_SLA_SPEC_PATH,
    RUNTIME_SOURCE_STATUS_REPORT_PATH,
    SOURCE_FRESHNESS_MATRIX_CSV_PATH,
    SOURCE_HEALTH_POLICY_PATH,
)
from scripts.polymeteo_temperature_calibration_analysis import load_station_peak_hours


def build_source_freshness_outputs(repo_root: Path, runtime_snapshot: Dict[str, object]) -> Dict[str, Path]:
    canonical_day_state = repo_root / "data" / "day_state.json"
    day_state = load_json_file(canonical_day_state if canonical_day_state.exists() else repo_root / "day_state.json")
    local_rows = build_local_signal_rows(day_state)
    runtime_sources = read_runtime_sources(runtime_snapshot)
    matrix_rows = [derive_row_for_spec(spec, runtime_sources, day_state, local_rows) for spec in FRESHNESS_SOURCE_SPECS]

    write_csv(repo_root / SOURCE_FRESHNESS_MATRIX_CSV_PATH, matrix_rows)
    write_source_health_policy(repo_root / SOURCE_HEALTH_POLICY_PATH)
    write_freshness_sla_spec(repo_root / FRESHNESS_SLA_SPEC_PATH)
    write_runtime_report(repo_root / RUNTIME_SOURCE_STATUS_REPORT_PATH, runtime_snapshot, matrix_rows, local_rows)
    return {
        "source_freshness_matrix": repo_root / SOURCE_FRESHNESS_MATRIX_CSV_PATH,
        "source_health_policy": repo_root / SOURCE_HEALTH_POLICY_PATH,
        "freshness_sla_spec": repo_root / FRESHNESS_SLA_SPEC_PATH,
        "runtime_source_status_report": repo_root / RUNTIME_SOURCE_STATUS_REPORT_PATH,
    }


def ensure_backfilled_verification_rows(repo_root: Path) -> Dict[str, int]:
    thresholds = load_station_thresholds(repo_root)
    city_lookup = {icao: icao for icao in thresholds}
    snapshot_rows = load_intraday_snapshots(repo_root)
    daily_rows = load_daily_stats(repo_root, city_lookup, thresholds)
    _, station_day_rows = join_station_day_data(snapshot_rows, daily_rows, thresholds)
    peak_hours = load_station_peak_hours(repo_root)
    existing_rows = load_source_verification_rows()
    existing_ids = {str(row.get("row_id")) for row in existing_rows if row.get("row_id")}

    appended = 0
    for row in station_day_rows:
        verification_row = build_historical_source_verification_row(
            row,
            peak_local=peak_hours.get(str(row.get("icao") or "")),
        )
        row_id = f"backfill:{verification_row.get('date_local')}:{verification_row.get('icao')}:{verification_row.get('issued_at_utc')}"
        if row_id in existing_ids:
            continue
        verification_row["row_id"] = row_id
        append_source_verification_row(verification_row, path=SOURCE_VERIFICATION_FILE)
        existing_ids.add(row_id)
        appended += 1
    return {
        "existing_before": len(existing_rows),
        "appended": appended,
        "total_after": len(existing_ids),
    }
