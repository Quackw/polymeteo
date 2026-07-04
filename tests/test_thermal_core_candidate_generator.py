from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from scripts.thermal_core_candidate_generator import build_candidates, build_payload


CURRENT = datetime(2026, 5, 21, 9, 0, tzinfo=timezone.utc)


def write_day_state(path: Path, icao: str = "LLBG") -> None:
    path.write_text(json.dumps({icao: {"last_source_qc_info": {"quality": "B"}}}), encoding="utf-8")


def base_row(**kwargs):
    row = {
        "city": "Tel Aviv",
        "icao": "LLBG",
        "target_local_date": "2026-05-21",
        "timestamp_utc": "2026-05-21T06:00:00Z",
        "current_temp_c": 25.0,
        "day_max_c": 25.0,
        "actual_temp_age_min": 20,
        "model_max_avg_c": 25.0,
        "strike_c": 25.0,
        "market_prob": 0.4,
        "edge_pct": 15.0,
    }
    row.update(kwargs)
    return row


def test_generator_creates_post_peak_upper_no(tmp_path: Path) -> None:
    day_state = tmp_path / "day_state.json"
    write_day_state(day_state)
    rows = [
        base_row(timestamp_utc="2026-05-21T10:00:00Z", current_temp_c=24, day_max_c=24, strike_c=26, market_prob=0.45),
        base_row(timestamp_utc="2026-05-21T11:00:00Z", current_temp_c=25, day_max_c=25, strike_c=26, market_prob=0.45),
        base_row(timestamp_utc="2026-05-21T12:30:00Z", current_temp_c=24, day_max_c=25, strike_c=26, market_prob=0.45),
    ]

    candidates = build_candidates(feature_rows=rows, day_state_json=day_state, current=CURRENT)

    post_peak = next(row for row in candidates if row["thermal_core_label"] == "post_peak_upper_NO")
    assert post_peak["side"] == "NO"
    assert post_peak["scanner_live_eligible"] is False
    assert post_peak["shadow_closeout_side"] == "NO"
    assert post_peak["thermal_core_peak_hour"] is not None
    assert post_peak["thermal_core_post_peak_stall_h"] is not None


def test_generator_does_not_create_morning_post_peak_upper_no(tmp_path: Path) -> None:
    day_state = tmp_path / "day_state.json"
    write_day_state(day_state)
    rows = [
        base_row(timestamp_utc="2026-05-21T00:00:00Z", current_temp_c=24, day_max_c=24, strike_c=27, market_prob=0.55),
        base_row(timestamp_utc="2026-05-21T01:00:00Z", current_temp_c=25, day_max_c=25, strike_c=27, market_prob=0.55),
        base_row(timestamp_utc="2026-05-21T03:30:00Z", current_temp_c=21, day_max_c=25, strike_c=27, market_prob=0.55),
    ]

    candidates = build_candidates(feature_rows=rows, day_state_json=day_state, current=CURRENT)

    assert not any(row["thermal_core_label"] == "post_peak_upper_NO" for row in candidates)


def test_generator_creates_confirmed_bucket_lag(tmp_path: Path) -> None:
    day_state = tmp_path / "day_state.json"
    write_day_state(day_state)
    rows = [
        base_row(timestamp_utc="2026-05-21T05:00:00Z", current_temp_c=24, day_max_c=24, strike_c=25, market_prob=0.42),
        base_row(timestamp_utc="2026-05-21T06:00:00Z", current_temp_c=25, day_max_c=25, strike_c=25, market_prob=0.42),
        base_row(timestamp_utc="2026-05-21T07:30:00Z", current_temp_c=24, day_max_c=25, strike_c=25, market_prob=0.42),
        base_row(timestamp_utc="2026-05-21T07:30:00Z", current_temp_c=24, day_max_c=25, strike_c=26, market_prob=0.30),
    ]

    candidates = build_candidates(feature_rows=rows, day_state_json=day_state, current=CURRENT)

    confirmed = next(row for row in candidates if row["thermal_core_label"] == "confirmed_bucket_lag")
    assert confirmed["side"] == "YES"
    assert confirmed["strategy_code"] == "THERMAL_CORE_confirmed_bucket_lag"
    assert confirmed["thermal_core_upper_neighbor_yes_probability"] == 0.3


def test_generator_accepts_corrected_denver_settlement_source(tmp_path: Path) -> None:
    day_state = tmp_path / "day_state.json"
    settlement = tmp_path / "settlement.json"
    write_day_state(day_state, icao="KBKF")
    settlement.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "icao": "KBKF",
                        "local_date": "2026-05-21",
                        "source_match_status": "match",
                        "configured_station_hint": "KBKF",
                        "polymarket_station_hint": "KBKF",
                        "polymarket_resolution_family": "WU",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    rows = [
        base_row(
            city="Denver",
            icao="KBKF",
            timestamp_utc="2026-05-21T05:00:00Z",
            current_temp_c=27.8,
            day_max_c=27.8,
            strike_c=82,
            market_prob=0.22,
            contract_label="82-83°F",
        ),
        base_row(
            city="Denver",
            icao="KBKF",
            timestamp_utc="2026-05-21T06:00:00Z",
            current_temp_c=28.33,
            day_max_c=28.33,
            strike_c=82,
            market_prob=0.22,
            contract_label="82-83°F",
        ),
        base_row(
            city="Denver",
            icao="KBKF",
            timestamp_utc="2026-05-21T07:30:00Z",
            current_temp_c=28.33,
            day_max_c=28.33,
            strike_c=82,
            market_prob=0.22,
            contract_label="82-83°F",
        ),
    ]

    payload = build_payload(
        feature_log_jsonl=tmp_path / "missing.jsonl",
        day_state_json=day_state,
        settlement_source_audit_json=settlement,
        current=CURRENT,
    )
    # build_payload reads feature rows from disk, so verify via direct build plus attachment path too.
    feature_log = tmp_path / "features.jsonl"
    feature_log.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")
    payload = build_payload(
        feature_log_jsonl=feature_log,
        day_state_json=day_state,
        settlement_source_audit_json=settlement,
        current=CURRENT,
    )

    candidate = next(row for row in payload["rows"] if row["icao"] == "KBKF")
    assert candidate["settlement_source_audit_status"] == "match"
    assert candidate["settlement_source_station"] == "KBKF"
    assert candidate["scanner_block_reason"] != "blocked_source_mismatch"
    assert "settlement_source_blockers" not in candidate


def test_generator_blocks_settlement_source_mismatch(tmp_path: Path) -> None:
    day_state = tmp_path / "day_state.json"
    settlement = tmp_path / "settlement.json"
    write_day_state(day_state, icao="KBKF")
    settlement.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "icao": "KBKF",
                        "local_date": "2026-05-21",
                        "source_match_status": "mismatch",
                        "configured_station_hint": "KDEN",
                        "polymarket_station_hint": "KBKF",
                        "polymarket_resolution_family": "WU",
                        "event_url": "https://example.test/market",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    feature_log = tmp_path / "features.jsonl"
    rows = [
        base_row(
            city="Denver",
            icao="KBKF",
            timestamp_utc="2026-05-21T05:00:00Z",
            current_temp_c=27.8,
            day_max_c=27.8,
            strike_c=82,
            market_prob=0.22,
            contract_label="82-83°F",
        ),
        base_row(
            city="Denver",
            icao="KBKF",
            timestamp_utc="2026-05-21T06:00:00Z",
            current_temp_c=28.33,
            day_max_c=28.33,
            strike_c=82,
            market_prob=0.22,
            contract_label="82-83°F",
        ),
        base_row(
            city="Denver",
            icao="KBKF",
            timestamp_utc="2026-05-21T07:30:00Z",
            current_temp_c=28.33,
            day_max_c=28.33,
            strike_c=82,
            market_prob=0.22,
            contract_label="82-83°F",
        ),
    ]
    feature_log.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")

    payload = build_payload(
        feature_log_jsonl=feature_log,
        day_state_json=day_state,
        settlement_source_audit_json=settlement,
        current=CURRENT,
    )

    candidate = next(row for row in payload["rows"] if row["icao"] == "KBKF")
    assert candidate["settlement_source_audit_status"] == "mismatch"
    assert candidate["settlement_source_blockers"] == ["settlement_source_mismatch:KDEN!=KBKF"]
    assert candidate["scanner_live_eligible"] is False
    assert candidate["scanner_block_reason"] == "blocked_source_mismatch"
    assert "settlement_source_mismatch:KDEN!=KBKF" in candidate["thermal_core_source_risk"]


def test_generator_creates_yes_ladder_hot_for_touched_bucket_lag(tmp_path: Path) -> None:
    day_state = tmp_path / "day_state.json"
    write_day_state(day_state)
    rows = [
        base_row(timestamp_utc="2026-05-21T05:00:00Z", current_temp_c=24, day_max_c=24, strike_c=25, market_prob=0.25),
        base_row(timestamp_utc="2026-05-21T06:00:00Z", current_temp_c=25, day_max_c=25, strike_c=25, market_prob=0.25),
        base_row(timestamp_utc="2026-05-21T07:30:00Z", current_temp_c=25, day_max_c=25, strike_c=25, market_prob=0.25),
    ]

    candidates = build_candidates(feature_rows=rows, day_state_json=day_state, current=CURRENT)

    ladder = next(row for row in candidates if row["thermal_core_label"] == "yes_ladder_hot")
    assert ladder["side"] == "YES"
    assert ladder["strategy_code"] == "THERMAL_CORE_yes_ladder_hot"
    assert ladder["yes_ladder_exit_required"] is True
    assert ladder["hold_to_settlement_allowed"] is False


def test_generator_rejects_previous_day_market_price_for_hot_lag(tmp_path: Path) -> None:
    day_state = tmp_path / "day_state.json"
    write_day_state(day_state, icao="WMKK")
    rows = [
        base_row(
            city="Kuala Lumpur",
            icao="WMKK",
            target_local_date="2026-06-08",
            timestamp_utc="2026-06-08T05:00:00Z",
            current_temp_c=32,
            day_max_c=32,
            strike_c=33,
            market_prob=0.0005,
            polymarket_url="https://polymarket.com/event/highest-temperature-in-kuala-lumpur-on-june-7-2026",
            odds_updated_at="2026-06-07T13:08:21Z",
        ),
        base_row(
            city="Kuala Lumpur",
            icao="WMKK",
            target_local_date="2026-06-08",
            timestamp_utc="2026-06-08T06:48:37Z",
            current_temp_c=33,
            day_max_c=33,
            strike_c=33,
            market_prob=0.0005,
            polymarket_url="https://polymarket.com/event/highest-temperature-in-kuala-lumpur-on-june-7-2026",
            odds_updated_at="2026-06-07T13:08:21Z",
        ),
        base_row(
            city="Kuala Lumpur",
            icao="WMKK",
            target_local_date="2026-06-08",
            timestamp_utc="2026-06-08T07:10:00Z",
            current_temp_c=33,
            day_max_c=33,
            strike_c=33,
            market_prob=0.0005,
            polymarket_url="https://polymarket.com/event/highest-temperature-in-kuala-lumpur-on-june-7-2026",
            odds_updated_at="2026-06-07T13:08:21Z",
        ),
    ]

    candidates = build_candidates(
        feature_rows=rows,
        day_state_json=day_state,
        current=datetime(2026, 6, 8, 7, 15, tzinfo=timezone.utc),
    )

    assert not any(row["candidate_side_price"] == 0.0005 for row in candidates)
    assert not any(row["thermal_core_label"] == "yes_ladder_hot" for row in candidates)
    forced = next(row for row in candidates if row.get("thermal_core_forced_actual_bucket_quote_scan"))
    assert forced["bucket_c"] == 33.0
    assert forced["candidate_side_price"] == 0.5


def test_generator_marks_current_extreme_strategy_price_untrusted(tmp_path: Path) -> None:
    day_state = tmp_path / "day_state.json"
    write_day_state(day_state, icao="WMKK")
    rows = [
        base_row(
            city="Kuala Lumpur",
            icao="WMKK",
            target_local_date="2026-06-08",
            timestamp_utc="2026-06-08T05:00:00Z",
            current_temp_c=32,
            day_max_c=32,
            strike_c=33,
            market_prob=0.0005,
        ),
        base_row(
            city="Kuala Lumpur",
            icao="WMKK",
            target_local_date="2026-06-08",
            timestamp_utc="2026-06-08T06:48:37Z",
            current_temp_c=33,
            day_max_c=33,
            strike_c=33,
            market_prob=0.0005,
        ),
        base_row(
            city="Kuala Lumpur",
            icao="WMKK",
            target_local_date="2026-06-08",
            timestamp_utc="2026-06-08T06:48:37Z",
            current_temp_c=33,
            day_max_c=33,
            strike_c=34,
            market_prob=0.5,
        ),
    ]

    candidates = build_candidates(
        feature_rows=rows,
        day_state_json=day_state,
        current=datetime(2026, 6, 8, 7, 15, tzinfo=timezone.utc),
    )

    confirmed = next(row for row in candidates if row["thermal_core_label"] == "confirmed_bucket_lag")
    assert confirmed["candidate_side_price"] == 0.0005
    assert confirmed["candidate_price_trust_status"] == "untrusted"
    assert confirmed["candidate_price_untrusted_reason"] == "untrusted_extreme_thermal_core_strategy_price"
    assert confirmed["thermal_core_price_quality"] == "untrusted"


def test_generator_summary_counts_untrusted_prices(tmp_path: Path) -> None:
    day_state = tmp_path / "day_state.json"
    write_day_state(day_state, icao="WMKK")
    feature_log = tmp_path / "features.jsonl"
    rows = [
        base_row(
            city="Kuala Lumpur",
            icao="WMKK",
            target_local_date="2026-06-08",
            timestamp_utc="2026-06-08T05:00:00Z",
            current_temp_c=32,
            day_max_c=32,
            strike_c=33,
            market_prob=0.0005,
        ),
        base_row(
            city="Kuala Lumpur",
            icao="WMKK",
            target_local_date="2026-06-08",
            timestamp_utc="2026-06-08T06:48:37Z",
            current_temp_c=33,
            day_max_c=33,
            strike_c=33,
            market_prob=0.0005,
        ),
        base_row(
            city="Kuala Lumpur",
            icao="WMKK",
            target_local_date="2026-06-08",
            timestamp_utc="2026-06-08T06:48:37Z",
            current_temp_c=33,
            day_max_c=33,
            strike_c=34,
            market_prob=0.5,
        ),
    ]
    feature_log.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")

    payload = build_payload(
        feature_log_jsonl=feature_log,
        day_state_json=day_state,
        current=datetime(2026, 6, 8, 7, 15, tzinfo=timezone.utc),
    )

    summary = payload["summary"]
    assert summary["untrusted_price_rows"] >= 1
    assert summary["by_untrusted_price_reason"] == {
        "untrusted_extreme_thermal_core_strategy_price": summary["untrusted_price_rows"]
    }
    assert "WMKK" in summary["untrusted_price_icaos"]


def test_generator_creates_printed_bucket_market_lag_for_cheap_printed_bucket(tmp_path: Path) -> None:
    day_state = tmp_path / "day_state.json"
    write_day_state(day_state)
    rows = [
        base_row(timestamp_utc="2026-05-21T05:00:00Z", current_temp_c=24, day_max_c=24, strike_c=25, market_prob=0.22),
        base_row(timestamp_utc="2026-05-21T06:00:00Z", current_temp_c=25, day_max_c=25, strike_c=25, market_prob=0.22),
        base_row(timestamp_utc="2026-05-21T07:30:00Z", current_temp_c=25, day_max_c=25, strike_c=25, market_prob=0.22),
    ]

    candidates = build_candidates(feature_rows=rows, day_state_json=day_state, current=CURRENT)

    printed = next(row for row in candidates if row["thermal_core_label"] == "printed_bucket_market_lag")
    assert printed["side"] == "YES"
    assert printed["strategy_code"] == "THERMAL_CORE_printed_bucket_market_lag"
    assert printed["printed_bucket_exit_required"] is True
    assert printed["hold_to_settlement_allowed"] is False
    assert printed["thermal_core_lesson_source"] == "operator_lessons_paris_shanghai_warsaw_austin_milan_helsinki"


def test_generator_aligns_us_fahrenheit_range_bucket_for_printed_lag(tmp_path: Path) -> None:
    day_state = tmp_path / "day_state.json"
    write_day_state(day_state, icao="KAUS")
    rows = [
        base_row(
            city="Austin",
            icao="KAUS",
            timestamp_utc="2026-05-21T05:00:00Z",
            current_temp_c=27.8,
            day_max_c=27.8,
            strike_c=82,
            market_prob=0.22,
            contract_label="82-83°F",
        ),
        base_row(
            city="Austin",
            icao="KAUS",
            timestamp_utc="2026-05-21T06:00:00Z",
            current_temp_c=28.33,
            day_max_c=28.33,
            strike_c=82,
            market_prob=0.22,
            contract_label="82-83°F",
        ),
        base_row(
            city="Austin",
            icao="KAUS",
            timestamp_utc="2026-05-21T07:30:00Z",
            current_temp_c=28.33,
            day_max_c=28.33,
            strike_c=82,
            market_prob=0.22,
            contract_label="82-83°F",
        ),
    ]

    candidates = build_candidates(feature_rows=rows, day_state_json=day_state, current=CURRENT)

    printed = next(row for row in candidates if row["thermal_core_label"] == "printed_bucket_market_lag")
    assert printed["bucket_c"] == 82.0
    assert printed["actual_market_bucket"] == 82
    assert printed["current_market_bucket"] == 82
    assert printed["thermal_core_raw_actual_market_bucket"] == 83
    assert printed["thermal_core_bucket_display"] == "82-83°F"
    assert printed["candidate_side_price"] == 0.22


def test_generator_creates_confirmed_bucket_lag_from_lower_neighbor(tmp_path: Path) -> None:
    day_state = tmp_path / "day_state.json"
    write_day_state(day_state)
    rows = [
        base_row(timestamp_utc="2026-05-21T05:00:00Z", current_temp_c=19, day_max_c=19, strike_c=19, market_prob=0.92),
        base_row(timestamp_utc="2026-05-21T06:00:00Z", current_temp_c=20, day_max_c=20, strike_c=19, market_prob=0.92),
        base_row(timestamp_utc="2026-05-21T06:00:00Z", current_temp_c=20, day_max_c=20, strike_c=20, market_prob=0.08),
        base_row(timestamp_utc="2026-05-21T06:00:00Z", current_temp_c=20, day_max_c=20, strike_c=21, market_prob=0.01),
    ]

    candidates = build_candidates(feature_rows=rows, day_state_json=day_state, current=CURRENT)

    confirmed = next(row for row in candidates if row["thermal_core_label"] == "confirmed_bucket_lag")
    assert confirmed["side"] == "YES"
    assert confirmed["bucket_c"] == 20.0
    assert confirmed["thermal_core_confirmed_lag_direction"] == "from_below"
    assert confirmed["thermal_core_lower_neighbor_yes_probability"] == 0.92
    assert confirmed["thermal_core_lower_neighbor_overpriced"] is True


def test_generator_forces_actual_bucket_quote_scan_when_missing(tmp_path: Path) -> None:
    day_state = tmp_path / "day_state.json"
    write_day_state(day_state)
    rows = [
        base_row(timestamp_utc="2026-05-21T05:00:00Z", current_temp_c=24, day_max_c=24, strike_c=26, market_prob=0.32),
        base_row(timestamp_utc="2026-05-21T06:00:00Z", current_temp_c=25, day_max_c=25, strike_c=26, market_prob=0.32),
        base_row(timestamp_utc="2026-05-21T07:30:00Z", current_temp_c=24, day_max_c=25, strike_c=26, market_prob=0.32),
    ]

    candidates = build_candidates(feature_rows=rows, day_state_json=day_state, current=CURRENT)

    forced = next(row for row in candidates if row.get("thermal_core_forced_actual_bucket_quote_scan"))
    assert forced["thermal_core_label"] == "confirmed_bucket_lag"
    assert forced["side"] == "YES"
    assert forced["bucket_c"] == 25.0
    assert forced["thermal_core_upper_neighbor_yes_probability"] == 0.32


def test_generator_forces_actual_bucket_quote_scan_with_no_market_rows(tmp_path: Path) -> None:
    day_state = tmp_path / "day_state.json"
    write_day_state(day_state, icao="KLGA")
    rows = [
        base_row(
            city="NYC",
            icao="KLGA",
            timestamp_utc="2026-05-21T08:00:00Z",
            current_temp_c=15.6,
            day_max_c=15.6,
            strike_c=None,
            market_prob=None,
        )
    ]

    candidates = build_candidates(feature_rows=rows, day_state_json=day_state, current=CURRENT)

    forced = next(row for row in candidates if row.get("thermal_core_forced_actual_bucket_quote_scan"))
    assert forced["thermal_core_label"] == "confirmed_bucket_lag"
    assert forced["side"] == "YES"
    assert forced["bucket_unit"] == "F"
    assert forced["bucket_c"] == 60.0


def test_generator_creates_fast_warm_breakout_before_stall(tmp_path: Path) -> None:
    day_state = tmp_path / "day_state.json"
    write_day_state(day_state)
    rows = [
        base_row(timestamp_utc="2026-05-21T05:00:00Z", current_temp_c=20, day_max_c=20, strike_c=24, market_prob=0.2),
        base_row(timestamp_utc="2026-05-21T05:30:00Z", current_temp_c=22, day_max_c=22, strike_c=24, market_prob=0.2),
        base_row(timestamp_utc="2026-05-21T06:00:00Z", current_temp_c=23.2, day_max_c=23.2, strike_c=24, market_prob=0.2),
    ]

    candidates = build_candidates(feature_rows=rows, day_state_json=day_state, current=CURRENT)

    assert any(row["thermal_core_label"] == "fast_warm_breakout" for row in candidates)
    fast = next(row for row in candidates if row["thermal_core_label"] == "fast_warm_breakout")
    assert fast["side"] == "YES"
    assert fast["thermal_core_warm_rate_60m_c_h"] >= 3.0


def test_generator_creates_pre_peak_stall_upper_no_before_price_runs_away(tmp_path: Path) -> None:
    day_state = tmp_path / "day_state.json"
    write_day_state(day_state)
    rows = [
        base_row(timestamp_utc="2026-05-21T07:00:00Z", current_temp_c=23.8, day_max_c=23.8, strike_c=25, market_prob=0.32),
        base_row(timestamp_utc="2026-05-21T07:45:00Z", current_temp_c=24.0, day_max_c=24.0, strike_c=25, market_prob=0.32),
        base_row(timestamp_utc="2026-05-21T08:30:00Z", current_temp_c=24.1, day_max_c=24.1, strike_c=25, market_prob=0.32),
    ]

    candidates = build_candidates(feature_rows=rows, day_state_json=day_state, current=CURRENT)

    pre_peak = next(row for row in candidates if row["thermal_core_label"] == "pre_peak_stall_upper_NO")
    assert pre_peak["side"] == "NO"
    assert pre_peak["scanner_live_eligible"] is False
    assert pre_peak["thermal_core_trade_permission"] == "shadow_priority"


def test_generator_bridges_source_post_peak_upper_no_candidate(tmp_path: Path) -> None:
    features = tmp_path / "features.jsonl"
    day_state = tmp_path / "day_state.json"
    source_thermal = tmp_path / "source_thermal.json"
    features.write_text("", encoding="utf-8")
    day_state.write_text("{}", encoding="utf-8")
    source_thermal.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "icao": "KLAX",
                        "city": "Los Angeles",
                        "local_date": "2026-05-22",
                        "opportunity_class": "post_peak_upper_NO_candidate",
                        "issues": [],
                        "actual_bucket": 67,
                        "upper_yes_bucket": 74,
                        "upper_yes_max": 0.425,
                        "current_c": 16.0,
                        "day_max_c": 19.4,
                        "peak_local": "16:00",
                        "stall_h": 1.25,
                        "warm60_c_h": 0.0,
                        "thermal_class": "slow_warm+post_peak_stall+model_too_hot",
                        "thermal_points": 15,
                        "metar_age_min": 5,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    payload = build_payload(feature_log_jsonl=features, day_state_json=day_state, source_thermal_json=source_thermal)
    row = payload["rows"][0]

    assert row["icao"] == "KLAX"
    assert row["thermal_core_label"] == "post_peak_upper_NO"
    assert row["side"] == "NO"
    assert row["bucket_c"] == 74.0
    assert row["yes_probability"] == 0.425
    assert row["thermal_core_source_bridge"] is True
    assert row["thermal_core_peak_hour"] == 16.0
    assert row["thermal_core_post_peak_stall_h"] == 1.25


def test_generator_bridges_source_pre_peak_stall_upper_no_candidate(tmp_path: Path) -> None:
    features = tmp_path / "features.jsonl"
    day_state = tmp_path / "day_state.json"
    source_thermal = tmp_path / "source_thermal.json"
    features.write_text("", encoding="utf-8")
    day_state.write_text("{}", encoding="utf-8")
    source_thermal.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "icao": "LEMD",
                        "city": "Madrid",
                        "local_date": "2026-05-22",
                        "opportunity_class": "pre_peak_stall_upper_NO_candidate",
                        "issues": [],
                        "actual_bucket": 32,
                        "upper_yes_bucket": 33,
                        "upper_yes_max": 0.31,
                        "current_c": 31.8,
                        "day_max_c": 32.0,
                        "peak_local": "12:30",
                        "stall_h": 0.25,
                        "warm30_c_h": 0.1,
                        "warm60_c_h": 0.2,
                        "expected_remaining_gain_c": 0.4,
                        "thermal_class": "slow_warm",
                        "thermal_points": 12,
                        "metar_age_min": 7,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    payload = build_payload(feature_log_jsonl=features, day_state_json=day_state, source_thermal_json=source_thermal)
    row = payload["rows"][0]

    assert row["icao"] == "LEMD"
    assert row["thermal_core_label"] == "pre_peak_stall_upper_NO"
    assert row["side"] == "NO"
    assert row["bucket_c"] == 33.0
    assert row["yes_probability"] == 0.31
    assert row["thermal_core_source_bridge"] is True
    assert row["thermal_core_warm_rate_30m_c_h"] == 0.1
    assert row["thermal_core_pre_peak_stall_strength"] == "candidate"


def test_generator_bridges_source_pre_peak_stall_watch_for_paper_collection(tmp_path: Path) -> None:
    features = tmp_path / "features.jsonl"
    day_state = tmp_path / "day_state.json"
    source_thermal = tmp_path / "source_thermal.json"
    features.write_text("", encoding="utf-8")
    day_state.write_text("{}", encoding="utf-8")
    source_thermal.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "icao": "KATL",
                        "city": "Atlanta",
                        "local_date": "2026-05-24",
                        "opportunity_class": "pre_peak_stall_upper_NO_watch",
                        "issues": [],
                        "actual_bucket": 84,
                        "upper_yes_bucket": 88,
                        "upper_yes_max": 0.24,
                        "current_c": 28.0,
                        "day_max_c": 28.9,
                        "peak_local": "11:40",
                        "stall_h": None,
                        "warm30_c_h": 0.6,
                        "warm60_c_h": 1.8,
                        "expected_remaining_gain_c": 1.0,
                        "thermal_class": "normal",
                        "thermal_points": 9,
                        "metar_age_min": 4,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    payload = build_payload(feature_log_jsonl=features, day_state_json=day_state, source_thermal_json=source_thermal)
    row = payload["rows"][0]

    assert row["icao"] == "KATL"
    assert row["thermal_core_label"] == "pre_peak_stall_upper_NO"
    assert row["side"] == "NO"
    assert row["thermal_core_pre_peak_stall_strength"] == "watch"
    assert row["scanner_live_eligible"] is False


def test_generator_keeps_forecast_conflict_pre_peak_candidate_in_shadow(tmp_path: Path) -> None:
    features = tmp_path / "features.jsonl"
    day_state = tmp_path / "day_state.json"
    source_thermal = tmp_path / "source_thermal.json"
    features.write_text("", encoding="utf-8")
    day_state.write_text("{}", encoding="utf-8")
    source_thermal.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "icao": "ZUUU",
                        "city": "Chengdu",
                        "local_date": "2026-05-23",
                        "opportunity_class": "pre_peak_stall_upper_NO_candidate",
                        "issues": ["forecast_conflict"],
                        "actual_bucket": 27,
                        "upper_yes_bucket": 31,
                        "upper_yes_max": 0.295,
                        "current_c": 27.0,
                        "day_max_c": 27.0,
                        "peak_local": "12:30",
                        "stall_h": None,
                        "warm30_c_h": 0.0,
                        "warm60_c_h": 0.0,
                        "expected_remaining_gain_c": 0.4,
                        "thermal_class": "source_conflict+slow_warm",
                        "thermal_points": 12,
                        "source_flags": ["taf_conflict", "nowcast_conflict"],
                        "metar_age_min": 7,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    payload = build_payload(feature_log_jsonl=features, day_state_json=day_state, source_thermal_json=source_thermal)
    row = payload["rows"][0]

    assert row["icao"] == "ZUUU"
    assert row["thermal_core_label"] == "pre_peak_stall_upper_NO"
    assert row["side"] == "NO"
    assert row["thermal_core_source_bridge_warnings"] == ["forecast_conflict"]
    assert "source_conflict" not in row["thermal_core_class"]
    assert "forecast_conflict" in row["thermal_core_class"]
    assert row["scanner_live_eligible"] is False
    assert row["thermal_core_expected_remaining_gain_c"] == 0.4


def test_generator_drops_hard_source_conflict_pre_peak_candidate(tmp_path: Path) -> None:
    features = tmp_path / "features.jsonl"
    day_state = tmp_path / "day_state.json"
    source_thermal = tmp_path / "source_thermal.json"
    features.write_text("", encoding="utf-8")
    day_state.write_text("{}", encoding="utf-8")
    source_thermal.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "icao": "ZUUU",
                        "city": "Chengdu",
                        "local_date": "2026-05-23",
                        "opportunity_class": "pre_peak_stall_upper_NO_candidate",
                        "issues": ["source_conflict"],
                        "actual_bucket": 27,
                        "upper_yes_bucket": 31,
                        "upper_yes_max": 0.295,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    payload = build_payload(feature_log_jsonl=features, day_state_json=day_state, source_thermal_json=source_thermal)

    assert payload["rows"] == []


def test_generator_drops_stale_source_bridge_rows_when_report_is_dated(tmp_path: Path) -> None:
    features = tmp_path / "features.jsonl"
    day_state = tmp_path / "day_state.json"
    source_thermal = tmp_path / "source_thermal.json"
    features.write_text("", encoding="utf-8")
    day_state.write_text("{}", encoding="utf-8")
    source_thermal.write_text(
        json.dumps(
            {
                "generated_at_utc": "2026-05-24T16:34:12+00:00",
                "summary": {"local_date": "2026-05-24"},
                "rows": [
                    {
                        "icao": "KLAX",
                        "city": "Los Angeles / LAX",
                        "local_date": "2026-05-24",
                        "opportunity_class": "post_peak_upper_NO_candidate",
                        "issues": [],
                        "actual_bucket": 63,
                        "upper_yes_bucket": 66,
                        "upper_yes_max": 0.42,
                        "current_c": 17.0,
                        "day_max_c": 17.2,
                        "peak_local": "16:00",
                        "stall_h": 1.0,
                        "thermal_class": "post_peak_stall",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    payload = build_payload(
        feature_log_jsonl=features,
        day_state_json=day_state,
        source_thermal_json=source_thermal,
        current=datetime(2026, 5, 27, 12, 0, tzinfo=timezone.utc),
    )

    assert payload["rows"] == []
