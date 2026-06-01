from __future__ import annotations

import json
from pathlib import Path

from scripts.source_thermal_movement_audit import _opportunity_and_issues, build_payload, read_jsonl, run_audit


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")


def test_read_jsonl_can_tail_large_runtime_log(tmp_path: Path) -> None:
    path = tmp_path / "features.jsonl"
    write_jsonl(path, [{"row": 1}, {"row": 2}, {"row": 3}])

    assert read_jsonl(path, max_rows=2) == [{"row": 2}, {"row": 3}]


def test_read_jsonl_can_tail_by_bytes(tmp_path: Path) -> None:
    path = tmp_path / "features.jsonl"
    write_jsonl(path, [{"row": 1}, {"row": 2}, {"row": 3}])

    assert read_jsonl(path, max_bytes=20) == [{"row": 3}]


def test_opportunity_detects_pre_peak_stall_upper_no_candidate() -> None:
    opportunity, issues, next_action = _opportunity_and_issues(
        rows=[
            {"strike_c": 24, "market_prob": 0.72},
            {"strike_c": 25, "market_prob": 0.32},
        ],
        actual_bucket=24,
        current_bucket=24,
        movement_status="slow_warm",
        topology_status="child_market_open",
        source_grade="B",
        source_flags=[],
    )

    assert issues == []
    assert opportunity == "pre_peak_stall_upper_NO_candidate"
    assert next_action == "operator_review_pre_peak_upper_no_before_reprice"


def test_opportunity_detects_normal_day_stalling_before_peak() -> None:
    opportunity, issues, next_action = _opportunity_and_issues(
        rows=[
            {"strike_c": 24, "market_prob": 0.70},
            {"strike_c": 25, "market_prob": 0.28},
        ],
        actual_bucket=24,
        current_bucket=24,
        movement_status="normal",
        topology_status="child_market_open",
        source_grade="B",
        source_flags=[],
        warm30_c_h=0.2,
        warm60_c_h=0.6,
        expected_remaining_gain_c=0.8,
    )

    assert issues == []
    assert opportunity == "pre_peak_stall_upper_NO_candidate"
    assert next_action == "operator_review_pre_peak_upper_no_before_reprice"


def test_opportunity_collects_partial_pre_peak_stall_watch() -> None:
    opportunity, issues, next_action = _opportunity_and_issues(
        rows=[
            {"strike_c": 84, "market_prob": 0.62},
            {"strike_c": 88, "market_prob": 0.24},
        ],
        actual_bucket=84,
        current_bucket=84,
        movement_status="normal",
        topology_status="child_market_open",
        source_grade="B",
        source_flags=[],
        warm30_c_h=0.5,
        warm60_c_h=1.9,
        expected_remaining_gain_c=2.0,
    )

    assert issues == []
    assert opportunity == "pre_peak_stall_upper_NO_watch"
    assert next_action == "collect_pre_peak_upper_no_watch_snapshots"


def test_forecast_conflict_does_not_hide_pre_peak_shadow_candidate() -> None:
    opportunity, issues, next_action = _opportunity_and_issues(
        rows=[
            {"strike_c": 27, "market_prob": 0.68},
            {"strike_c": 31, "market_prob": 0.29},
        ],
        actual_bucket=27,
        current_bucket=27,
        movement_status="slow_warm",
        topology_status="child_market_open",
        source_grade="C",
        source_flags=["taf_conflict", "nowcast_conflict"],
    )

    assert "forecast_conflict" in issues
    assert "source_conflict" not in issues
    assert opportunity == "pre_peak_stall_upper_NO_candidate"
    assert next_action == "operator_review_pre_peak_upper_no_before_reprice"


def test_hard_source_conflict_still_marks_trade_unsafe() -> None:
    opportunity, issues, _next_action = _opportunity_and_issues(
        rows=[
            {"strike_c": 27, "market_prob": 0.68},
            {"strike_c": 31, "market_prob": 0.29},
        ],
        actual_bucket=27,
        current_bucket=27,
        movement_status="slow_warm",
        topology_status="child_market_open",
        source_grade="C",
        source_flags=["wu_metar_divergence"],
    )

    assert "source_conflict" in issues
    assert opportunity == "pre_peak_stall_upper_NO_candidate"


def test_audit_flags_missing_confirmed_bucket_scan(tmp_path: Path) -> None:
    features = tmp_path / "features.jsonl"
    day_state = tmp_path / "day_state.json"
    topology = tmp_path / "topology.json"
    write_jsonl(
        features,
        [
            {
                "icao": "RKSI",
                "city": "Seoul",
                "target_local_date": "2026-05-21",
                "timestamp_utc": "2026-05-21T06:00:00Z",
                "current_temp_c": 18.0,
                "day_max_c": 18.0,
                "strike_c": 21,
                "market_prob": 0.30,
            },
            {
                "icao": "RKSI",
                "city": "Seoul",
                "target_local_date": "2026-05-21",
                "timestamp_utc": "2026-05-21T07:00:00Z",
                "current_temp_c": 19.0,
                "day_max_c": 19.0,
                "strike_c": 21,
                "market_prob": 0.25,
            },
            {
                "icao": "RKSI",
                "city": "Seoul",
                "target_local_date": "2026-05-21",
                "timestamp_utc": "2026-05-21T08:30:00Z",
                "current_temp_c": 20.0,
                "day_max_c": 20.0,
                "strike_c": 21,
                "market_prob": 0.05,
            },
        ],
    )
    day_state.write_text(
        json.dumps(
            {
                "RKSI": {
                    "date": "2026-05-21",
                    "last_day_state_info": {
                        "state": "STALLING",
                        "temperature_phase": "past_peak",
                        "trading_bias": "avoid_upper_tail",
                    },
                    "last_source_qc_info": {"source_quality_grade": "C", "source_conflict_flags": []},
                }
            }
        ),
        encoding="utf-8",
    )
    topology.write_text(json.dumps({"rows": [{"icao": "RKSI", "topology_status": "ok"}]}), encoding="utf-8")

    payload = build_payload(local_date="2026-05-21", feature_log_jsonl=features, day_state_json=day_state, topology_json=topology)
    row = payload["rows"][0]

    assert row["actual_bucket"] == 20
    assert row["actual_bucket_scanned"] is False
    assert row["opportunity_class"] == "missing_confirmed_bucket_quote_scan"
    assert "actual_bucket_not_scanned" in row["issues"]


def test_audit_uses_quote_enricher_rows_for_actual_bucket_scan(tmp_path: Path) -> None:
    features = tmp_path / "features.jsonl"
    day_state = tmp_path / "day_state.json"
    topology = tmp_path / "topology.json"
    quote_enricher = tmp_path / "quote_enricher.json"
    write_jsonl(
        features,
        [
            {
                "icao": "RKSI",
                "city": "Seoul",
                "target_local_date": "2026-05-21",
                "timestamp_utc": "2026-05-21T08:30:00Z",
                "current_temp_c": 20.0,
                "day_max_c": 20.0,
                "strike_c": 21,
                "market_prob": 0.05,
            },
        ],
    )
    day_state.write_text(
        json.dumps(
            {
                "RKSI": {
                    "date": "2026-05-21",
                    "last_day_state_info": {
                        "state": "STALLING",
                        "temperature_phase": "past_peak",
                        "trading_bias": "avoid_upper_tail",
                    },
                    "last_source_qc_info": {"source_quality_grade": "C", "source_conflict_flags": []},
                }
            }
        ),
        encoding="utf-8",
    )
    topology.write_text(json.dumps({"rows": [{"icao": "RKSI", "topology_status": "ok"}]}), encoding="utf-8")
    quote_enricher.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "icao": "RKSI",
                        "city": "Seoul",
                        "local_date": "2026-05-21",
                        "bucket_c": 20,
                        "fresh_yes_price": 0.24,
                        "quote_updated_at_utc": "2026-05-21T08:31:00Z",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    payload = build_payload(
        local_date="2026-05-21",
        feature_log_jsonl=features,
        day_state_json=day_state,
        topology_json=topology,
        quote_enricher_json=quote_enricher,
    )
    row = payload["rows"][0]

    assert row["actual_bucket"] == 20
    assert row["actual_bucket_scanned"] is True
    assert "actual_bucket_not_scanned" not in row["issues"]


def test_audit_uses_city_local_date_and_topology_children_for_actual_bucket_scan(tmp_path: Path) -> None:
    features = tmp_path / "features.jsonl"
    day_state = tmp_path / "day_state.json"
    topology = tmp_path / "topology.json"
    write_jsonl(
        features,
        [
            {
                "icao": "NZWN",
                "city": "Wellington",
                "target_local_date": "2026-05-23",
                "timestamp_utc": "2026-05-22T17:00:00Z",
                "current_temp_c": 16.0,
                "day_max_c": 17.0,
                "strike_c": 15,
                "market_prob": 0.84,
            }
        ],
    )
    day_state.write_text(
        json.dumps(
            {
                "LLBG": {"date": "2026-05-22"},
                "NZWN": {
                    "date": "2026-05-23",
                    "last_day_state_info": {"state": "PRE_SUNRISE", "temperature_phase": "morning_build"},
                    "last_source_qc_info": {"source_quality_grade": "B"},
                },
            }
        ),
        encoding="utf-8",
    )
    topology.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "icao": "NZWN",
                        "city": "Wellington",
                        "local_date": "2026-05-23",
                        "topology_status": "child_market_open",
                        "child_markets": [
                            {"label": "15", "yes_price": 0.84},
                            {"label": "16", "yes_price": 0.145},
                            {"label": "17", "yes_price": 0.0145},
                            {"label": "≥19", "yes_price": 0.0035},
                        ],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    payload = build_payload(feature_log_jsonl=features, day_state_json=day_state, topology_json=topology)
    row = next(row for row in payload["rows"] if row["icao"] == "NZWN")

    assert row["local_date"] == "2026-05-23"
    assert row["actual_bucket"] == 17
    assert row["actual_bucket_scanned"] is True
    assert row["scanned_strikes"] == [15, 16, 17, 19]
    assert "actual_bucket_not_scanned" not in row["issues"]


def test_audit_treats_fahrenheit_range_raw_title_as_actual_scan(tmp_path: Path) -> None:
    features = tmp_path / "features.jsonl"
    day_state = tmp_path / "day_state.json"
    topology = tmp_path / "topology.json"
    write_jsonl(
        features,
        [
            {
                "icao": "KLAX",
                "city": "Los Angeles",
                "target_local_date": "2026-05-22",
                "timestamp_utc": "2026-05-22T23:00:00Z",
                "current_temp_c": 16.0,
                "day_max_c": 19.4,
                "strike_c": 68,
                "market_prob": 0.01,
            }
        ],
    )
    day_state.write_text(
        json.dumps(
            {
                "KLAX": {
                    "date": "2026-05-22",
                    "last_day_state_info": {"state": "STALLING", "temperature_phase": "past_peak"},
                    "last_source_qc_info": {"source_quality_grade": "B"},
                }
            }
        ),
        encoding="utf-8",
    )
    topology.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "icao": "KLAX",
                        "city": "Los Angeles",
                        "local_date": "2026-05-22",
                        "topology_status": "child_market_open",
                        "child_markets": [
                            {"label": "66", "raw_title": "66-67°F", "yes_price": 0.9995},
                            {"label": "68", "raw_title": "68-69°F", "yes_price": 0.0005},
                        ],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    payload = build_payload(local_date="2026-05-22", feature_log_jsonl=features, day_state_json=day_state, topology_json=topology)
    row = payload["rows"][0]

    assert row["actual_bucket"] == 67
    assert row["actual_bucket_scanned"] is True
    assert row["scanned_strikes"] == [66, 67, 68, 69]
    assert row["upper_yes_bucket"] == 68
    assert row["upper_yes_max"] == 0.01
    assert "actual_bucket_not_scanned" not in row["issues"]


def test_audit_treats_or_below_market_as_actual_scan(tmp_path: Path) -> None:
    features = tmp_path / "features.jsonl"
    day_state = tmp_path / "day_state.json"
    topology = tmp_path / "topology.json"
    write_jsonl(
        features,
        [
            {
                "icao": "EHAM",
                "city": "Amsterdam",
                "target_local_date": "2026-05-23",
                "timestamp_utc": "2026-05-23T05:00:00Z",
                "current_temp_c": 18.0,
                "day_max_c": 18.0,
                "strike_c": 27,
                "market_prob": 0.44,
            }
        ],
    )
    day_state.write_text(
        json.dumps(
            {
                "EHAM": {
                    "date": "2026-05-23",
                    "last_day_state_info": {"state": "STALLING", "temperature_phase": "past_peak"},
                    "last_source_qc_info": {"source_quality_grade": "C"},
                }
            }
        ),
        encoding="utf-8",
    )
    topology.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "icao": "EHAM",
                        "city": "Amsterdam",
                        "local_date": "2026-05-23",
                        "topology_status": "child_market_open",
                        "child_markets": [
                            {"label": "≤21", "raw_title": "21°C or below", "yes_price": 0.0005},
                            {"label": "27", "raw_title": "27°C", "yes_price": 0.44},
                        ],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    payload = build_payload(local_date="2026-05-23", feature_log_jsonl=features, day_state_json=day_state, topology_json=topology)
    row = payload["rows"][0]

    assert row["actual_bucket"] == 18
    assert row["actual_bucket_scanned"] is True
    assert "actual_bucket_not_scanned" not in row["issues"]
    assert row["opportunity_class"] == "confirmed_bucket_lag_candidate"


def test_audit_detects_confirmed_bucket_lag_candidate(tmp_path: Path) -> None:
    features = tmp_path / "features.jsonl"
    day_state = tmp_path / "day_state.json"
    topology = tmp_path / "topology.json"
    write_jsonl(
        features,
        [
            {
                "icao": "ZSPD",
                "city": "Shanghai",
                "target_local_date": "2026-05-21",
                "timestamp_utc": "2026-05-21T02:00:00Z",
                "current_temp_c": 24.0,
                "day_max_c": 24.0,
                "strike_c": 25,
                "market_prob": 0.25,
            },
            {
                "icao": "ZSPD",
                "city": "Shanghai",
                "target_local_date": "2026-05-21",
                "timestamp_utc": "2026-05-21T03:00:00Z",
                "current_temp_c": 25.0,
                "day_max_c": 25.0,
                "strike_c": 25,
                "market_prob": 0.55,
            },
            {
                "icao": "ZSPD",
                "city": "Shanghai",
                "target_local_date": "2026-05-21",
                "timestamp_utc": "2026-05-21T04:00:00Z",
                "current_temp_c": 23.0,
                "day_max_c": 25.0,
                "strike_c": 25,
                "market_prob": 0.65,
            },
        ],
    )
    day_state.write_text(
        json.dumps(
            {
                "ZSPD": {
                    "date": "2026-05-21",
                    "last_day_state_info": {"state": "STALLING", "temperature_phase": "past_peak"},
                    "last_source_qc_info": {"source_quality_grade": "B"},
                }
            }
        ),
        encoding="utf-8",
    )
    topology.write_text(json.dumps({"rows": [{"icao": "ZSPD", "topology_status": "ok"}]}), encoding="utf-8")

    payload = build_payload(local_date="2026-05-21", feature_log_jsonl=features, day_state_json=day_state, topology_json=topology)
    row = payload["rows"][0]

    assert row["actual_bucket"] == 25
    assert row["actual_bucket_scanned"] is True
    assert row["opportunity_class"] == "confirmed_bucket_lag_candidate"
    assert row["next_action"] == "operator_review_yes_current_bucket"


def test_audit_treats_open_ended_bucket_as_actual_scan(tmp_path: Path) -> None:
    features = tmp_path / "features.jsonl"
    day_state = tmp_path / "day_state.json"
    topology = tmp_path / "topology.json"
    write_jsonl(
        features,
        [
            {
                "icao": "RJTT",
                "city": "Tokyo",
                "target_local_date": "2026-05-21",
                "timestamp_utc": "2026-05-21T07:00:00Z",
                "current_temp_c": 23.0,
                "day_max_c": 24.0,
                "contract_label": "≥23",
                "market_bucket_values": [23],
                "market_prob": 0.99,
            },
        ],
    )
    day_state.write_text(
        json.dumps(
            {
                "RJTT": {
                    "date": "2026-05-21",
                    "last_day_state_info": {"state": "PEAK_LOCKED", "temperature_phase": "past_peak"},
                    "last_source_qc_info": {"source_quality_grade": "C"},
                }
            }
        ),
        encoding="utf-8",
    )
    topology.write_text(json.dumps({"rows": [{"icao": "RJTT", "topology_status": "ok"}]}), encoding="utf-8")

    payload = build_payload(local_date="2026-05-21", feature_log_jsonl=features, day_state_json=day_state, topology_json=topology)
    row = payload["rows"][0]

    assert row["actual_bucket"] == 24
    assert row["actual_bucket_scanned"] is True
    assert "actual_bucket_not_scanned" not in row["issues"]
    assert row["opportunity_class"] == "confirmed_bucket_seen_late"


def test_audit_prefers_quote_rows_over_stale_topology_failure(tmp_path: Path) -> None:
    features = tmp_path / "features.jsonl"
    day_state = tmp_path / "day_state.json"
    topology = tmp_path / "topology.json"
    write_jsonl(
        features,
        [
            {
                "icao": "LFPB",
                "city": "Paris",
                "target_local_date": "2026-05-21",
                "timestamp_utc": "2026-05-21T13:00:00Z",
                "current_temp_c": 24.0,
                "day_max_c": 24.0,
                "strike_c": 24,
                "market_prob": 0.72,
            },
        ],
    )
    day_state.write_text(
        json.dumps(
            {
                "LFPB": {
                    "date": "2026-05-21",
                    "last_day_state_info": {"state": "STALLING", "temperature_phase": "past_peak"},
                    "last_source_qc_info": {"source_quality_grade": "C"},
                }
            }
        ),
        encoding="utf-8",
    )
    topology.write_text(json.dumps({"rows": [{"icao": "LFPB", "topology_status": "fetch_failed"}]}), encoding="utf-8")

    payload = build_payload(local_date="2026-05-21", feature_log_jsonl=features, day_state_json=day_state, topology_json=topology)
    row = payload["rows"][0]

    assert row["actual_bucket_scanned"] is True
    assert "market_topology_unavailable" not in row["issues"]
    assert payload["summary"]["market_topology_unavailable"] == 0


def test_audit_filters_to_active_polymarket_cities_when_backfill_exists(tmp_path: Path) -> None:
    features = tmp_path / "features.jsonl"
    day_state = tmp_path / "day_state.json"
    topology = tmp_path / "topology.json"
    source_backfill = tmp_path / "source_backfill.json"
    write_jsonl(
        features,
        [
            {
                "icao": "KBKF",
                "city": "Denver",
                "target_local_date": "2026-05-30",
                "timestamp_utc": "2026-05-30T20:00:00Z",
                "current_temp_c": 20.0,
                "day_max_c": 20.0,
                "strike_c": 68,
                "market_prob": 0.70,
            },
            {
                "icao": "KDEN",
                "city": "Denver legacy",
                "target_local_date": "2026-05-30",
                "timestamp_utc": "2026-05-30T20:00:00Z",
                "current_temp_c": 20.0,
                "day_max_c": 20.0,
                "strike_c": 68,
                "market_prob": 0.70,
            },
        ],
    )
    day_state.write_text(
        json.dumps(
            {
                "KBKF": {"date": "2026-05-30", "last_source_qc_info": {"source_quality_grade": "B"}},
                "KDEN": {"date": "2026-05-30", "last_source_qc_info": {"source_quality_grade": "B"}},
            }
        ),
        encoding="utf-8",
    )
    topology.write_text(json.dumps({"rows": []}), encoding="utf-8")
    source_backfill.write_text(json.dumps({"rows": [{"icao": "KBKF", "polymarket_city": "Denver"}]}), encoding="utf-8")

    payload = build_payload(
        local_date="2026-05-30",
        feature_log_jsonl=features,
        day_state_json=day_state,
        topology_json=topology,
        source_backfill_json=source_backfill,
    )

    assert payload["summary"]["city_count"] == 1
    assert [row["icao"] for row in payload["rows"]] == ["KBKF"]


def test_run_audit_writes_outputs(tmp_path: Path) -> None:
    features = tmp_path / "features.jsonl"
    day_state = tmp_path / "day_state.json"
    topology = tmp_path / "topology.json"
    out_json = tmp_path / "out.json"
    out_csv = tmp_path / "out.csv"
    out_md = tmp_path / "out.md"
    write_jsonl(features, [])
    day_state.write_text(json.dumps({"LLBG": {"date": "2026-05-21"}}), encoding="utf-8")
    topology.write_text(json.dumps({"rows": []}), encoding="utf-8")

    payload = run_audit(
        local_date="2026-05-21",
        feature_log_jsonl=features,
        day_state_json=day_state,
        topology_json=topology,
        output_json=out_json,
        output_csv=out_csv,
        output_md=out_md,
    )

    assert payload["summary"]["city_count"] == 1
    assert out_json.exists()
    assert out_csv.exists()
    assert out_md.exists()
