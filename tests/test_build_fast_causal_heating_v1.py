from argparse import Namespace
from datetime import datetime, timezone
import json

from work import build_fast_causal_heating_v1 as module


def row(observed: str, captured: str, temp: float, maximum: float) -> dict:
    return {
        "fetch_status": "ok", "station": "LIMC",
        "observed_local_date": "2026-08-18", "observed_at_utc": observed,
        "captured_at_utc": captured, "native_unit": "C", "temp_c": temp,
        "temp_native": temp, "effective_local_day_max_native": maximum,
        "observed_local_time": observed,
    }


def contract() -> dict:
    return json.loads(
        (module.ROOT / "config/fast_causal_heating_v1.json").read_text()
    )


def test_repeated_wrapper_does_not_manufacture_new_temperature_trend() -> None:
    cfg = contract(); digest = module.sha256_json(cfg)
    first_time = datetime(2026, 8, 18, 7, 10, 5, tzinfo=timezone.utc)
    state = module.initialize_state(digest, first_time)
    source = {"last_cycle": [row(
        "2026-08-18T07:10:00+00:00", "2026-08-18T07:10:04+00:00", 23, 23
    )]}
    state, appended = module.process(source, state, cfg, reference=first_time)
    assert len(appended) == 1
    assert appended[0]["verdict"] == "OBSERVATION_PENDING"

    source["last_cycle"][0]["captured_at_utc"] = "2026-08-18T07:11:04+00:00"
    state, appended = module.process(
        source, state, cfg,
        reference=datetime(2026, 8, 18, 7, 11, 5, tzinfo=timezone.utc),
    )
    assert appended == []
    assert state["processed_observation_count"] == 1


def test_new_station_observation_recomputes_heating_immediately() -> None:
    cfg = contract(); digest = module.sha256_json(cfg)
    state = module.initialize_state(
        digest, datetime(2026, 8, 18, 7, 10, 5, tzinfo=timezone.utc)
    )
    state, _ = module.process(
        {"last_cycle": [row(
            "2026-08-18T07:10:00+00:00", "2026-08-18T07:10:04+00:00", 23, 23
        )]}, state, cfg,
        reference=datetime(2026, 8, 18, 7, 10, 5, tzinfo=timezone.utc),
    )
    state, appended = module.process(
        {"last_cycle": [row(
            "2026-08-18T07:20:00+00:00", "2026-08-18T07:20:05+00:00", 24, 24
        )]}, state, cfg,
        reference=datetime(2026, 8, 18, 7, 20, 6, tzinfo=timezone.utc),
    )
    assert len(appended) == 1
    assert appended[0]["verdict"] == "HEATING_CONTINUES"
    assert appended[0]["causal_clock"]["internal_decision_lag_minutes"] < 0.02


def test_run_initializes_forward_boundary_without_backfill(tmp_path) -> None:
    source = tmp_path / "source.json"
    source.write_text(json.dumps({"last_cycle": []}))
    args = Namespace(
        config=module.ROOT / "config/fast_causal_heating_v1.json",
        profiles=module.ROOT / "config/peak_timing_profiles.json",
        calibration=module.ROOT / "config/fast_causal_heating_remaining_gain_calibration_v1.json",
        source=source, state=tmp_path / "state.json",
        journal=tmp_path / "journal.jsonl", report=tmp_path / "latest.json",
    )
    report = module.run(
        args, reference=datetime(2026, 8, 18, 8, 0, tzinfo=timezone.utc)
    )
    assert report["activation_boundary_utc"] == "2026-08-18T08:00:00+00:00"
    assert report["total_observations"] == 0
    assert report["safety"]["orders_sent"] is False
