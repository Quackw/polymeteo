import csv
import hashlib
import json
from datetime import datetime, time, timezone
from pathlib import Path
import unittest
from zoneinfo import ZoneInfo

import forecast.normal_bucket_probabilities as calibration_module
from forecast.normal_bucket_probabilities import (
    NormalErrorCalibration,
    RUN_MATCHED_SCHEMA_VERSION,
    build_run_signature,
    bucket_probabilities_for_exact_strike,
    load_normal_error_calibration,
    load_run_matched_normal_error_calibration,
)


class NormalBucketProbabilityTests(unittest.TestCase):
    def test_bucket_probabilities_sum_reasonably(self):
        calibration = NormalErrorCalibration(
            station="TEST",
            sample_size=100,
            mean_error_c=0.0,
            std_error_c=1.0,
            method="all_time",
        )
        probs = bucket_probabilities_for_exact_strike(
            forecast_tmax_c=25.0,
            strike_c=25.0,
            calibration=calibration,
        )
        p_lower = probs["p_bucket_lower"]
        p_current = probs["p_bucket_current"]
        p_upper = probs["p_bucket_upper"]
        self.assertGreater(p_current, p_lower)
        self.assertGreater(p_current, p_upper)
        self.assertGreater(p_current, 0.3)
        self.assertLess(p_current, 0.5)
        self.assertGreaterEqual(p_lower + p_current + p_upper, 0.75)

    def test_evt_tail_diagnostic_flags_deep_tails(self):
        calibration = NormalErrorCalibration(
            station="TEST",
            sample_size=100,
            mean_error_c=0.0,
            std_error_c=1.0,
            method="all_time",
        )
        probs = bucket_probabilities_for_exact_strike(
            forecast_tmax_c=20.0,
            strike_c=23.0,
            calibration=calibration,
        )
        self.assertTrue(probs["evt_tail_diagnostic_flag"])
        self.assertEqual(probs["evt_tail_diagnostic_side"], "upper")


def test_historical_calibration_excludes_target_and_future_rows(tmp_path, monkeypatch):
    analysis = tmp_path / "reports" / "analysis"
    analysis.mkdir(parents=True)
    path = analysis / "KTEST_forecast_error_memory.csv"
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["local_date", "forecast_error_c"])
        writer.writeheader()
        for day in range(1, 9):
            writer.writerow({"local_date": f"2026-07-{day:02d}", "forecast_error_c": 1.0})
        writer.writerow({"local_date": "2026-07-09", "forecast_error_c": 50.0})
        writer.writerow({"local_date": "2026-08-01", "forecast_error_c": 100.0})
    monkeypatch.setattr(calibration_module, "BASE_DIR", tmp_path)
    calibration_module._ERROR_CACHE.clear()
    calibration_module._HASH_CACHE.clear()

    result = load_normal_error_calibration("KTEST", target_local_date="2026-07-09")

    assert result is not None
    assert result.sample_size == 8
    assert result.mean_error_c == 1.0
    assert result.window == "before:2026-07-09"
    assert result.source_path == "reports/analysis/KTEST_forecast_error_memory.csv"
    assert len(result.source_sha256 or "") == 64


def test_calibration_excludes_previous_day_outcome_published_after_target_midnight(
    tmp_path, monkeypatch,
):
    source_aligned = tmp_path / "config" / "station_model_calibration_v2"
    source_aligned.mkdir(parents=True)
    path = source_aligned / "LTFM_forecast_error_memory.csv"
    fields = [
        "local_date",
        "forecast_error_c",
        "official_available_at_utc",
        "station_timezone",
    ]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for day in range(1, 9):
            writer.writerow({
                "local_date": f"2026-07-{day:02d}",
                "forecast_error_c": 1.0,
                "official_available_at_utc": f"2026-07-{day + 1:02d}T18:00:00+00:00",
                "station_timezone": "Europe/Istanbul",
            })
        writer.writerow({
            "local_date": "2026-07-09",
            "forecast_error_c": 50.0,
            # July 10 starts at 21:00 UTC in Istanbul.  This outcome was not
            # available at the target-day decision boundary.
            "official_available_at_utc": "2026-07-09T21:45:41+00:00",
            "station_timezone": "Europe/Istanbul",
        })
    monkeypatch.setattr(calibration_module, "BASE_DIR", tmp_path)
    calibration_module._ERROR_CACHE.clear()
    calibration_module._HASH_CACHE.clear()

    result = load_normal_error_calibration("LTFM", target_local_date="2026-07-10")

    assert result is not None
    assert result.sample_size == 8
    assert result.mean_error_c == 1.0


def test_versioned_calibration_artifact_precedes_legacy_report(tmp_path, monkeypatch):
    legacy = tmp_path / "reports" / "analysis"
    versioned = tmp_path / "config" / "station_error_calibration"
    legacy.mkdir(parents=True)
    versioned.mkdir(parents=True)
    for directory, error in ((legacy, 50.0), (versioned, 1.0)):
        path = directory / "KTEST_forecast_error_memory.csv"
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=["local_date", "forecast_error_c"])
            writer.writeheader()
            for day in range(1, 9):
                writer.writerow({"local_date": f"2026-07-{day:02d}", "forecast_error_c": error})
    monkeypatch.setattr(calibration_module, "BASE_DIR", tmp_path)
    calibration_module._ERROR_CACHE.clear()
    calibration_module._HASH_CACHE.clear()

    result = load_normal_error_calibration("KTEST", target_local_date="2026-07-09")

    assert result is not None
    assert result.mean_error_c == 1.0
    assert result.source_path == "config/station_error_calibration/KTEST_forecast_error_memory.csv"


def test_source_aligned_v2_artifact_precedes_gfs_and_expands_models(tmp_path, monkeypatch):
    legacy = tmp_path / "config" / "station_error_calibration"
    source_aligned = tmp_path / "config" / "station_model_calibration_v2"
    legacy.mkdir(parents=True)
    source_aligned.mkdir(parents=True)
    for directory, error, models in (
        (legacy, 50.0, "gfs_seamless"),
        (source_aligned, 1.0, "ifs|aifs"),
    ):
        path = directory / "KTEST_forecast_error_memory.csv"
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(
                handle,
                fieldnames=[
                    "local_date", "forecast_error_c", "anchor_models",
                    "anchor_source", "anchor_run",
                ],
            )
            writer.writeheader()
            for day in range(1, 9):
                writer.writerow({
                    "local_date": f"2026-07-{day:02d}",
                    "forecast_error_c": error,
                    "anchor_models": models,
                    "anchor_source": "test",
                    "anchor_run": "day_ahead",
                })
    monkeypatch.setattr(calibration_module, "BASE_DIR", tmp_path)
    calibration_module._ERROR_CACHE.clear()
    calibration_module._HASH_CACHE.clear()

    result = load_normal_error_calibration("KTEST", target_local_date="2026-07-09")

    assert result is not None
    assert result.mean_error_c == 1.0
    assert result.anchor_models == ("aifs", "ifs")
    assert result.source_path == (
        "config/station_model_calibration_v2/KTEST_forecast_error_memory.csv"
    )


def test_zggg_versioned_calibration_is_causal_and_sufficient():
    calibration_module._ERROR_CACHE.clear()
    calibration_module._HASH_CACHE.clear()

    result = load_normal_error_calibration("ZGGG", target_local_date="2026-08-05")

    assert result is not None
    assert result.sample_size >= 8
    assert result.window == "before:2026-08-05"
    assert result.source_path == (
        "config/station_model_calibration_v2/ZGGG_forecast_error_memory.csv"
    )
    assert result.anchor_models == ("aifs", "ifs")
    assert result.anchor_sources == (
        "ecmwf_shadow_histories_day_ahead_ensemble",
    )
    assert result.anchor_runs == (
        "latest_available_before_station_midnight",
    )
    assert len(result.source_sha256 or "") == 64
    path = Path(calibration_module.BASE_DIR) / result.source_path
    with path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    dates = [row["local_date"] for row in rows]
    assert max(dates) == "2026-08-05"
    cutoff = datetime.combine(
        datetime.fromisoformat("2026-08-05").date(),
        time.min,
        ZoneInfo("Asia/Shanghai"),
    ).astimezone(timezone.utc)
    causally_available = [
        row for row in rows
        if row["local_date"] < "2026-08-05"
        and datetime.fromisoformat(row["official_available_at_utc"]).astimezone(
            timezone.utc
        ) < cutoff
    ]
    assert len(causally_available) == result.sample_size


def _run_provenance(*, aifs_cycle="2026-07-09T00:00:00+00:00"):
    return {
        "aifs": {
            "cycle_utc": aifs_cycle,
            "generated_at_utc": "2026-07-09T08:00:00+00:00",
            "coverage_status": "partial_day",
            "first_local_hour": 8,
            "last_local_hour": 20,
            "lead_count": 3,
        },
        "ifs": {
            "cycle_utc": "2026-07-08T18:00:00+00:00",
            "generated_at_utc": "2026-07-09T07:00:00+00:00",
            "coverage_status": "full_day",
            "first_local_hour": 2,
            "last_local_hour": 23,
            "lead_count": 8,
        },
    }


def _write_run_manifest(directory: Path, path: Path, station: str = "KTEST"):
    (directory / "manifest.json").write_text(json.dumps({
        "schema_version": RUN_MATCHED_SCHEMA_VERSION,
        "safety": {
            "paper_only": True,
            "shadow_only": True,
            "decision_influence": False,
            "orders_sent": False,
            "telegram_sent": False,
            "live_changed": False,
            "risk_changed": False,
        },
        "station_files": {
            station: {
                "path": path.name,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            },
        },
    }), encoding="utf-8")


def test_run_signature_binds_horizon_and_coverage():
    signature = build_run_signature(
        _run_provenance(),
        target_local_date="2026-07-09",
        station_timezone="Asia/Taipei",
    )
    assert signature == (
        "aifs:+8:partial_day:8-20|ifs:+2:full_day:2-23"
    )
    changed = _run_provenance()
    changed["aifs"]["coverage_status"] = "full_day"
    assert build_run_signature(
        changed,
        target_local_date="2026-07-09",
        station_timezone="Asia/Taipei",
    ) != signature


def test_run_matched_loader_uses_only_exact_signature_and_causal_truth(
    tmp_path, monkeypatch,
):
    directory = tmp_path / "config" / "station_model_calibration_run_matched_v1"
    directory.mkdir(parents=True)
    path = directory / "KTEST_forecast_error_memory.csv"
    fields = [
        "schema_version", "local_date", "run_signature", "forecast_error_c",
        "official_available_at_utc", "station_timezone",
    ]
    matching = build_run_signature(
        _run_provenance(),
        target_local_date="2026-07-10",
        station_timezone="Asia/Taipei",
    )
    assert matching
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for day in range(1, 9):
            writer.writerow({
                "schema_version": RUN_MATCHED_SCHEMA_VERSION,
                "local_date": f"2026-07-{day:02d}",
                "run_signature": matching,
                "forecast_error_c": 1.0,
                "official_available_at_utc": f"2026-07-{day + 1:02d}T04:00:00+00:00",
                "station_timezone": "Asia/Taipei",
            })
        writer.writerow({
            "schema_version": RUN_MATCHED_SCHEMA_VERSION,
            "local_date": "2026-07-08",
            "run_signature": "different-run",
            "forecast_error_c": 99.0,
            "official_available_at_utc": "2026-07-09T04:00:00+00:00",
            "station_timezone": "Asia/Taipei",
        })
        writer.writerow({
            "schema_version": RUN_MATCHED_SCHEMA_VERSION,
            "local_date": "2026-07-09",
            "run_signature": matching,
            "forecast_error_c": 50.0,
            "official_available_at_utc": "2026-07-10T04:00:00+00:00",
            "station_timezone": "Asia/Taipei",
        })
    _write_run_manifest(directory, path)
    monkeypatch.setattr(calibration_module, "BASE_DIR", tmp_path)
    calibration_module._HASH_CACHE.clear()

    result = load_run_matched_normal_error_calibration(
        "KTEST",
        target_local_date="2026-07-10",
        station_timezone="Asia/Taipei",
        forecast_run_provenance=_run_provenance(),
    )

    assert result is not None
    assert result.sample_size == 8
    assert result.mean_error_c == 1.0
    assert result.method == "run_matched_all_time"
    assert result.run_signature == matching
    assert result.anchor_runs == ("exact_station_day_run_signature_v1",)


def test_run_matched_loader_fails_closed_for_different_cycle(
    tmp_path, monkeypatch,
):
    directory = tmp_path / "config" / "station_model_calibration_run_matched_v1"
    directory.mkdir(parents=True)
    path = directory / "KTEST_forecast_error_memory.csv"
    matching = build_run_signature(
        _run_provenance(),
        target_local_date="2026-07-09",
        station_timezone="Asia/Taipei",
    )
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=[
            "schema_version", "local_date", "run_signature", "forecast_error_c",
            "official_available_at_utc", "station_timezone",
        ])
        writer.writeheader()
        for day in range(1, 9):
            writer.writerow({
                "schema_version": RUN_MATCHED_SCHEMA_VERSION,
                "local_date": f"2026-07-{day:02d}",
                "run_signature": matching,
                "forecast_error_c": 1.0,
                "official_available_at_utc": f"2026-07-{day + 1:02d}T04:00:00+00:00",
                "station_timezone": "Asia/Taipei",
            })
    _write_run_manifest(directory, path)
    monkeypatch.setattr(calibration_module, "BASE_DIR", tmp_path)
    calibration_module._HASH_CACHE.clear()

    assert load_run_matched_normal_error_calibration(
        "KTEST",
        target_local_date="2026-07-10",
        station_timezone="Asia/Taipei",
        forecast_run_provenance=_run_provenance(
            aifs_cycle="2026-07-09T06:00:00+00:00",
        ),
    ) is None


def test_run_matched_loader_rejects_file_not_bound_by_manifest(
    tmp_path, monkeypatch,
):
    directory = tmp_path / "config" / "station_model_calibration_run_matched_v1"
    directory.mkdir(parents=True)
    path = directory / "KTEST_forecast_error_memory.csv"
    path.write_text("schema_version,local_date\n", encoding="utf-8")
    _write_run_manifest(directory, path)
    # A valid-JSON/data mutation after manifest creation must fail closed.
    with path.open("a", encoding="utf-8") as handle:
        handle.write(f"{RUN_MATCHED_SCHEMA_VERSION},2026-07-01\n")
    monkeypatch.setattr(calibration_module, "BASE_DIR", tmp_path)
    calibration_module._HASH_CACHE.clear()

    assert load_run_matched_normal_error_calibration(
        "KTEST",
        target_local_date="2026-07-10",
        station_timezone="Asia/Taipei",
        forecast_run_provenance=_run_provenance(),
    ) is None


if __name__ == "__main__":
    unittest.main()
