from datetime import datetime, timedelta, timezone
import importlib.util
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CAL_SPEC = importlib.util.spec_from_file_location(
    "reached_next_calibration_for_replay",
    ROOT / "work/build_reached_vs_next_calibration_shadow_v1.py",
)
assert CAL_SPEC and CAL_SPEC.loader
calibration = importlib.util.module_from_spec(CAL_SPEC)
CAL_SPEC.loader.exec_module(calibration)

REPLAY_SPEC = importlib.util.spec_from_file_location(
    "reached_next_control_replay",
    ROOT / "work/replay_reached_vs_next_calibration_controls_v1.py",
)
assert REPLAY_SPEC and REPLAY_SPEC.loader
replay_module = importlib.util.module_from_spec(REPLAY_SPEC)
REPLAY_SPEC.loader.exec_module(replay_module)


T0 = datetime(2026, 8, 10, 10, 0, tzinfo=timezone.utc)


def observation(station: str, local_date: str, observed: datetime) -> dict:
    return {
        "family": "REACHED_BUCKET_RECEIVER",
        "observation_id": f"{station}-{local_date}",
        "station": station,
        "local_date": local_date,
        "observed_at_utc": observed.isoformat(),
        "capture_generation_id": f"gen-{station}",
        "status": "PROVEN",
        "reasons": [],
        "phase": "EXPECTED_PEAK_WINDOW",
        "fifth_layer_verdict": "HEATING_LIMITED",
        "candidate": {
            "bucket_label": "30",
            "bucket_market_unit": 30,
            "bucket_interval_c": {"low": 29.5, "high": 30.5},
        },
        "next_native_bucket": {
            "bucket_label": "31",
            "bucket_market_unit": 31,
            "bucket_interval_c": {"low": 30.5, "high": 31.5},
        },
        "reached_bucket_probability_given_snapshot": 0.25,
        "one_more_or_hotter_probability_given_snapshot": 0.75,
        "source_authority_receipt": {
            "audit_verdict": "GREEN",
            "authorized_max_c": 30.0,
            "source_conflict": False,
            "potential_stale_source_conflict": False,
        },
    }


def passport(station: str, local_date: str, collected: datetime, final_c: float) -> dict:
    return {
        "status": "PROVEN",
        "source_finalized": True,
        "station_aligned": True,
        "date_aligned": True,
        "station": station,
        "market_date": local_date,
        "official_daily_max_c": final_c,
        "collected_at_utc": collected.isoformat(),
        "passport_sha256": f"passport-{station}",
    }


def test_replay_is_diagnostic_and_does_not_leak_late_closeout_into_next_case() -> None:
    first_time = T0
    second_time = T0 + timedelta(days=1)
    closeouts = {"passports": {
        "AAAA|2026-08-10": passport(
            "AAAA", "2026-08-10", second_time + timedelta(hours=1), 30.0,
        ),
        "BBBB|2026-08-11": passport(
            "BBBB", "2026-08-11", second_time + timedelta(days=1), 31.0,
        ),
    }}

    board = replay_module.replay(
        [
            observation("AAAA", "2026-08-10", first_time),
            observation("BBBB", "2026-08-11", second_time),
        ],
        closeouts,
        reference=second_time + timedelta(days=2),
    )

    second = next(row for row in board["samples"] if row["station"] == "BBBB")
    assert second["calibration_receipt"]["causal_prior_sample_count"] == 0
    assert board["contract"]["diagnostic_only"] is True
    assert board["contract"]["runtime_state_influence"] is False
    assert board["contract"]["paper_entry_influence"] is False
    assert board["summary"]["resolved_independent_station_days"] == 2
    assert board["safety"] == calibration.SAFETY


def test_replay_uses_only_closeout_available_before_later_prediction() -> None:
    first_time = T0
    second_time = T0 + timedelta(days=1)
    closeouts = {"passports": {
        "AAAA|2026-08-10": passport(
            "AAAA", "2026-08-10", first_time + timedelta(hours=8), 30.0,
        ),
        "BBBB|2026-08-11": passport(
            "BBBB", "2026-08-11", second_time + timedelta(days=1), 31.0,
        ),
    }}

    board = replay_module.replay(
        [
            observation("AAAA", "2026-08-10", first_time),
            observation("BBBB", "2026-08-11", second_time),
        ],
        closeouts,
        reference=second_time + timedelta(days=2),
    )

    second = next(row for row in board["samples"] if row["station"] == "BBBB")
    assert second["calibration_receipt"]["causal_prior_sample_count"] == 1


def test_replay_deduplicates_later_same_station_day_observation() -> None:
    observed = observation("AAAA", "2026-08-10", T0)
    duplicate = {**observed, "observation_id": "later", "observed_at_utc": (
        T0 + timedelta(minutes=5)
    ).isoformat()}

    board = replay_module.replay(
        [observed, duplicate],
        {"passports": {}},
        reference=T0 + timedelta(days=2),
    )

    assert len(board["samples"]) == 1
    assert board["exclusion_counts"]["later_same_station_day_observation"] == 1
