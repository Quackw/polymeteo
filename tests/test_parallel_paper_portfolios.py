import json
from pathlib import Path

from scripts.parallel_paper_portfolios import (
    build_report,
    fifth_compatibility,
    load_closed_cases,
)


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(row) + "\n" for row in rows),
        encoding="utf-8",
    )


def single_position(**overrides):
    base = {
        "bucket": 31.0,
        "bucket_low": 30.5,
        "bucket_high": 31.5,
        "city": "Test City",
        "market_date": "2026-07-24",
        "opened_at_utc": "2026-07-24T10:00:00+00:00",
        "closed_at_utc": "2026-07-25T10:00:00+00:00",
        "side": "YES",
        "stake_usd": 1.0,
        "token_id": "original-token",
        "unit": "C",
    }
    base.update(overrides)
    return base


def test_load_closed_cases_counts_pair_as_one(tmp_path):
    journal = tmp_path / "journal.jsonl"
    single = single_position()
    write_jsonl(
        journal,
        [
            {
                "event": "opened",
                "case_key": "TEST|2026-07-24",
                "position": single,
            },
            {
                "event": "closed",
                "case_key": "TEST",
                "result": {
                    **single,
                    "official_result_confirmed": True,
                    "local_day_finished": True,
                    "pnl": {"fast_tp25": 1, "partial_25_75": 2, "hold": 3},
                },
            },
            {
                "event": "pair_opened",
                "case_key": "PAIR|2026-07-24",
                "position": {
                    "city": "Pair City",
                    "market_date": "2026-07-24",
                    "legs": {
                        "a": {"token_id": "a"},
                        "b": {"token_id": "b"},
                    },
                },
            },
            {
                "event": "pair_closed",
                "case_key": "PAIR",
                "result": {
                    "city": "Pair City",
                    "market_date": "2026-07-24",
                    "official_result_confirmed": True,
                    "local_day_finished": True,
                    "legs": {
                        "a": {"token_id": "a"},
                        "b": {"token_id": "b"},
                    },
                    "pnl": {"fast_tp25": -1, "partial_25_75": -1, "hold": -1},
                },
            },
        ],
    )
    cases = load_closed_cases(journal)
    assert len(cases) == 2
    assert sum(case["position_type"] == "pair" for case in cases) == 1


def test_fifth_layer_keeps_uncertain_as_visible_zero_dollar():
    position = single_position(bucket=32.0, bucket_low=31.5, bucket_high=32.5)
    weather = {
        "recorded_at_utc": "2026-07-24T09:55:00+00:00",
        "weather_snapshot": {
            "source_age_minutes": 5,
            "source_conflict": False,
            "source_conflict_severity": "none",
            "observed_max_c": 31,
        },
        "decision": {
            "verdict": "UNCERTAIN",
            "recommended_gate": "observe_only",
            "hard_blocks": [],
        },
    }
    allocated, reason, diagnostics = fifth_compatibility(position, weather, 5)
    assert not allocated
    assert reason == "fifth_layer_uncertain"
    assert diagnostics["verdict"] == "UNCERTAIN"


def late_weather(
    *,
    station,
    state="STALLING",
    phase="past_peak",
    current=25,
    observed=25,
    remaining=1.0,
    clouds="BKN",
    wind=2,
    minutes_left=10,
    trend=0.0,
    flags=(),
    adjusted=False,
):
    return {
        "icao": station,
        "local_date": "2026-07-27",
        "recorded_at_utc": "2026-07-27T14:00:00+00:00",
        "weather_snapshot": {
            "source_age_minutes": 5,
            "source_conflict": False,
            "source_conflict_severity": "informational",
            "day_state": state,
            "temperature_phase": phase,
            "current_temp_c": current,
            "observed_max_c": observed,
            "remaining_gain_c": remaining,
            "cloud_category": clouds,
            "wind_speed_kt": wind,
            "minutes_to_window_end": minutes_left,
            "trend_30m_c": trend,
            "source_conflict_flags": list(flags),
            "max_adjusted_from_current": adjusted,
        },
        "decision": {
            "verdict": "HEATING_LIMITED",
            "recommended_gate": "limit_to_current_bucket",
            "hard_blocks": [],
        },
    }


def test_paris_rising_max_remains_visible_after_past_peak():
    position = single_position(
        city="Paris", bucket=26, bucket_low=25.5, bucket_high=26.5,
    )
    allocated, reason, diagnostics = fifth_compatibility(
        position,
        late_weather(
            station="LFPB", current=27, observed=27, trend=.3,
        ),
        5,
    )
    assert not allocated
    assert reason == "direction_or_bucket_mismatch"
    continuation = diagnostics["late_heating_continuation"]
    assert continuation["detected"]
    assert continuation["non_blocking"]
    assert "observed_max_still_rising" in continuation["evidence"]


def test_milan_clear_daylight_and_mixing_mark_possible_late_heating():
    position = single_position(
        city="Milan", bucket=26, bucket_low=25.5, bucket_high=26.5,
    )
    allocated, reason, diagnostics = fifth_compatibility(
        position,
        late_weather(
            station="LIMC", phase="near_peak", clouds="FEW",
            wind=9, minutes_left=75, remaining=1.4,
        ),
        5,
    )
    assert not allocated
    assert reason == "direction_or_bucket_mismatch"
    continuation = diagnostics["late_heating_continuation"]
    assert continuation["detected"]
    assert continuation["potential_gain_band_c"] == [1.0, 2.0]
    assert "daylight_window_at_least_45m" in continuation["evidence"]
    assert "mixing_wind_5_to_25kt" in continuation["evidence"]


def test_munich_forecast_above_daymax_is_retained_as_diagnostic_only():
    position = single_position(
        city="Munich", bucket=26, bucket_low=25.5, bucket_high=26.5,
    )
    allocated, reason, diagnostics = fifth_compatibility(
        position,
        late_weather(
            station="EDDM",
            flags=("forecast_above_daymax_after_peak",),
        ),
        5,
    )
    assert not allocated
    assert reason == "direction_or_bucket_mismatch"
    continuation = diagnostics["late_heating_continuation"]
    assert continuation["detected"]
    assert continuation["non_blocking"]
    assert "forecast_above_daymax_after_peak" in continuation["evidence"]


def test_full_report_uses_real_corrected_ask_and_official_payout(tmp_path):
    journal = tmp_path / "journal.jsonl"
    settlement = tmp_path / "settlement.json"
    fifth = tmp_path / "fifth.jsonl"
    flips = tmp_path / "flips.json"
    books = tmp_path / "books.jsonl"
    original = single_position()
    closed = {
        **original,
        "entry_price": 0.40,
        "official_result_confirmed": True,
        "local_day_finished": True,
        "pnl": {"fast_tp25": -1.03, "partial_25_75": -1.03, "hold": -1.03},
    }
    write_jsonl(
        journal,
        [
            {
                "event": "opened",
                "case_key": "TEST|2026-07-24",
                "position": original,
            },
            {"event": "closed", "case_key": "TEST", "result": closed},
        ],
    )
    settlement.write_text(
        json.dumps(
            {
                "event": {
                    "resolution_status": "resolved",
                    "closed_time": "2026-07-25T10:00:00Z",
                    "token_settlements": {"corrected-token": 1},
                }
            }
        ),
        encoding="utf-8",
    )
    write_jsonl(
        fifth,
        [
            {
                "icao": "TEST",
                "local_date": "2026-07-24",
                "recorded_at_utc": "2026-07-24T09:55:00+00:00",
                "weather_snapshot": {
                    "source_age_minutes": 5,
                    "source_conflict": False,
                    "source_conflict_severity": "none",
                    "observed_max_c": 30,
                },
                "decision": {
                    "verdict": "HEATING_CONTINUES",
                    "recommended_gate": "allow_shadow_review",
                    "hard_blocks": [],
                },
            }
        ],
    )
    flips.write_text(
        json.dumps(
            {
                "positions": [
                    {
                        "position_id": "flip-1",
                        "city": "Flip City",
                        "market_date": "2026-07-24",
                        "status": "closed_official",
                        "stake_usd": 1,
                        "hold": {
                            "status": "closed_official",
                            "pnl_usd": 2.5,
                        },
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    write_jsonl(
        books,
        [
            {
                "icao": "TEST",
                "local_date": "2026-07-24",
                "side": "YES",
                "bucket_c": 30,
                "captured_at_utc": "2026-07-24T10:01:00+00:00",
                "token_id": "corrected-token",
                "best_ask": 0.20,
                "ask_depth_usd": 10,
                "fill_1usd": {
                    "avg_price": 0.20,
                    "cost_usd": 1,
                    "fully_filled": True,
                },
            },
            {
                "icao": "TEST",
                "local_date": "2026-07-24",
                "side": "YES",
                "bucket_c": 30,
                "captured_at_utc": "2026-07-24T10:02:00+00:00",
                "token_id": "corrected-token",
                "best_bid": 0.30,
                "bid_depth_usd": 10,
            },
        ],
    )
    report = build_report(
        journal=journal,
        settlement_cache=settlement,
        fifth_journal=fifth,
        flip_state=flips,
        book_paths=[books],
        fee_rate=0.05,
        max_entry_lag_seconds=300,
    )
    assert report["source_counts"]["official_closed_positions"] == 1
    corrected = report["portfolios"]["temperature_bias_corrected"]["cases"][0]
    assert corrected["allocated"]
    assert corrected["corrected_entry_price"] == 0.20
    assert corrected["tp_price"] == 0.30
    assert corrected["pnl"]["hold"] > 3.9
    corrected_summary = report["portfolios"]["temperature_bias_corrected"]["summary"]
    assert corrected_summary["matched_baseline_cases"] == 1
    assert corrected_summary["pnl_change_vs_matched_baseline"]["hold"] > 4.9
    fifth_case = report["portfolios"]["fifth_layer_confirmed"]["cases"][0]
    assert fifth_case["allocated"]
    assert report["portfolios"]["real_flips"]["summary"]["pnl_after_costs"]["hold"] == 2.5


def test_without_largest_winner_does_not_remove_a_loss(tmp_path):
    journal = tmp_path / "journal.jsonl"
    empty = tmp_path / "empty.jsonl"
    empty.write_text("", encoding="utf-8")
    settlement = tmp_path / "settlement.json"
    settlement.write_text("{}", encoding="utf-8")
    flips = tmp_path / "flips.json"
    flips.write_text(
        json.dumps(
            {
                "positions": [
                    {
                        "position_id": "loss-1",
                        "status": "closed_official",
                        "stake_usd": 1,
                        "hold": {"status": "closed_official", "pnl_usd": -1.05},
                        "exit_lanes": {
                            "quick": {
                                "status": "closed_simulated",
                                "exit": {"pnl_usd": 0.5},
                            }
                        },
                    },
                    {
                        "position_id": "loss-2",
                        "status": "closed_official",
                        "stake_usd": 1,
                        "hold": {"status": "closed_official", "pnl_usd": -1.05},
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    report = build_report(
        journal=journal,
        settlement_cache=settlement,
        fifth_journal=empty,
        flip_state=flips,
        book_paths=[],
        fee_rate=0.05,
        max_entry_lag_seconds=300,
    )
    summary = report["portfolios"]["real_flips"]["summary"]
    assert summary["pnl_after_costs"]["hold"] == -2.1
    assert summary["pnl_without_largest_winner"]["hold"] == -2.1
    quick = report["portfolios"]["real_flips"]["simulated_exit_lanes"]["quick"]
    assert quick["simulated_closes"] == 1
    assert quick["pnl_after_costs"] == 0.5
    assert quick["pnl_without_largest_winner"] == 0.0


def test_corrected_portfolio_does_not_use_future_entry(tmp_path):
    journal = tmp_path / "journal.jsonl"
    original = single_position()
    write_jsonl(
        journal,
        [
            {
                "event": "opened",
                "case_key": "TEST|2026-07-24",
                "position": original,
            },
            {
                "event": "closed",
                "case_key": "TEST",
                "result": {
                    **original,
                    "official_result_confirmed": True,
                    "local_day_finished": True,
                    "pnl": {"fast_tp25": -1, "partial_25_75": -1, "hold": -1},
                },
            },
        ],
    )
    empty = tmp_path / "empty.jsonl"
    empty.write_text("", encoding="utf-8")
    settlement = tmp_path / "settlement.json"
    settlement.write_text("{}", encoding="utf-8")
    flips = tmp_path / "flips.json"
    flips.write_text('{"positions":[]}', encoding="utf-8")
    books = tmp_path / "books.jsonl"
    write_jsonl(
        books,
        [
            {
                "icao": "TEST",
                "local_date": "2026-07-24",
                "side": "YES",
                "bucket_c": 30,
                "captured_at_utc": "2026-07-24T10:10:00+00:00",
                "token_id": "too-late",
                "best_ask": 0.01,
                "ask_depth_usd": 100,
            }
        ],
    )
    report = build_report(
        journal=journal,
        settlement_cache=settlement,
        fifth_journal=empty,
        flip_state=flips,
        book_paths=[books],
        fee_rate=0.05,
        max_entry_lag_seconds=300,
    )
    corrected = report["portfolios"]["temperature_bias_corrected"]["cases"][0]
    assert not corrected["allocated"]
    assert corrected["reason"] == "no_executable_corrected_bucket_within_lag"
