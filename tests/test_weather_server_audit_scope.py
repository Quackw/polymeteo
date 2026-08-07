from __future__ import annotations

import json
from pathlib import Path

from work.build_active_market_coverage_reconciliation import build, runtime_source_stations
from work.build_weather_core_data_integrity_audit import (
    HOT_LOOP_STALE_LIMIT_MINUTES,
    LIVE_LOOP_STALE_LIMIT_MINUTES,
    hot_loop_covers_hotlist,
    loop_integrity_warning_only,
    priority_board_identity_blockers,
    read_csv,
)


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_runtime_source_coverage_uses_full_day_state_not_sparse_contract() -> None:
    runtime = {
        "AAAA": {
            "date": "2026-07-30",
            "last_good_metar": {"source": "NOAA txt", "raw": "AAAA 301200Z"},
        },
        "BBBB": {
            "date": "2026-07-30",
            "last_source_qc_info": {"wu_present": True},
        },
        "NZWN": {
            "date": "2026-07-29",
            "last_good_metar_source": "metar_noaa",
        },
    }

    assert runtime_source_stations(runtime) == {"AAAA", "BBBB", "NZWN"}


def test_sparse_settlement_contract_does_not_break_operational_coverage(tmp_path: Path) -> None:
    outputs = tmp_path / "outputs"
    date = "2026-07-30"
    active_rows = [{"station": "AAAA"}, {"station": "BBBB"}]
    _write_json(outputs / f"polymarket_day_ladder_replay_{date}.json", {"rows": active_rows})
    _write_json(outputs / f"settlement_source_alignment_audit_{date}.json", {"rows": [{"station": "AAAA"}]})
    _write_json(outputs / f"weather_execution_snapshot_{date}.json", {"rows": []})
    _write_json(
        outputs / "weather_day_state_full_shadow.json",
        {
            "AAAA": {"date": date, "last_good_metar_source": "metar_noaa"},
            "BBBB": {"date": date, "last_source_qc_info": {"wu_present": True}},
        },
    )
    _write_json(tmp_path / "config" / "coverage_quarantine.json", {})

    report = build(tmp_path, outputs, date)

    assert report["summary"]["status"] == "PASS"
    assert report["summary"]["source_cities"] == 2
    assert report["summary"]["official_source_contract_cities"] == 1
    assert report["gaps"]["source_missing"] == []
    assert report["gaps"]["official_source_contract_missing"] == ["BBBB"]


def test_short_priority_board_is_not_a_global_coverage_failure() -> None:
    rows = [{"station": f"S{index:02d}", "date": "2026-07-30"} for index in range(12)]

    assert priority_board_identity_blockers(rows, station_count=12) == []
    assert priority_board_identity_blockers([], station_count=0) == ["pult empty"]


def test_integrity_audit_reads_large_paper_passports(tmp_path: Path) -> None:
    path = tmp_path / "journal.csv"
    payload = "x" * 200_000
    path.write_text(f"station,passport\nAAAA,{payload}\n", encoding="utf-8")

    rows = read_csv(path)

    assert rows == [{"station": "AAAA", "passport": payload}]


def test_bounded_integrity_warning_is_not_a_live_loop_failure() -> None:
    assert loop_integrity_warning_only({
        "status": "warning_integrity_incomplete",
        "failed_steps": [],
        "warning_steps": ["build_project_integrity_audit"],
    })
    assert not loop_integrity_warning_only({
        "status": "warning_integrity_incomplete",
        "failed_steps": ["refresh_market_quotes"],
        "warning_steps": ["build_project_integrity_audit"],
    })


def test_live_loop_staleness_allows_configured_ten_minute_cadence() -> None:
    assert LIVE_LOOP_STALE_LIMIT_MINUTES >= 15.0


def test_hot_loop_staleness_allows_configured_ten_minute_cadence() -> None:
    assert HOT_LOOP_STALE_LIMIT_MINUTES >= 15.0


def test_hot_loop_safe_deferral_counts_as_coverage() -> None:
    assert hot_loop_covers_hotlist({
        "status": "ok",
        "mode": "hot_deferred_recent_main_cycle",
    })
    assert hot_loop_covers_hotlist({
        "status": "ok",
        "mode": "hot_deferred_server_load",
    })
    assert not hot_loop_covers_hotlist({"status": "ok", "mode": "idle"})
    assert not hot_loop_covers_hotlist({
        "status": "error",
        "mode": "hot_deferred_recent_main_cycle",
    })
