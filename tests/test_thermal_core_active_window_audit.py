from __future__ import annotations

import csv
import json
from pathlib import Path

from scripts.thermal_core_active_window_audit import build_payload, run_thermal_core_active_window_audit


def write_csv(path: Path, rows: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = list(rows[0].keys()) if rows else ["icao"]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def test_active_window_audit_builds_city_local_windows(tmp_path: Path) -> None:
    city_matrix = tmp_path / "city_matrix.csv"
    daily = tmp_path / "daily.csv"
    backtest = tmp_path / "backtest.csv"
    profile = tmp_path / "profile.json"

    write_csv(
        city_matrix,
        [
            {
                "icao": "LFPG",
                "city": "Paris",
                "days": 90,
                "obs_count": 4000,
                "recent_days": 10,
                "avg_daily_range_c": 8.0,
                "avg_max_warm_rate_60m_c_per_h": 2.5,
                "p75_max_warm_rate_60m_c_per_h": 3.5,
                "avg_morning_slope_c_per_h": 1.2,
                "median_peak_hour_local": 15.0,
                "early_peak_rate": 0.1,
                "late_peak_rate": 0.3,
                "stall_day_rate": 0.4,
                "sea_lock_rate": 0.2,
                "fast_warm_rate": 0.35,
                "post_peak_drop_avg_c": 1.5,
                "dominant_regime": "normal",
                "data_quality": "high",
                "operator_lesson": "test",
            }
        ],
    )
    write_csv(
        daily,
        [
            {"icao": "LFPG", "city": "Paris", "local_date": f"2025-05-{day:02d}", "peak_hour_local": 14.0 + (day % 4) * 0.5}
            for day in range(1, 31)
        ],
    )
    backtest_rows = []
    for hour in (12.0, 14.0, 16.0):
        for idx in range(4):
            backtest_rows.append(
                {
                    "thermal_core_label": "post_peak_upper_NO",
                    "icao": "LFPB",
                    "city": "Paris",
                    "local_date": f"2025-05-{idx+1:02d}",
                    "checkpoint_hour": hour,
                    "side": "NO",
                    "bucket_c": 29,
                    "status": "win" if hour == 16.0 else "loss",
                    "outcome": "NO_win" if hour == 16.0 else "NO_lose",
                    "touched_next_bucket": "",
                }
            )
    for idx in range(4):
        backtest_rows.append(
            {
                "thermal_core_label": "fast_warm_breakout",
                "icao": "LFPB",
                "city": "Paris",
                "local_date": f"2025-05-{idx+1:02d}",
                "checkpoint_hour": 10.0,
                "side": "YES",
                "bucket_c": 28,
                "status": "loss",
                "outcome": "YES_lose",
                "touched_next_bucket": "True",
            }
        )
    write_csv(backtest, backtest_rows)
    profile.write_text(
        json.dumps({"rows": [{"icao": "LFPB", "phase": "spent_or_plateau", "action": "paper_or_live_review_confirmed_lag"}]}),
        encoding="utf-8",
    )

    payload = build_payload(
        city_matrix_csv=city_matrix,
        daily_csv=daily,
        thermal_backtest_csv=backtest,
        profile_json=profile,
        generated_at_utc="2026-05-22T12:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["icao"] == "LFPB"
    assert row["source_icao"] == "LFPG"
    assert row["alias_note"] == "normalized_to_LFPB_for_current_Paris_Tmax_core"
    assert row["timezone"] == "Europe/Paris"
    assert row["confidence"] == "high"
    assert row["active_warm_window_local"]
    assert row["peak_plateau_window_local"]
    assert row["post_peak_review_window_local"]
    assert row["best_post_peak_no_checkpoint"] == "16:00"
    assert row["post_peak_no_win_rate"] == 1.0
    assert row["best_fast_warm_checkpoint"] == "10:00"
    assert row["fast_warm_touch_rate"] == 1.0
    assert "upper-neighbor NO only" in row["operator_rule"]


def test_active_window_audit_writes_reports(tmp_path: Path) -> None:
    city_matrix = tmp_path / "city_matrix.csv"
    daily = tmp_path / "daily.csv"
    backtest = tmp_path / "backtest.csv"
    profile = tmp_path / "profile.json"
    out_json = tmp_path / "out.json"
    out_md = tmp_path / "out.md"
    out_csv = tmp_path / "out.csv"

    write_csv(
        city_matrix,
        [
            {
                "icao": "KDAL",
                "city": "Dallas",
                "days": 5,
                "obs_count": 100,
                "recent_days": 2,
                "avg_daily_range_c": 8,
                "avg_max_warm_rate_60m_c_per_h": 2,
                "p75_max_warm_rate_60m_c_per_h": 3,
                "avg_morning_slope_c_per_h": 1,
                "median_peak_hour_local": 15,
                "early_peak_rate": 0,
                "late_peak_rate": 0,
                "stall_day_rate": 0,
                "sea_lock_rate": 0,
                "fast_warm_rate": 0,
                "post_peak_drop_avg_c": 1,
                "dominant_regime": "test",
                "data_quality": "thin",
                "operator_lesson": "",
            }
        ],
    )
    write_csv(daily, [{"icao": "KDAL", "city": "Dallas", "local_date": "2025-05-01", "peak_hour_local": 15}])
    write_csv(
        backtest,
        [
            {
                "thermal_core_label": "confirmed_bucket_lag",
                "icao": "KDAL",
                "city": "Dallas",
                "local_date": "2025-05-01",
                "checkpoint_hour": 14,
                "side": "YES",
                "bucket_c": 27,
                "status": "win",
                "outcome": "YES_win",
                "touched_next_bucket": "",
            }
        ],
    )
    profile.write_text('{"rows":[]}', encoding="utf-8")

    payload = run_thermal_core_active_window_audit(
        city_matrix_csv=city_matrix,
        daily_csv=daily,
        thermal_backtest_csv=backtest,
        profile_json=profile,
        output_json=out_json,
        output_md=out_md,
        output_csv=out_csv,
    )

    assert payload["summary"]["cities"] == 1
    assert payload["rows"][0]["confidence"] == "low"
    assert out_json.exists()
    assert out_md.exists()
    assert out_csv.exists()
