from __future__ import annotations

from datetime import datetime, timedelta, timezone
import gzip
import importlib.util
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CAL_SPEC = importlib.util.spec_from_file_location(
    "selector_economics_calibration",
    ROOT / "work/build_reached_vs_next_calibration_shadow_v1.py",
)
assert CAL_SPEC and CAL_SPEC.loader
calibration = importlib.util.module_from_spec(CAL_SPEC)
CAL_SPEC.loader.exec_module(calibration)

REPLAY_SPEC = importlib.util.spec_from_file_location(
    "selector_economics_replay",
    ROOT / "work/replay_reached_vs_next_selector_economics_v1.py",
)
assert REPLAY_SPEC and REPLAY_SPEC.loader
replay = importlib.util.module_from_spec(REPLAY_SPEC)
REPLAY_SPEC.loader.exec_module(replay)


T0 = datetime(2026, 8, 10, 10, 0, tzinfo=timezone.utc)


def state() -> dict:
    samples = {}
    for index, outcome in enumerate((1, 0)):
        station = f"A{index:03d}"
        generation = f"g{index}"
        sample = {
            "station": station,
            "local_date": "2026-08-10",
            "station_day_id": f"{station}|2026-08-10",
            "sample_id": f"sample-{index}",
            "capture_generation_id": generation,
            "observed_at_utc": (T0 + timedelta(minutes=index)).isoformat(),
            "status": "RESOLVED",
            "outcome_reached_final": outcome,
            "official_daily_max_c": 30.0 + (1 - outcome),
            "base_probability_reached_final": 0.6,
            "calibrated_probability_reached_final": 0.4 if outcome == 0 else 0.7,
            "reached_bucket": {
                "bucket_label": "30",
                "bucket_market_unit": 30,
                "bucket_interval_c": {"low": 29.5, "high": 30.5},
            },
        }
        samples[sample["station_day_id"]] = sample
    return calibration.seal_state({
        "schema_version": calibration.STATE_SCHEMA,
        "activation_boundary_utc": T0.isoformat(),
        "baseline_capture_generation_id": "base",
        "last_processed_capture_generation_id": "g1",
        "samples": samples,
        "updated_at_utc": T0.isoformat(),
        "contract": {},
        "safety": dict(calibration.SAFETY),
    })


def write_atomic(
    directory: Path, generation: str, station: str, *, ask: float = 0.2,
    captured_at: datetime = T0, bid: float | None = None,
) -> None:
    value = {
        "capture_generation_id": generation,
        "events": [{
            "icao": station,
            "local_date": "2026-08-10",
            "market_ladder": [{
                "side": "YES",
                "bucket_interval_c": {"low": 29.5, "high": 30.5},
                "capture_generation_id": generation,
                "captured_at_utc": captured_at.isoformat(),
                "book_hash": f"book-{generation}",
                "token_id": f"token-{station}",
                "order_min_size": 5.0,
                "bids_top": [] if bid is None else [{"price": bid, "size": 100.0}],
                "fill_1usd": {
                    "fully_filled": True,
                    "shares": 1.0 / ask,
                    "avg_price": ask,
                    "cost_usd": 1.0,
                },
            }],
        }],
    }
    with gzip.open(directory / f"{generation}.json.gz", "wt", encoding="utf-8") as stream:
        json.dump(value, stream)


def test_replay_uses_frozen_same_generation_books_and_after_cost_pnl(tmp_path: Path) -> None:
    write_atomic(tmp_path, "g0", "A000")
    write_atomic(tmp_path, "g1", "A001")

    board = replay.replay(state(), tmp_path)

    assert board["resolved_frozen_samples"] == 2
    assert len(board["causal_rows"]) == 2
    calibrated = board["portfolio"]["calibrated_probability_reached_yes"]
    assert calibrated["HOLD_OFFICIAL"]["causal_executable_entries"] == 2
    assert calibrated["HOLD_OFFICIAL"]["wins"] == 1
    assert calibrated["HOLD_OFFICIAL"]["losses"] == 1
    assert calibrated["HOLD_OFFICIAL"]["official_pnl_without_largest_positive_case_usd"] < 0
    assert board["contract"]["next_or_hotter_probability_never_treated_as_exact_next_probability"] is True
    assert board["safety"] == calibration.SAFETY


def test_missing_generation_is_excluded_not_synthesized(tmp_path: Path) -> None:
    write_atomic(tmp_path, "g0", "A000")

    board = replay.replay(state(), tmp_path)

    assert len(board["causal_rows"]) == 1
    assert board["exclusion_counts"] == {"immutable_atomic_generation_missing": 1}


def test_non_executable_minimum_order_remains_no_entry(tmp_path: Path) -> None:
    write_atomic(tmp_path, "g0", "A000", ask=0.3)
    write_atomic(tmp_path, "g1", "A001", ask=0.3)

    board = replay.replay(state(), tmp_path)

    calibrated = board["portfolio"]["calibrated_probability_reached_yes"]
    assert calibrated["HOLD_OFFICIAL"]["causal_executable_entries"] == 0
    assert all(
        "market_order_minimum_not_met" in row["calibrated_policy"]["reasons"]
        for row in board["causal_rows"]
    )


def test_tp_replay_requires_later_full_depth_book_before_resolution(tmp_path: Path) -> None:
    write_atomic(tmp_path, "g0", "A000")
    write_atomic(tmp_path, "g1", "A001")
    write_atomic(
        tmp_path, "later", "A000", captured_at=T0 + timedelta(hours=1), bid=0.4,
    )

    board = replay.replay(state(), tmp_path)

    calibrated = board["portfolio"]["calibrated_probability_reached_yes"]
    assert calibrated["TP25"]["closed"] == 1
    assert calibrated["TP50"]["closed"] == 1
    assert calibrated["TP90"]["closed"] == 0
    assert calibrated["TP25"]["realized_paper_tp_pnl_usd"] > 0
    assert calibrated["TP25"]["tp_or_official_fallback_closed"] == 2
    assert calibrated["TP25"]["tp_or_official_fallback_pnl_usd"] < calibrated["TP25"]["realized_paper_tp_pnl_usd"]
