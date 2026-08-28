import importlib.util
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

PATH = Path(__file__).resolve().parents[1] / "work" / "capture_temperature_ladder_books.py"
SPEC = importlib.util.spec_from_file_location("ladder_books", PATH)
MODULE = importlib.util.module_from_spec(SPEC); SPEC.loader.exec_module(MODULE)


def test_journal_heartbeat_cycles_is_bounded_and_configurable(monkeypatch):
    monkeypatch.delenv("WEATHER_LADDER_HEARTBEAT_CYCLES", raising=False)
    assert MODULE.journal_heartbeat_cycles() == 12
    monkeypatch.setenv("WEATHER_LADDER_HEARTBEAT_CYCLES", "72")
    assert MODULE.journal_heartbeat_cycles() == 72
    monkeypatch.setenv("WEATHER_LADDER_HEARTBEAT_CYCLES", "1")
    assert MODULE.journal_heartbeat_cycles() == 12
    monkeypatch.setenv("WEATHER_LADDER_HEARTBEAT_CYCLES", "999")
    assert MODULE.journal_heartbeat_cycles() == 288


def test_causal_market_clock_preserves_subsecond_precision():
    value = datetime(2026, 8, 24, 6, 32, 52, 287431, tzinfo=timezone.utc)

    assert MODULE.causal_clock_utc(value) == (
        "2026-08-24T06:32:52.287431+00:00"
    )


def test_event_source_contract_requires_exact_station_date_and_event_slug(tmp_path):
    contract_path = tmp_path / "source_contract.json"
    exact = {
        "icao": "CYYZ",
        "local_date": "2026-08-26",
        "event_slug": "highest-temperature-in-toronto-on-august-26-2026",
        "contract_hash": "a" * 64,
    }
    contract_path.write_text(json.dumps({"rows": [exact]}), encoding="utf-8")
    rows, status = MODULE.load_event_source_contract_rows(contract_path)
    assert status == "AVAILABLE"
    found, match = MODULE.exact_event_source_contract(dict(exact), rows)
    assert match == "EXACT_MATCH"
    assert found["contract_hash"] == "a" * 64

    wrong_generation_of_identity = dict(exact, local_date="2026-08-27")
    found, mismatch = MODULE.exact_event_source_contract(
        wrong_generation_of_identity, rows
    )
    assert found == {}
    assert mismatch == "SOURCE_CONTRACT_LOCAL_DATE_MISMATCH"


def test_event_source_contract_never_falls_back_to_neighbor_event() -> None:
    rows = [{
        "icao": "CYYZ",
        "local_date": "2026-08-26",
        "event_slug": "neighbor-event",
        "contract_hash": "b" * 64,
    }]
    found, status = MODULE.exact_event_source_contract({
        "icao": "CYYZ",
        "local_date": "2026-08-26",
        "event_slug": "wanted-event",
    }, rows)
    assert found == {}
    assert status == "SOURCE_CONTRACT_EVENT_SLUG_MISMATCH"


def _signature_row() -> dict:
    return {
        "fetch_status": "ok",
        "best_ask": 0.1,
        "best_bid": 0.09,
        "fill_1usd": {"fully_filled": True, "avg_price": 0.1},
        "weather_facts": {
            "current_temp_c": 30.0,
            "observed_max_c": 30.0,
            "wu_age_minutes": 5.0,
            "wu_fast_current": {
                "station": "ZHHH",
                "local_date": "2026-08-20",
                "observed_at_utc": "2026-08-20T10:00:00+00:00",
                "temp_c": 30.0,
                "running_daily_max_c": 30.0,
                "capture_generation_id": "g1",
            },
            "wu_intraday_settlement_station_observation": {
                "status": "PROVEN",
                "station": "ZHHH",
                "local_date": "2026-08-20",
                "station_day_max_native": 30.0,
                "source_payload_sha256": "a" * 64,
                "fetched_at_utc": "2026-08-20T10:01:00+00:00",
                "receipt_age_minutes_at_book_capture": 1.0,
                "capture_generation_id": "g1",
            },
        },
    }


def test_compact_signature_ignores_receipt_refresh_without_causal_change():
    row = _signature_row()
    refreshed = json.loads(json.dumps(row))
    refreshed["weather_facts"]["wu_age_minutes"] = 10.0
    refreshed["weather_facts"]["wu_fast_current"]["capture_generation_id"] = "g2"
    receipt = refreshed["weather_facts"]["wu_intraday_settlement_station_observation"]
    receipt["fetched_at_utc"] = "2026-08-20T10:06:00+00:00"
    receipt["receipt_age_minutes_at_book_capture"] = 0.5
    receipt["capture_generation_id"] = "g2"

    assert MODULE.compact_signature(refreshed) == MODULE.compact_signature(row)


def test_compact_signature_keeps_reached_temperature_changes():
    row = _signature_row()
    advanced = json.loads(json.dumps(row))
    advanced["weather_facts"]["current_temp_c"] = 31.0
    advanced["weather_facts"]["observed_max_c"] = 31.0
    advanced["weather_facts"]["wu_fast_current"]["temp_c"] = 31.0
    advanced["weather_facts"]["wu_fast_current"]["running_daily_max_c"] = 31.0
    source_changed = json.loads(json.dumps(row))
    source_changed["weather_facts"]["wu_intraday_settlement_station_observation"][
        "station_day_max_native"
    ] = 31.0

    assert MODULE.compact_signature(advanced) != MODULE.compact_signature(row)
    assert MODULE.compact_signature(source_changed) != MODULE.compact_signature(row)


def test_compact_signature_ignores_noncausal_weather_refresh():
    row = _signature_row()
    refreshed = json.loads(json.dumps(row))
    weather = refreshed["weather_facts"]
    weather["observation_utc"] = "2026-08-20T10:05:00+00:00"
    weather["current_temp_c"] = 29.5
    weather["wind_speed_knots"] = 12
    weather["dewpoint_c"] = 24.0
    weather["wu_intraday_settlement_station_observation"][
        "source_payload_sha256"
    ] = "b" * 64

    assert MODULE.compact_signature(refreshed) == MODULE.compact_signature(row)


def test_target_map_deduplicates_token_and_keeps_both_real_sides(tmp_path):
    rows = [
        {"active": True, "closed": False, "accepting_orders": True, "local_date": "2026-07-10", "icao": "VHHH", "side": "YES", "token_id": "yes", "bucket_label": "33"},
        {"active": True, "closed": False, "accepting_orders": True, "local_date": "2026-07-10", "icao": "VHHH", "side": "YES", "token_id": "yes", "bucket_label": "synthetic-alias"},
        {"active": True, "closed": False, "accepting_orders": True, "local_date": "2026-07-10", "icao": "VHHH", "side": "NO", "token_id": "no", "bucket_label": "33"},
    ]
    path = tmp_path / "cache.json"; path.write_text(json.dumps({"rows": rows}))
    targets = MODULE.load_targets(path, {"2026-07-10"})
    assert {row["token_id"] for row in targets} == {"yes", "no"}


def test_active_position_target_survives_market_roster_rollover(tmp_path):
    state = tmp_path / "state.json"
    state.write_text(json.dumps({
        "active_positions": {
            "CYYZ|2026-08-07": {
                "icao": "CYYZ",
                "settlement_station": "CYYZ",
                "market_date": "2026-08-07",
                "market_temperature_unit": "C",
                "event_slug": "toronto-august-7",
                "token_id": "held-token",
                "bucket_label": "27",
                "side": "YES",
            }
        }
    }))

    targets = MODULE.load_active_position_targets(state)

    assert targets == [{
        "icao": "CYYZ",
        "city": None,
        "city_slug": None,
        "local_date": "2026-08-07",
        "market_unit": "C",
        "bucket_c": 27.0,
        "bucket_label": "27",
        "side": "YES",
        "token_id": "held-token",
        "condition_id": None,
        "market_slug": None,
        "event_slug": "toronto-august-7",
        "event_url": None,
        "min_tick": None,
        "order_min_size": None,
        "liquidity": None,
        "volume": None,
        "active_paper_position": True,
        "active_position_key": "CYYZ|2026-08-07",
        "active_position_source": "airport_degree_transition_shadow_v1_state",
        "market_roster_target": False,
        "decision_influence": False,
    }]


def test_active_position_flag_is_merged_into_complete_market_target() -> None:
    merged = MODULE.merge_targets(
        [{
            "icao": "CYYZ", "local_date": "2026-08-07",
            "token_id": "held-token", "condition_id": "condition",
            "market_slug": "market-27", "bucket_label": "27",
        }],
        [{
            "icao": "CYYZ", "local_date": "2026-08-07",
            "token_id": "held-token", "active_paper_position": True,
            "active_position_key": "CYYZ|2026-08-07",
            "decision_influence": False,
        }],
    )

    assert len(merged) == 1
    assert merged[0]["condition_id"] == "condition"
    assert merged[0]["market_slug"] == "market-27"
    assert merged[0]["active_paper_position"] is True
    assert merged[0]["active_position_key"] == "CYYZ|2026-08-07"


def test_v12_frozen_token_is_tracked_only_during_its_station_day(tmp_path):
    state = tmp_path / "observer.json"
    state.write_text(json.dumps({
        "frozen_first_selection_by_station_date": {
            "CYYZ|2026-08-08": {
                "token_id": "frozen-token",
                "bucket_label": "26",
                "side": "YES",
            },
            "CYYZ|2026-08-07": {
                "token_id": "elapsed-token",
                "bucket_label": "25",
                "side": "YES",
            },
        }
    }))

    targets = MODULE.load_tracked_shadow_position_targets(
        state,
        reference_utc=datetime(2026, 8, 8, 12, 0, tzinfo=timezone.utc),
    )

    assert [row["token_id"] for row in targets] == ["frozen-token"]
    assert targets[0]["tracked_shadow_position"] is True
    assert targets[0]["market_roster_target"] is False
    assert targets[0]["decision_influence"] is False


def test_tracked_token_gets_current_event_identity_without_entering_roster() -> None:
    market = [{
        "icao": "CYYZ", "local_date": "2026-08-08",
        "token_id": "current-token", "event_slug": "toronto-aug-8",
        "market_slug": "toronto-26", "market_unit": "C",
        "market_roster_target": True,
    }]
    tracked = [{
        "icao": "CYYZ", "local_date": "2026-08-08",
        "token_id": "frozen-token", "event_slug": None,
        "tracked_shadow_position": True,
        "market_roster_target": False,
        "decision_influence": False,
    }]

    aligned = MODULE.align_observation_targets_to_market_events(market, tracked)
    merged = MODULE.merge_targets(market, aligned)

    frozen = next(row for row in merged if row["token_id"] == "frozen-token")
    assert frozen["event_slug"] == "toronto-aug-8"
    assert frozen["market_unit"] == "C"
    assert frozen["market_roster_target"] is False


def test_one_dollar_fill_walks_real_asks():
    fill = MODULE.simulate_one_dollar([{"price": .1, "size": 5}, {"price": .2, "size": 10}])
    assert fill["fully_filled"] is True
    assert fill["cost_usd"] == 1.0
    assert fill["avg_price"] == 0.13333333


def test_source_first_seen_overlay_copies_only_proven_same_station_day() -> None:
    weather = {
        "UUWW": {
            "date": "2026-08-23",
            "day_max": 20.0,
            "temperature_phase": "morning_build",
        }
    }
    direct = {
        "UUWW": {
            "date": "2026-08-23",
            "day_max": 99.0,
            "last_good_metar_observation_id": "metar-id",
            "last_good_metar_first_seen_at": "2026-08-23T08:14:06+00:00",
            "last_good_metar_first_seen_status": "PROVEN",
            "last_good_metar_first_seen_by_id": {
                "metar-id": "2026-08-23T08:14:06+00:00"
            },
        }
    }

    merged = MODULE.overlay_source_first_seen_clocks(weather, direct)

    assert merged["UUWW"]["last_good_metar_observation_id"] == "metar-id"
    assert merged["UUWW"]["last_good_metar_first_seen_at"] == "2026-08-23T08:14:06+00:00"
    assert merged["UUWW"]["last_good_metar_first_seen_status"] == "PROVEN"
    assert merged["UUWW"]["day_max"] == 20.0
    assert merged["UUWW"]["temperature_phase"] == "morning_build"


def test_source_first_seen_overlay_prefers_exact_day_max_source_receipt() -> None:
    weather = {"LIMC": {"date": "2026-08-28", "day_max": 29.0}}
    direct = {
        "LIMC": {
            "date": "2026-08-28",
            "day_max": 30.0,
            "last_good_metar_observation_id": "metar-29",
            "last_good_metar_first_seen_at": "2026-08-28T12:29:09+00:00",
            "last_good_metar_first_seen_status": "PROVEN",
            "day_max_source_provider": "weather_underground",
            "day_max_source_observation": {
                "observed_at_utc": "2026-08-28T12:20:00+00:00",
                "temp_c": 30.0,
                "source": "weather_underground",
            },
            "day_max_source_observation_id": "wu-30",
            "day_max_source_first_seen_at": "2026-08-28T12:31:33+00:00",
            "day_max_source_first_seen_status": "PROVEN",
            "day_max_source_first_seen_by_id": {
                "wu-30": "2026-08-28T12:31:33+00:00"
            },
        }
    }

    merged = MODULE.overlay_source_first_seen_clocks(weather, direct)

    assert merged["LIMC"]["last_good_metar_observation_id"] == "wu-30"
    assert merged["LIMC"]["last_good_metar_first_seen_at"] == "2026-08-28T12:31:33+00:00"
    assert merged["LIMC"]["day_max_source_provider"] == "weather_underground"
    assert merged["LIMC"]["day_max_source_observation"]["temp_c"] == 30.0


def test_source_first_seen_overlay_rejects_date_mismatch_and_incomplete_clock() -> None:
    weather = {"UUWW": {"date": "2026-08-23", "day_max": 20.0}}
    mismatched = {
        "UUWW": {
            "date": "2026-08-24",
            "last_good_metar_observation_id": "future-id",
            "last_good_metar_first_seen_at": "2026-08-24T00:00:01+00:00",
            "last_good_metar_first_seen_status": "PROVEN",
        }
    }
    incomplete = {
        "UUWW": {
            "date": "2026-08-23",
            "last_good_metar_observation_id": "missing-clock",
            "last_good_metar_first_seen_status": "PROVEN",
        }
    }

    assert "last_good_metar_observation_id" not in MODULE.overlay_source_first_seen_clocks(
        weather, mismatched
    )["UUWW"]
    assert "last_good_metar_observation_id" not in MODULE.overlay_source_first_seen_clocks(
        weather, incomplete
    )["UUWW"]


def test_fetch_preserves_venue_minimum_order_and_tick_provenance(monkeypatch):
    payload = {
        "asks": [{"price": "0.06", "size": "20"}],
        "bids": [{"price": "0.04", "size": "20"}],
        "timestamp": "1787385293624", "hash": "book-hash",
        "min_order_size": "5", "tick_size": "0.01",
        "asset_id": "yes18", "market": "0xmarket",
    }

    class Response:
        def __enter__(self): return self
        def __exit__(self, *args): return None
        def read(self): return json.dumps(payload).encode()

    monkeypatch.setattr(MODULE.urllib.request, "urlopen", lambda *args, **kwargs: Response())
    row = MODULE.fetch({
        "icao": "EHAM", "local_date": "2099-08-22", "token_id": "yes18",
    }, timeout=1)
    assert row["order_min_size"] == "5"
    assert row["min_tick"] == "0.01"
    assert row["book_asset_id"] == "yes18"
    assert row["book_market"] == "0xmarket"


def test_elapsed_station_day_is_preserved_without_fetching_removed_book(monkeypatch):
    fixed = datetime(2026, 8, 5, 22, 30, tzinfo=timezone.utc)
    target = {
        "icao": "EPWA",
        "local_date": "2026-08-05",
        "token_id": "closed-token",
    }
    assert MODULE.market_day_elapsed(target, fixed) is True

    class FixedDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return fixed

    monkeypatch.setattr(MODULE, "datetime", FixedDateTime)
    monkeypatch.setattr(
        MODULE.urllib.request,
        "urlopen",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("elapsed station day must not hit CLOB")
        ),
    )

    row = MODULE.fetch(target, timeout=1)

    assert row["fetch_status"] == "market_day_elapsed"
    assert row["market_availability_reason"] == "station_local_date_has_advanced"
    assert row["best_bid"] is None
    assert row["best_ask"] is None


def test_elapsed_active_position_attempts_real_book_and_keeps_missing_bid(
    monkeypatch,
):
    fixed = datetime(2026, 8, 5, 22, 30, tzinfo=timezone.utc)
    target = {
        "icao": "EPWA",
        "local_date": "2026-08-05",
        "token_id": "held-token",
        "active_paper_position": True,
    }
    assert MODULE.market_day_elapsed(target, fixed) is False

    class FixedDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return fixed

    monkeypatch.setattr(MODULE, "datetime", FixedDateTime)
    monkeypatch.setattr(
        MODULE.urllib.request,
        "urlopen",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            RuntimeError("token removed")
        ),
    )

    row = MODULE.fetch(target, timeout=1)

    assert row["fetch_status"] == "error"
    assert row["best_bid"] is None
    assert row["best_ask"] is None
    assert "token removed" in row["error"]


def test_complete_latest_snapshot_keeps_unchanged_books_for_downstream(tmp_path):
    path = tmp_path / "latest.json"
    rows = [
        {"token_id": "current", "best_ask": 0.2},
        {"token_id": "plus-1", "best_ask": 0.3},
        {"token_id": "plus-2", "best_ask": 0.4},
    ]

    MODULE.add_generation_metadata(
        rows,
        generation_id="generation-test",
        builder_sha256="a" * 64,
    )
    MODULE.write_latest_snapshot(
        path,
        rows,
        "2026-07-31T20:00:00+00:00",
        generation_id="generation-test",
        builder_sha256="a" * 64,
    )

    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["schema_version"] == "temperature_ladder_books_latest_v2"
    assert payload["capture_generation_id"] == "generation-test"
    assert payload["evidence_builder_sha256"] == "a" * 64
    assert payload["row_count"] == 3
    assert payload["rows"] == rows
    assert not path.with_name("latest.json.incoming").exists()
    assert {
        row["capture_generation_id"] for row in payload["rows"]
    } == {"generation-test"}
    assert all(
        row["weather_facts"]["capture_generation_id"]
        == "generation-test"
        for row in payload["rows"]
    )
    assert payload["safety"] == {
        "paper_only": True,
        "live_enabled": False,
        "orders_sent": False,
        "telegram_sent": False,
        "risk_changed": False,
    }


def test_compact_weather_snapshot_deduplicates_books_without_hiding_variants(
    tmp_path,
):
    path = tmp_path / "weather_latest.json"
    rows = [
        {
            "icao": "EHAM",
            "city": "Amsterdam",
            "local_date": "2026-08-05",
            "captured_at_utc": "2026-08-05T12:00:00+00:00",
            "capture_generation_id": "g1",
            "token_id": "current",
            "weather_facts": {"current_temp_c": 30.0},
        },
        {
            "icao": "EHAM",
            "city": "Amsterdam",
            "local_date": "2026-08-05",
            "captured_at_utc": "2026-08-05T12:00:00+00:00",
            "capture_generation_id": "g1",
            "token_id": "plus-1",
            "weather_facts": {
                "current_temp_c": 30.0,
                "observed_max_c": 31.0,
            },
        },
    ]

    MODULE.write_weather_latest_snapshot(
        path,
        rows,
        "2026-08-05T12:00:00+00:00",
        generation_id="g1",
        builder_sha256="b" * 64,
    )

    payload = json.loads(path.read_text())
    assert payload["schema_version"] == "temperature_ladder_weather_latest_v1"
    assert payload["capture_generation_id"] == "g1"
    assert payload["row_count"] == 1
    assert payload["observations_preserved_in_full_snapshot"] is True
    assert payload["safety"]["decision_influence"] is False
    assert payload["rows"][0]["source_row_count"] == 2
    assert payload["rows"][0]["weather_variant_count"] == 2
    assert len(payload["rows"][0]["weather_variant_hashes"]) == 2
    assert payload["rows"][0]["weather_facts"]["observed_max_c"] == 31.0


def test_compact_weather_snapshot_ignores_bucket_specific_contract_fields(
    tmp_path,
):
    path = tmp_path / "weather_latest.json"
    rows = []
    for bucket in (30, 31):
        rows.append(
            {
                "icao": "EHAM",
                "local_date": "2026-08-05",
                "captured_at_utc": "2026-08-05T12:00:00+00:00",
                "weather_facts": {
                    "date_aligned": True,
                    "current_temp_c": 30.0,
                    "observed_max_c": 31.0,
                    "market_source_contract_v10": {
                        "date_aligned": True,
                        "source_observed_at_utc": (
                            "2026-08-05T11:55:00+00:00"
                        ),
                        "bucket_c": bucket,
                    },
                },
            }
        )

    MODULE.write_weather_latest_snapshot(
        path,
        rows,
        "2026-08-05T12:00:00+00:00",
        generation_id="g1",
    )

    payload = json.loads(path.read_text())
    assert payload["rows"][0]["source_row_count"] == 2
    assert payload["rows"][0]["weather_variant_count"] == 1
    assert "bucket_c" not in payload["rows"][0]["weather_facts"][
        "market_source_contract_v10"
    ]


def test_active_source_target_inventory_deduplicates_ladder_sides(tmp_path):
    path = tmp_path / "active_source_targets.json"
    rows = [
        {
            "icao": "EHAM",
            "city": "Amsterdam",
            "local_date": "2026-08-04",
            "event_slug": "amsterdam-aug-4",
            "market_unit": "C",
            "side": side,
            "bucket_label": bucket,
        }
        for side in ("YES", "NO")
        for bucket in ("30", "31")
    ]

    MODULE.write_active_source_targets(
        path, rows, "2026-08-04T12:00:00+00:00", generation_id="g1"
    )
    payload = json.loads(path.read_text())

    assert payload["target_count"] == 1
    assert payload["targets"] == [{
        "station": "EHAM",
        "city": "Amsterdam",
        "date": "2026-08-04",
        "event_slug": "amsterdam-aug-4",
        "market_unit": "C",
        "market_timing_status": "source_coverage",
    }]


def test_limc_wu_fast_and_books_share_generation_without_selecting_bucket():
    captured = "2026-08-03T14:35:25+00:00"
    wu = MODULE.wu_fast_current_snapshot(
        "LIMC",
        "2026-08-03",
        {("LIMC", "2026-08-03"): {
            "station": "LIMC",
            "observed_local_date": "2026-08-03",
            "observed_at_utc": "2026-08-03T14:20:00+00:00",
            "observed_local_time": "2026-08-03T16:20:00+02:00",
            "native_unit": "C",
            "temp_native": 35,
            "temp_c": 35,
            "temp_f": 95,
            "local_day_max_native": 36,
            "effective_local_day_max_native": 36,
            "market_alignment_status": "aligned",
            "source": "weather.com/Wunderground current API",
            "collector_sha256": "c" * 64,
        }},
        captured,
    )
    rows = [{
        "token_id": role,
        "weather_facts": {
            "wu_fast_current": dict(wu),
            "market_source_contract_v10": {
                "source_roles": {
                    "official_settlement": "weather_underground_daily_history_summary"
                }
            },
        },
    } for role in ("current_yes", "current_no", "plus_1_yes", "plus_2_yes")]

    MODULE.add_generation_metadata(
        rows, generation_id="limc-generation", builder_sha256="b" * 64
    )

    assert {row["capture_generation_id"] for row in rows} == {"limc-generation"}
    assert {
        row["weather_facts"]["wu_fast_current"]["capture_generation_id"]
        for row in rows
    } == {"limc-generation"}
    assert wu["temp_c"] == 35
    assert wu["temp_f"] == 95
    assert wu["running_daily_max_c"] == 36
    assert wu["effective_running_daily_max_c"] == 36
    assert wu["decision_influence"] is False
    assert wu["collector_sha256"] == "c" * 64
    assert wu["bucket_projection_status"] == "not_permitted"


def test_wu_fast_us_native_fahrenheit_max_is_converted_to_celsius():
    wu = MODULE.wu_fast_current_snapshot(
        "KATL",
        "2026-08-03",
        {("KATL", "2026-08-03"): {
            "station": "KATL",
            "observed_local_date": "2026-08-03",
            "observed_at_utc": "2026-08-03T18:00:00+00:00",
            "native_unit": "F",
            "temp_native": 95,
            "temp_c": 35,
            "temp_f": 95,
            "local_day_max_native": 98,
            "effective_local_day_max_native": 98,
        }},
        "2026-08-03T18:05:00+00:00",
    )

    assert wu["running_daily_max_native"] == 98
    assert wu["running_daily_max_c"] == 36.6667
    assert wu["effective_running_daily_max_c"] == 36.6667


def test_wu_fast_wrong_date_is_explicit_source_missing_observation():
    block = MODULE.wu_fast_current_snapshot(
        "LIMC",
        "2026-08-03",
        {("LIMC", "2026-08-01"): {
            "station": "LIMC", "observed_local_date": "2026-08-01"
        }},
        "2026-08-03T12:00:00+00:00",
    )
    assert block["source_status"] == "date_mismatch"
    assert block["available_other_dates"] == ["2026-08-01"]
    assert block["decision_influence"] is False


def test_intraday_loader_binds_artifact_to_exact_collector_code(tmp_path):
    collector = tmp_path / "collector.py"
    collector.write_text("print('paper only')\n", encoding="utf-8")
    state = tmp_path / "state.json"
    row = {
        "status": "PROVEN",
        "station": "WMKK",
        "local_date": "2026-08-03",
    }
    state.write_text(json.dumps({
        "schema_version": "wu_intraday_station_observations_state_v1",
        "collector_sha256": MODULE.code_sha256(collector),
        "updated_at_utc": "2026-08-03T13:59:00+00:00",
        "active_target_count": 45,
        "selected_target_count": 8,
        "request_limit": 8,
        "priority_source_status": "PROVEN",
        "priority_target_count": 3,
        "priority_selected_count": 3,
        "priority_overflow_count": 0,
        "decision_relevant_coverage_status": "PROVEN",
        "station_days": {"WMKK|2026-08-03": row},
        "safety": {
            "paper_only": True,
            "shadow_only": True,
            "decision_influence": False,
            "orders_sent": False,
            "telegram_sent": False,
            "live_changed": False,
            "risk_changed": False,
        },
    }), encoding="utf-8")

    loaded = MODULE.load_wu_intraday_settlement_observations(
        state, collector_path=collector,
    )[("WMKK", "2026-08-03")]

    assert loaded["status"] == "PROVEN"
    assert loaded["collector_code_identity_status"] == "PROVEN"
    assert loaded["collector_sha256"] == MODULE.code_sha256(collector)
    assert loaded["collector_coverage"][
        "decision_relevant_coverage_status"
    ] == "PROVEN"
    assert loaded["collector_coverage"]["priority_overflow_count"] == 0


def test_intraday_loader_rejects_stale_or_unknown_collector_code(tmp_path):
    collector = tmp_path / "collector.py"
    collector.write_text("print('new code')\n", encoding="utf-8")
    state = tmp_path / "state.json"
    state.write_text(json.dumps({
        "schema_version": "wu_intraday_station_observations_state_v1",
        "collector_sha256": "0" * 64,
        "station_days": {"WMKK|2026-08-03": {
            "status": "PROVEN",
            "station": "WMKK",
            "local_date": "2026-08-03",
        }},
        "safety": {
            "paper_only": True,
            "shadow_only": True,
            "decision_influence": False,
            "orders_sent": False,
            "telegram_sent": False,
            "live_changed": False,
            "risk_changed": False,
        },
    }), encoding="utf-8")

    loaded = MODULE.load_wu_intraday_settlement_observations(
        state, collector_path=collector,
    )[("WMKK", "2026-08-03")]

    assert loaded["status"] == "NO_EVIDENCE"
    assert loaded["collector_code_identity_status"] == "NO_EVIDENCE"
    assert "intraday_collector_code_identity_mismatch" in loaded[
        "rejection_reasons"
    ]


def test_intraday_settlement_station_observation_binds_to_book_generation():
    captured = "2026-08-03T14:00:00+00:00"
    proof = MODULE.wu_intraday_settlement_snapshot(
        "WMKK",
        "2026-08-03",
        "C",
        {("WMKK", "2026-08-03"): {
            "status": "PROVEN",
            "station": "WMKK",
            "local_date": "2026-08-03",
            "native_unit": "C",
            "query_role": "settlement",
            "settlement_source_identity_status": "PROVEN",
            "settlement_query_matches_registry": True,
            "collector_code_identity_status": "PROVEN",
            "collector_sha256": "c" * 64,
            "expected_observation_id": "WMKK",
            "expected_observation_name": None,
            "observation_ids": ["WMKK"],
            "observation_names": ["Kuala Lumpur"],
            "observation_count": 12,
            "station_day_max_native": 31.0,
            "station_day_max_observed_at_utc": "2026-08-03T13:30:00+00:00",
            "station_day_max_first_seen_at_utc": "2026-08-03T13:45:00+00:00",
            "latest_observation_at_utc": "2026-08-03T13:45:00+00:00",
            "fetched_at_utc": "2026-08-03T13:59:00+00:00",
            "source_payload_sha256": "a" * 64,
            "station_day_max_source_payload_sha256": "a" * 64,
            "provisional_not_final": True,
            "all_observations_retained": True,
            "paper_only": True,
            "new_money_authorized": False,
            "decision_influence": False,
        }},
        captured,
    )
    rows = [{
        "token_id": role,
        "weather_facts": {
            "wu_intraday_settlement_station_observation": dict(proof),
            "market_source_contract_v10": {
                "wu_intraday_settlement_station_observation": dict(proof),
                "source_provenance": {
                    "wu_intraday_settlement_station_observation": dict(proof),
                },
            },
        },
    } for role in ("current_yes", "current_no", "plus_1_yes", "plus_2_yes")]

    MODULE.add_generation_metadata(
        rows, generation_id="intraday-generation", builder_sha256="b" * 64,
    )

    assert proof["status"] == "PROVEN"
    assert proof["decision_influence"] is False
    for row in rows:
        direct = row["weather_facts"][
            "wu_intraday_settlement_station_observation"
        ]
        contract = row["weather_facts"]["market_source_contract_v10"][
            "wu_intraday_settlement_station_observation"
        ]
        provenance = row["weather_facts"]["market_source_contract_v10"][
            "source_provenance"
        ]["wu_intraday_settlement_station_observation"]
        assert direct["capture_generation_id"] == "intraday-generation"
        assert contract["capture_generation_id"] == "intraday-generation"
        assert provenance["capture_generation_id"] == "intraday-generation"
        assert direct["captured_with_book"] is True


def test_append_jsonl_compacts_equal_intraday_copies_without_mutating_row(
    tmp_path,
):
    proof = {
        "schema_version": "wu_intraday_settlement_station_capture_v1",
        "status": "PROVEN",
        "station": "WMKK",
        "local_date": "2026-08-03",
        "capture_generation_id": "generation",
        "source_payload_sha256": "a" * 64,
        "decision_influence": False,
    }
    row = {
        "token_id": "token",
        "safety": {
            "paper_only": True,
            "live_enabled": False,
            "orders_sent": False,
            "telegram_sent": False,
            "risk_changed": False,
        },
        "weather_facts": {
            "wu_intraday_settlement_station_observation": dict(proof),
            "market_source_contract_v10": {
                "wu_intraday_settlement_station_observation": dict(proof),
                "source_provenance": {
                    "wu_fast_current": {"status": "available"},
                    "wu_intraday_settlement_station_observation": dict(proof),
                },
            },
        },
    }
    original = json.loads(json.dumps(row))
    journal = tmp_path / "books.jsonl"

    # An already-retained full row remains valid legacy evidence.  The new
    # append compacts only the subsequent journal copy.
    journal.write_text(json.dumps(row) + "\n", encoding="utf-8")
    MODULE.append_jsonl(journal, [row])
    legacy, compacted = [json.loads(line) for line in journal.read_text().splitlines()]

    assert row == original
    assert legacy["weather_facts"][
        "wu_intraday_settlement_station_observation"
    ] == proof
    weather = compacted["weather_facts"]
    contract = weather["market_source_contract_v10"]
    assert "wu_intraday_settlement_station_observation" not in weather
    assert "wu_intraday_settlement_station_observation" not in contract[
        "source_provenance"
    ]
    assert contract["wu_intraday_settlement_station_observation"] == proof
    assert contract["source_provenance"]["wu_fast_current"] == {
        "status": "available"
    }
    reference = weather["wu_intraday_settlement_station_observation_ref"]
    assert reference == {
        "schema_version": "wu_intraday_journal_proof_ref_v1",
        "authoritative_path": MODULE.INTRADAY_JOURNAL_PROOF_PATH,
        "sha256": MODULE.intraday_proof_fingerprint(proof),
        "duplicate_copies_removed": 2,
        "decision_influence": False,
    }
    assert compacted["safety"] == original["safety"]


def test_journal_compaction_preserves_divergent_intraday_evidence():
    authoritative = {"station": "WMKK", "status": "PROVEN"}
    direct = {"station": "WSSS", "status": "NO_EVIDENCE"}
    row = {
        "weather_facts": {
            "wu_intraday_settlement_station_observation": direct,
            "market_source_contract_v10": {
                "wu_intraday_settlement_station_observation": authoritative,
                "source_provenance": {
                    "wu_intraday_settlement_station_observation": direct,
                },
            },
        },
    }

    compacted = MODULE.compact_journal_row(row)

    assert compacted == row
    assert "wu_intraday_settlement_station_observation_ref" not in compacted[
        "weather_facts"
    ]


def test_intraday_settlement_station_observation_fails_closed_on_stale_receipt():
    proof = MODULE.wu_intraday_settlement_snapshot(
        "WMKK",
        "2026-08-03",
        "C",
        {("WMKK", "2026-08-03"): {
            "status": "PROVEN",
            "station": "WMKK",
            "local_date": "2026-08-03",
            "native_unit": "C",
            "query_role": "settlement",
            "settlement_source_identity_status": "PROVEN",
            "settlement_query_matches_registry": True,
            "collector_code_identity_status": "PROVEN",
            "collector_sha256": "c" * 64,
            "expected_observation_id": "WMKK",
            "expected_observation_name": None,
            "observation_ids": ["WMKK"],
            "observation_names": ["Kuala Lumpur"],
            "observation_count": 1,
            "station_day_max_native": 31.0,
            "station_day_max_observed_at_utc": "2026-08-03T13:00:00+00:00",
            "station_day_max_first_seen_at_utc": "2026-08-03T13:01:00+00:00",
            "latest_observation_at_utc": "2026-08-03T13:00:00+00:00",
            "fetched_at_utc": "2026-08-03T13:01:00+00:00",
            "source_payload_sha256": "a" * 64,
            "station_day_max_source_payload_sha256": "a" * 64,
            "provisional_not_final": True,
            "all_observations_retained": True,
            "paper_only": True,
            "new_money_authorized": False,
            "decision_influence": False,
        }},
        "2026-08-03T14:00:00+00:00",
    )

    assert proof["status"] == "NO_EVIDENCE"
    assert "intraday_receipt_not_fresh_at_book_capture" in proof[
        "rejection_reasons"
    ]


def test_intraday_settlement_snapshot_rejects_wrong_station_local_day_times():
    proof = MODULE.wu_intraday_settlement_snapshot(
        "WMKK",
        "2026-08-03",
        "C",
        {("WMKK", "2026-08-03"): {
            "status": "PROVEN",
            "station": "WMKK",
            "local_date": "2026-08-03",
            "native_unit": "C",
            "query_role": "settlement",
            "settlement_source_identity_status": "PROVEN",
            "settlement_query_matches_registry": True,
            "collector_code_identity_status": "PROVEN",
            "collector_sha256": "c" * 64,
            "expected_observation_id": "WMKK",
            "expected_observation_name": None,
            "observation_ids": ["WMKK"],
            "observation_names": ["Kuala Lumpur"],
            "observation_count": 1,
            "station_day_max_native": 31.0,
            "station_day_max_observed_at_utc": "2026-08-02T13:30:00+00:00",
            "station_day_max_first_seen_at_utc": "2026-08-03T13:45:00+00:00",
            "latest_observation_at_utc": "2026-08-02T13:45:00+00:00",
            "fetched_at_utc": "2026-08-03T13:59:00+00:00",
            "source_payload_sha256": "a" * 64,
            "station_day_max_source_payload_sha256": "a" * 64,
            "provisional_not_final": True,
            "all_observations_retained": True,
            "paper_only": True,
            "new_money_authorized": False,
            "decision_influence": False,
        }},
        "2026-08-03T14:00:00+00:00",
    )

    assert proof["status"] == "NO_EVIDENCE"
    assert "intraday_maximum_observation_local_date_mismatch" in proof[
        "rejection_reasons"
    ]
    assert "intraday_latest_observation_local_date_mismatch" in proof[
        "rejection_reasons"
    ]
    assert proof["positive_yes_proof_candidate"] is False


def test_missing_sources_are_explicit_observations_not_filters():
    row = {
        "capture_generation_id": "generation-test",
        "captured_at_utc": "2026-07-31T20:00:00+00:00",
        "fetch_status": "ok",
        "best_ask": None,
        "best_bid": None,
        "ask_depth_usd": 0.0,
        "bid_depth_usd": 0.0,
        "asks_top": [],
        "bids_top": [],
        "spread": None,
        "fill_1usd": {"fully_filled": False},
        "book_timestamp": None,
        "book_hash": None,
        "weather_facts": {"date_aligned": True, "source": None},
    }

    status = MODULE.evidence_status(row)

    assert status["decision_influence"] is False
    assert status["structure_complete"] is True
    assert status["market_status"] == "book_unavailable"
    assert status["entry_fill_status"] == "unavailable"
    assert status["weather_source_status"] == "source_missing"
    assert status["observation_time_status"] == "source_missing"
    assert status["market_source_contract_status"] == "source_missing"
    assert status["physical_bucket_state"] == "source_missing"


def test_evidence_status_exposes_v10_source_state_without_filtering():
    row = {
        "capture_generation_id": "generation-test",
        "captured_at_utc": "2026-07-31T20:00:00+00:00",
        "fetch_status": "ok",
        "best_ask": .20,
        "best_bid": .18,
        "ask_depth_usd": 10.0,
        "bid_depth_usd": 10.0,
        "asks_top": [],
        "bids_top": [],
        "spread": .02,
        "fill_1usd": {"fully_filled": True},
        "book_timestamp": "1",
        "book_hash": "hash",
        "weather_facts": {
            "date_aligned": True,
            "source": "NOAA",
            "market_source_contract_v10": {
                "source_status": "current_day_summary_open",
                "decision_influence": False,
                "physical_bucket_state": {"state": "inside_bucket"},
            },
        },
    }

    status = MODULE.evidence_status(row)

    assert status["market_source_contract_status"] == "current_day_summary_open"
    assert status["physical_bucket_state"] == "inside_bucket"
    assert status["market_source_contract_decision_influence"] is False
    assert status["entry_fill_status"] == "executable"


def test_market_running_max_cannot_decrease_but_revision_is_preserved():
    rows = [{
        "icao": "SAEZ",
        "local_date": "2026-07-31",
        "market_unit": "C",
        "bucket_interval_market_unit": {"low": 25.0, "high": 26.0},
        "weather_facts": {
            "market_source_contract_v10": {
                "market_temperature_unit": "C",
                "market_running_daily_max_c": 24.0,
                "market_final_daily_max_c": None,
                "market_reference_max_c": 24.0,
                "market_reference_max_market_unit": 24.0,
                "date_aligned": True,
                "source_status": "current_day_summary_open",
            }
        },
    }]

    high_water = MODULE.enforce_monotonic_market_max(
        rows, {"SAEZ|2026-07-31": 25.0}
    )
    contract = rows[0]["weather_facts"]["market_source_contract_v10"]

    assert high_water == {"SAEZ|2026-07-31": 25.0}
    assert contract["source_reported_running_daily_max_c"] == 24.0
    assert contract["market_running_daily_max_c"] == 25.0
    assert contract["market_reference_max_c"] == 25.0
    assert contract["physical_bucket_state"]["state"] == "inside_bucket"
    assert contract["monotonic_max_status"] == (
        "lower_source_revision_retained_as_observation"
    )


def test_wu_station_day_consensus_can_correct_a_contaminated_24h_high_water():
    rows = [{
        "icao": "OEJN",
        "local_date": "2026-08-04",
        "market_unit": "C",
        "bucket_interval_market_unit": {"low": 36.5, "high": 37.5},
        "weather_facts": {
            "market_source_contract_v10": {
                "market_temperature_unit": "C",
                "market_running_daily_max_c": 37.0,
                "market_final_daily_max_c": None,
                "market_reference_max_c": 37.0,
                "market_reference_max_market_unit": 37.0,
                "operational_running_daily_max_c": 37.0,
                "official_history_running_daily_max_c": 37.0,
                "official_history_finalized": False,
                "market_reference_source": "wu_daily_history_running_max",
                "date_aligned": True,
                "source_status": "operational_fast_available_history_confirmed",
            }
        },
    }]

    high_water = MODULE.enforce_monotonic_market_max(
        rows, {"OEJN|2026-08-04": 38.0}
    )
    contract = rows[0]["weather_facts"]["market_source_contract_v10"]

    assert high_water == {"OEJN|2026-08-04": 37.0}
    assert contract["market_reference_max_c"] == 37.0
    assert contract["superseded_running_daily_max_c"] == 38.0
    assert contract["monotonic_max_status"] == (
        "authoritative_station_day_revision_accepted"
    )
    assert contract["station_day_revision_evidence"][
        "rolling_24h_decision_influence"
    ] is False


def test_preliminary_history_conflict_does_not_keep_wrong_station_day_high_water():
    rows = [{
        "icao": "OEJN",
        "local_date": "2026-08-04",
        "weather_facts": {"market_source_contract_v10": {
            "market_running_daily_max_c": 37.0,
            "market_reference_max_c": 37.0,
            "market_reference_source": "wu_fast_station_day_high_water",
            "operational_running_daily_max_c": 37.0,
            "official_history_running_daily_max_c": 38.0,
            "official_history_finalized": False,
            "date_aligned": True,
            "source_status": "operational_fast_available_history_conflict",
        }},
    }]

    high_water = MODULE.enforce_monotonic_market_max(
        rows, {"OEJN|2026-08-04": 38.0}
    )

    assert high_water["OEJN|2026-08-04"] == 37.0
    assert rows[0]["weather_facts"]["market_source_contract_v10"][
        "monotonic_max_status"
    ] == "authoritative_station_day_revision_accepted"


def test_missing_source_does_not_inherit_previous_running_max():
    rows = [{
        "icao": "SAEZ",
        "local_date": "2026-08-01",
        "weather_facts": {
            "market_source_contract_v10": {
                "market_running_daily_max_c": None,
                "market_reference_max_c": None,
                "source_status": "fetch_failed",
            }
        },
    }]

    high_water = MODULE.enforce_monotonic_market_max(
        rows, {"SAEZ|2026-07-31": 25.0}
    )

    assert high_water == {"SAEZ|2026-07-31": 25.0}
    assert rows[0]["weather_facts"]["market_source_contract_v10"][
        "market_reference_max_c"
    ] is None


def test_date_mismatch_cannot_seed_future_day_high_water():
    rows = [{
        "icao": "NZWN",
        "local_date": "2026-08-03",
        "weather_facts": {
            "market_source_contract_v10": {
                "date_aligned": False,
                "market_running_daily_max_c": 13.0,
                "market_reference_max_c": 13.0,
                "source_status": "date_mismatch",
            }
        },
    }]

    high_water = MODULE.enforce_monotonic_market_max(rows, {})

    assert high_water == {}
    assert rows[0]["weather_facts"]["market_source_contract_v10"][
        "market_reference_max_c"
    ] == 13.0


def test_aviation_high_water_retains_real_rksi_rpll_source_regressions():
    def row(station, reported, observed_at):
        return {
            "icao": station,
            "local_date": "2026-08-07",
            "weather_facts": {
                "weather_snapshot_utc": "2026-08-07T07:01:00+00:00",
                "market_source_contract_v10": {
                    "market_station": station,
                    "settlement_station": station,
                    "date_aligned": True,
                    "aviation_context": {
                        "station": station,
                        "source": "NOAA txt",
                        "current_temp_c": reported,
                        "running_daily_max_c": reported,
                        "observation_utc": observed_at,
                        "decision_influence": False,
                    },
                },
            },
        }

    rows = [
        row("RKSI", 34.0, "2026-08-07T07:00:00+00:00"),
        row("RPLL", 28.0, "2026-08-07T07:00:00+00:00"),
    ]
    previous = {
        "RKSI|2026-08-07": {
            "station": "RKSI",
            "local_date": "2026-08-07",
            "retained_station_day_high_water_c": 35.0,
            "high_water_observation_utc": "2026-08-07T06:00:00+00:00",
            "physical_pass_guard_influence": True,
            "positive_selection_influence": False,
        },
        "RPLL|2026-08-07": {
            "station": "RPLL",
            "local_date": "2026-08-07",
            "retained_station_day_high_water_c": 29.0,
            "high_water_observation_utc": "2026-08-07T06:00:00+00:00",
            "physical_pass_guard_influence": True,
            "positive_selection_influence": False,
        },
    }

    updated = MODULE.enforce_monotonic_aviation_max(rows, previous)

    for row_value, expected_raw, expected_high in (
        (rows[0], 34.0, 35.0),
        (rows[1], 28.0, 29.0),
    ):
        facts = row_value["weather_facts"]
        context = facts["market_source_contract_v10"]["aviation_context"]
        evidence = facts["same_station_aviation_high_water_evidence"]
        assert context["raw_current_temp_c"] == expected_raw
        assert context["source_reported_running_daily_max_c"] == expected_raw
        # Preserve the source-reported value verbatim.  The retained
        # station-day maximum is a separate physical-pass guard and must not
        # masquerade as the source's current running maximum.
        assert context["running_daily_max_c"] == expected_raw
        assert context["retained_station_day_high_water_c"] == expected_high
        assert evidence["status"] == "NO_EVIDENCE"
        assert evidence["source_regression_detected"] is True
        assert evidence["source_regression_delta_c"] == 1.0
        assert evidence["raw_observation_retained"] is True
        assert evidence["decision_influence"] is False
        assert evidence["physical_pass_guard_influence"] is True
        assert evidence["positive_selection_influence"] is False
        assert facts["aviation_source_reported_running_daily_max_c"] == (
            expected_raw
        )
        assert facts["aviation_retained_station_day_high_water_c"] == (
            expected_high
        )

    assert updated["RKSI|2026-08-07"][
        "retained_station_day_high_water_c"
    ] == 35.0
    assert updated["RPLL|2026-08-07"][
        "retained_station_day_high_water_c"
    ] == 29.0


def test_aviation_high_water_resets_by_local_date_and_excludes_hko_vhhh():
    rows = [
        {
            "icao": "RKSI",
            "local_date": "2026-08-08",
            "weather_facts": {
                "weather_snapshot_utc": "2026-08-07T16:05:00+00:00",
                "market_source_contract_v10": {
                    "market_station": "RKSI",
                    "settlement_station": "RKSI",
                    "date_aligned": True,
                    "aviation_context": {
                        "station": "RKSI",
                        "current_temp_c": 20.0,
                        "running_daily_max_c": 20.0,
                        "observation_utc": "2026-08-07T16:00:00+00:00",
                    },
                },
            },
        },
        {
            "icao": "HKO",
            "local_date": "2026-08-08",
            "weather_facts": {
                "weather_snapshot_utc": "2026-08-08T06:05:00+00:00",
                "market_source_contract_v10": {
                    "market_station": "HKO",
                    "settlement_station": "HKO",
                    "date_aligned": True,
                    "aviation_context": {
                        "station": "VHHH",
                        "current_temp_c": 33.0,
                        "running_daily_max_c": 33.0,
                        "observation_utc": "2026-08-08T06:00:00+00:00",
                    },
                },
            },
        },
    ]

    updated = MODULE.enforce_monotonic_aviation_max(
        rows,
        {"RKSI|2026-08-07": 35.0, "HKO|2026-08-08": 34.0},
    )

    rksi_context = rows[0]["weather_facts"]["market_source_contract_v10"][
        "aviation_context"
    ]
    assert rksi_context["running_daily_max_c"] == 20.0
    assert updated["RKSI|2026-08-08"][
        "retained_station_day_high_water_c"
    ] == 20.0
    assert updated["RKSI|2026-08-07"][
        "retained_station_day_high_water_c"
    ] == 35.0

    hko_context = rows[1]["weather_facts"]["market_source_contract_v10"][
        "aviation_context"
    ]
    assert hko_context["running_daily_max_c"] == 33.0
    hko_evidence = hko_context["station_day_high_water_evidence"]
    assert hko_evidence["status"] == "NO_EVIDENCE"
    assert hko_evidence["reason"] == (
        "hko_uses_dedicated_official_source_contract"
    )
    assert "HKO|2026-08-08" not in updated


def test_future_aviation_observation_cannot_seed_capture_high_water():
    row = {
        "icao": "RPLL",
        "local_date": "2026-08-07",
        "weather_facts": {
            "weather_snapshot_utc": "2026-08-07T07:01:00+00:00",
            "market_source_contract_v10": {
                "market_station": "RPLL",
                "settlement_station": "RPLL",
                "date_aligned": True,
                "aviation_context": {
                    "station": "RPLL",
                    "current_temp_c": 29.0,
                    "running_daily_max_c": 29.0,
                    "observation_utc": "2026-08-07T07:10:00+00:00",
                },
            },
        },
    }

    updated = MODULE.enforce_monotonic_aviation_max([row], {})

    assert updated == {}
    evidence = row["weather_facts"][
        "same_station_aviation_high_water_evidence"
    ]
    assert evidence["status"] == "NO_EVIDENCE"
    assert evidence["reason"] == "aviation_observation_after_capture"
    assert row["weather_facts"]["market_source_contract_v10"][
        "aviation_context"
    ]["running_daily_max_c"] == 29.0


def test_legacy_numeric_state_is_quarantined_and_cannot_raise_high_water():
    row = {
        "icao": "RKSI",
        "local_date": "2026-08-07",
        "weather_facts": {
            "weather_snapshot_utc": "2026-08-07T07:01:00+00:00",
            "market_source_contract_v10": {
                "market_station": "RKSI",
                "settlement_station": "RKSI",
                "date_aligned": True,
                "aviation_context": {
                    "station": "RKSI",
                    "current_temp_c": 34.0,
                    "running_daily_max_c": 34.0,
                    "observation_utc": "2026-08-07T07:00:00+00:00",
                },
            },
        },
    }

    updated = MODULE.enforce_monotonic_aviation_max(
        [row], {"RKSI|2026-08-07": 99.0}
    )

    evidence = row["weather_facts"][
        "same_station_aviation_high_water_evidence"
    ]
    assert evidence["retained_station_day_high_water_c"] == 34.0
    assert evidence["quarantined_prior_high_water_c"] == 99.0
    assert evidence["prior_state_rejection_reason"] == (
        "prior_state_not_authorized_for_physical_guard"
    )
    assert updated["RKSI|2026-08-07"][
        "retained_station_day_high_water_c"
    ] == 34.0


def test_future_timestamp_in_prior_state_is_quarantined():
    row = {
        "icao": "RKSI",
        "local_date": "2026-08-07",
        "weather_facts": {
            "weather_snapshot_utc": "2026-08-07T07:01:00+00:00",
            "market_source_contract_v10": {
                "market_station": "RKSI",
                "settlement_station": "RKSI",
                "date_aligned": True,
                "aviation_context": {
                    "station": "RKSI",
                    "current_temp_c": 34.0,
                    "running_daily_max_c": 34.0,
                    "observation_utc": "2026-08-07T07:00:00+00:00",
                },
            },
        },
    }
    previous = {
        "RKSI|2026-08-07": {
            "station": "RKSI",
            "local_date": "2026-08-07",
            "retained_station_day_high_water_c": 40.0,
            "high_water_observation_utc": "2026-08-07T09:00:00+00:00",
            "physical_pass_guard_influence": True,
            "positive_selection_influence": False,
        }
    }

    updated = MODULE.enforce_monotonic_aviation_max([row], previous)

    evidence = row["weather_facts"][
        "same_station_aviation_high_water_evidence"
    ]
    assert evidence["retained_station_day_high_water_c"] == 34.0
    assert evidence["quarantined_prior_high_water_c"] == 40.0
    assert evidence["prior_state_rejection_reason"] == (
        "prior_high_water_after_capture"
    )
    assert updated["RKSI|2026-08-07"][
        "retained_station_day_high_water_c"
    ] == 34.0


def test_wrong_local_date_aviation_cannot_seed_capture_high_water():
    row = {
        "icao": "RPLL",
        "local_date": "2026-08-07",
        "weather_facts": {
            "weather_snapshot_utc": "2026-08-07T00:01:00+00:00",
            "market_source_contract_v10": {
                "market_station": "RPLL",
                "settlement_station": "RPLL",
                "date_aligned": True,
                "aviation_context": {
                    "station": "RPLL",
                    "current_temp_c": 29.0,
                    "running_daily_max_c": 29.0,
                    # 23:00 on the previous station-local day in Manila.
                    "observation_utc": "2026-08-06T15:00:00+00:00",
                },
            },
        },
    }

    updated = MODULE.enforce_monotonic_aviation_max([row], {})

    assert updated == {}
    evidence = row["weather_facts"][
        "same_station_aviation_high_water_evidence"
    ]
    assert evidence["status"] == "NO_EVIDENCE"
    assert evidence["reason"] == "aviation_observation_local_date_mismatch"
    assert evidence["physical_pass_guard_influence"] is False
    assert row["weather_facts"]["market_source_contract_v10"][
        "aviation_context"
    ]["running_daily_max_c"] == 29.0


def test_new_aviation_high_water_retains_matching_first_seen_identity():
    row = {
        "icao": "LLBG",
        "local_date": "2026-08-23",
        "weather_facts": {
            "weather_snapshot_utc": "2026-08-23T07:36:12+00:00",
            "market_source_contract_v10": {
                "market_station": "LLBG",
                "settlement_station": "LLBG",
                "date_aligned": True,
                "aviation_context": {
                    "station": "LLBG",
                    "current_temp_c": 31.0,
                    "running_daily_max_c": 31.0,
                    "observation_utc": "2026-08-23T07:20:00+00:00",
                    "source_first_seen_at_utc": "2026-08-23T07:22:56+00:00",
                    "source_observation_id": "llbg-0720-metar",
                    "source_first_seen_status": "PROVEN",
                },
            },
        },
    }
    previous = {
        "LLBG|2026-08-23": {
            "station": "LLBG",
            "local_date": "2026-08-23",
            "retained_station_day_high_water_c": 30.0,
            "high_water_observation_utc": "2026-08-23T06:20:00+00:00",
            "physical_pass_guard_influence": True,
            "positive_selection_influence": False,
        }
    }

    updated = MODULE.enforce_monotonic_aviation_max([row], previous)
    evidence = row["weather_facts"][
        "same_station_aviation_high_water_evidence"
    ]
    assert evidence["high_water_first_seen_status"] == "PROVEN"
    assert evidence["high_water_first_seen_at_utc"] == (
        "2026-08-23T07:22:56+00:00"
    )
    assert evidence["high_water_source_observation_id"] == "llbg-0720-metar"
    assert updated["LLBG|2026-08-23"]["high_water_first_seen_status"] == (
        "PROVEN"
    )


def test_required_high_water_identity_fails_closed_when_clock_is_missing():
    row = {
        "icao": "KSEA",
        "local_date": "2026-08-28",
        "weather_facts": {
            "weather_snapshot_utc": "2026-08-28T18:25:00+00:00",
            "market_source_contract_v10": {
                "market_station": "KSEA",
                "settlement_station": "KSEA",
                "date_aligned": True,
                "aviation_context": {
                    "station": "KSEA",
                    "current_temp_c": 17.2,
                    "running_daily_max_c": 18.0,
                    "observation_utc": "2026-08-28T18:20:00+00:00",
                    "source_first_seen_at_utc": None,
                    "source_observation_id": None,
                    "source_first_seen_status": "NO_EVIDENCE",
                    "high_water_source_identity_required": True,
                },
            },
        },
    }
    previous = {
        "KSEA|2026-08-28": {
            "station": "KSEA",
            "local_date": "2026-08-28",
            "retained_station_day_high_water_c": 17.2,
            "high_water_observation_utc": "2026-08-28T17:53:00+00:00",
            "physical_pass_guard_influence": True,
            "positive_selection_influence": False,
        }
    }

    MODULE.enforce_monotonic_aviation_max([row], previous)
    evidence = row["weather_facts"]["same_station_aviation_high_water_evidence"]

    assert evidence["status"] == "NO_EVIDENCE"
    assert evidence["reason"] == "high_water_source_identity_unproven"
    assert evidence["high_water_first_seen_status"] == "NO_EVIDENCE"
    assert evidence["high_water_source_observation_id"] is None


def test_existing_high_water_enriches_missing_clock_only_for_same_observation():
    row = {
        "icao": "UUWW",
        "local_date": "2026-08-23",
        "weather_facts": {
            "weather_snapshot_utc": "2026-08-23T08:20:34+00:00",
            "market_source_contract_v10": {
                "market_station": "UUWW",
                "settlement_station": "UUWW",
                "date_aligned": True,
                "aviation_context": {
                    "station": "UUWW",
                    "current_temp_c": 20.0,
                    "running_daily_max_c": 20.0,
                    "observation_utc": "2026-08-23T08:00:00+00:00",
                    "source_first_seen_at_utc": "2026-08-23T08:14:06+00:00",
                    "source_observation_id": "uuww-0800-metar",
                    "source_first_seen_status": "PROVEN",
                },
            },
        },
    }
    previous = {
        "UUWW|2026-08-23": {
            "station": "UUWW",
            "local_date": "2026-08-23",
            "retained_station_day_high_water_c": 20.0,
            "high_water_observation_utc": "2026-08-23T08:00:00+00:00",
            "high_water_first_seen_at_utc": None,
            "high_water_source_observation_id": None,
            "physical_pass_guard_influence": True,
            "positive_selection_influence": False,
        }
    }

    updated = MODULE.enforce_monotonic_aviation_max([row], previous)
    evidence = row["weather_facts"]["same_station_aviation_high_water_evidence"]

    assert evidence["high_water_first_seen_status"] == "PROVEN"
    assert evidence["high_water_first_seen_at_utc"] == "2026-08-23T08:14:06+00:00"
    assert evidence["high_water_source_observation_id"] == "uuww-0800-metar"
    assert updated["UUWW|2026-08-23"]["high_water_first_seen_status"] == "PROVEN"


def test_existing_high_water_does_not_take_clock_from_later_equal_temperature():
    row = {
        "icao": "UUWW",
        "local_date": "2026-08-23",
        "weather_facts": {
            "weather_snapshot_utc": "2026-08-23T08:50:00+00:00",
            "market_source_contract_v10": {
                "market_station": "UUWW",
                "settlement_station": "UUWW",
                "date_aligned": True,
                "aviation_context": {
                    "station": "UUWW",
                    "current_temp_c": 20.0,
                    "running_daily_max_c": 20.0,
                    "observation_utc": "2026-08-23T08:30:00+00:00",
                    "source_first_seen_at_utc": "2026-08-23T08:34:00+00:00",
                    "source_observation_id": "uuww-0830-metar",
                    "source_first_seen_status": "PROVEN",
                },
            },
        },
    }
    previous = {
        "UUWW|2026-08-23": {
            "station": "UUWW",
            "local_date": "2026-08-23",
            "retained_station_day_high_water_c": 20.0,
            "high_water_observation_utc": "2026-08-23T08:00:00+00:00",
            "high_water_first_seen_at_utc": None,
            "high_water_source_observation_id": None,
            "physical_pass_guard_influence": True,
            "positive_selection_influence": False,
        }
    }

    MODULE.enforce_monotonic_aviation_max([row], previous)
    evidence = row["weather_facts"]["same_station_aviation_high_water_evidence"]

    assert evidence["high_water_first_seen_status"] == "NO_EVIDENCE"
    assert evidence["high_water_first_seen_at_utc"] is None
    assert evidence["high_water_source_observation_id"] is None


def test_required_exact_identity_can_refresh_later_equal_high_water_without_advance():
    row = {
        "icao": "KDAL",
        "local_date": "2026-08-28",
        "weather_facts": {
            "weather_snapshot_utc": "2026-08-28T19:30:52+00:00",
            "market_source_contract_v10": {
                "market_station": "KDAL",
                "settlement_station": "KDAL",
                "date_aligned": True,
                "aviation_context": {
                    "station": "KDAL",
                    "current_temp_c": 38.0,
                    "running_daily_max_c": 38.0,
                    "observation_utc": "2026-08-28T19:10:00+00:00",
                    "source_first_seen_at_utc": "2026-08-28T19:26:57+00:00",
                    "source_observation_id": "nws-1910-38.0",
                    "source_first_seen_status": "PROVEN",
                    "high_water_source_identity_required": True,
                },
            },
        },
    }
    previous = {
        "KDAL|2026-08-28": {
            "station": "KDAL",
            "local_date": "2026-08-28",
            "retained_station_day_high_water_c": 38.0,
            "high_water_observation_utc": "2026-08-28T18:53:00+00:00",
            "high_water_first_seen_at_utc": "2026-08-28T18:56:53+00:00",
            "high_water_source_observation_id": "legacy-rounded-1853-38",
            "high_water_first_seen_status": "NO_EVIDENCE",
            "physical_pass_guard_influence": True,
            "positive_selection_influence": False,
        }
    }

    updated = MODULE.enforce_monotonic_aviation_max([row], previous)
    evidence = row["weather_facts"]["same_station_aviation_high_water_evidence"]

    assert evidence["previous_station_day_high_water_c"] == 38.0
    assert evidence["retained_station_day_high_water_c"] == 38.0
    assert evidence["high_water_observation_utc"] == "2026-08-28T19:10:00+00:00"
    assert evidence["high_water_first_seen_at_utc"] == "2026-08-28T19:26:57+00:00"
    assert evidence["high_water_source_observation_id"] == "nws-1910-38.0"
    assert evidence["high_water_first_seen_status"] == "PROVEN"
    assert evidence["status"] == "PROVEN"
    assert updated["KDAL|2026-08-28"]["retained_station_day_high_water_c"] == 38.0


def test_source_contract_change_is_part_of_journal_signature():
    base = {
        "fetch_status": "ok",
        "best_ask": .2,
        "best_bid": .18,
        "fill_1usd": {"fully_filled": True, "avg_price": .2},
        "model_features": {},
        "weather_facts": {
            "market_source_contract_v10": {
                "market_running_daily_max_c": 24.0
            }
        },
    }
    changed = json.loads(json.dumps(base))
    changed["weather_facts"]["market_source_contract_v10"][
        "market_running_daily_max_c"
    ] = 25.0

    assert MODULE.compact_signature(base) != MODULE.compact_signature(changed)


def test_capture_cli_starts_outside_repository(tmp_path):
    result = subprocess.run(
        [sys.executable, str(PATH), "--help"],
        cwd=tmp_path,
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    assert "--out-dir" in result.stdout


def test_fahrenheit_bucket_is_normalized_before_model_relation():
    assert MODULE.normalized_bucket_c({"bucket_c": 86, "market_unit": "F"}) == 30.0
    assert MODULE.model_relation(30.2, 30.0, "YES") == "supports"
    assert MODULE.model_relation(30.2, 30.0, "NO") == "against"


def test_sell_walks_bid_levels_and_proves_full_exit():
    result = MODULE.simulate_sell_to_bids([{"price": .05, "size": 10}, {"price": .04, "size": 20}], 25)
    assert result["fully_filled"] is True
    assert result["avg_price"] == .044


def test_exact_bucket_probability_respects_fahrenheit_width():
    c = MODULE.exact_bucket_probability([30.0, 30.1], 30.0, "C")
    f = MODULE.exact_bucket_probability([30.0, 30.1], 30.0, "F")
    assert c["probability"] > f["probability"] > 0


def test_herbie_observation_without_permission_is_excluded_from_probability(
    monkeypatch,
):
    def latest_model(path):
        name = str(path)
        value = 30.0 if "ifs_tmax" in name and "aifs" not in name else 30.2
        return {
            ("KATL", "2026-08-07"): {
                "tmax_c": value,
                "cycle_utc": "2026-08-07T00:00:00+00:00",
                "generated_at_utc": "2026-08-07T01:00:00+00:00",
                "coverage_status": "partial_day",
                "full_day_coverage": False,
                "first_local_hour": 8,
                "last_local_hour": 20,
                "lead_count": 3,
            }
        }

    monkeypatch.setattr(MODULE, "latest_model", latest_model)
    monkeypatch.setattr(
        MODULE,
        "latest_herbie",
        lambda _path: {
            ("KATL", "2026-08-07"): {
                "adjusted_tmax_c": 40.0,
                "cycle_utc": "2026-08-07T00:00:00+00:00",
                "decision_influence": False,
                "bias_truth_policy": "official_final_only",
            }
        },
    )
    monkeypatch.setattr(MODULE, "load_day_state", lambda _path: {})
    monkeypatch.setattr(MODULE, "load_us_official", lambda _path: {})
    monkeypatch.setattr(MODULE, "load_us_guidance", lambda _paths: {})
    monkeypatch.setattr(MODULE, "load_wu_history_confirm", lambda _path: {})
    monkeypatch.setattr(MODULE, "load_wu_fast_current", lambda _path: {})
    monkeypatch.setattr(
        MODULE, "now_utc", lambda: "2026-08-07T01:00:00+00:00"
    )

    row = MODULE.enrich_targets(
        [
            {
                "icao": "KATL",
                "city": "Atlanta",
                "local_date": "2026-08-07",
                "market_unit": "C",
                "bucket_c": 30,
                "bucket_label": "30°C",
                "side": "YES",
            }
        ]
    )[0]

    probability = row["model_features"]["exact_bucket_probability"]
    herbie = row["model_features"]["herbie"]
    assert probability["model_count"] == 2
    assert herbie["adjusted_tmax_c"] == 40.0
    assert herbie["decision_influence"] is False
    assert row["model_features"]["ifs"]["coverage_status"] == "partial_day"
    assert row["model_features"]["ifs"]["first_local_hour"] == 8
    assert row["model_features"]["aifs"]["last_local_hour"] == 20


def test_hko_decimal_bucket_uses_floor_ranges_not_half_degree_rounding():
    exact = MODULE.bucket_interval_c({
        "icao": "HKO", "bucket_c": 28, "bucket_label": "28°C", "market_unit": "C"
    })
    lower = MODULE.bucket_interval_c({
        "icao": "HKO", "bucket_c": 22, "bucket_label": "22°C or below", "market_unit": "C"
    })
    upper = MODULE.bucket_interval_c({
        "icao": "HKO", "bucket_c": 32, "bucket_label": "32°C or higher", "market_unit": "C"
    })

    assert exact == (28.0, 29.0)
    assert lower == (None, 23.0)
    assert upper == (32.0, None)
    assert MODULE.interval_contains(28.9, exact) is True
    assert MODULE.interval_contains(29.0, exact) is False


def test_hko_market_day_loader_uses_newest_causal_archived_snapshot(tmp_path):
    latest = tmp_path / "hko_latest.json"
    archive = tmp_path / "archive"
    archive.mkdir()
    latest.write_text(json.dumps({
        "station": "HKO",
        "actual_observation_station": "HKO",
        "date": "2026-08-06",
        "generated_at_utc": "2026-08-05T18:00:00+00:00",
    }))
    rows = [
        {
            "station": "HKO",
            "actual_observation_station": "HKO",
            "date": "2026-08-05",
            "generated_at_utc": "2026-08-05T15:00:00+00:00",
            "hko_running_daily_max_c": 33.1,
        },
        {
            "station": "HKO",
            "actual_observation_station": "HKO",
            "date": "2026-08-05",
            "generated_at_utc": "2026-08-05T19:00:00+00:00",
            "hko_running_daily_max_c": 99.0,
        },
        {
            "station": "HKO",
            "actual_observation_station": "VHHH",
            "date": "2026-08-05",
            "generated_at_utc": "2026-08-05T16:00:00+00:00",
            "hko_running_daily_max_c": 40.0,
        },
    ]
    (archive / "snapshots_2026-08-05.jsonl").write_text(
        "\n".join(json.dumps(row) for row in rows) + "\n"
    )

    selected = MODULE.load_hko_official_for_market_date(
        latest,
        archive,
        "2026-08-05",
        reference_utc="2026-08-05T18:30:00+00:00",
    )

    assert selected["date"] == "2026-08-05"
    assert selected["generated_at_utc"] == "2026-08-05T15:00:00+00:00"
    assert selected["hko_running_daily_max_c"] == 33.1


def test_hko_market_day_loader_keeps_mismatch_when_archive_has_no_evidence(
    tmp_path,
):
    latest = tmp_path / "hko_latest.json"
    latest.write_text(json.dumps({
        "station": "HKO",
        "actual_observation_station": "HKO",
        "date": "2026-08-06",
        "generated_at_utc": "2026-08-05T18:00:00+00:00",
    }))

    selected = MODULE.load_hko_official_for_market_date(
        latest,
        tmp_path / "missing-archive",
        "2026-08-05",
        reference_utc="2026-08-05T18:30:00+00:00",
    )

    assert selected["date"] == "2026-08-06"


def test_hko_enrichment_uses_prior_station_day_archive_after_rollover(
    monkeypatch,
    tmp_path,
):
    latest = tmp_path / "hko_latest.json"
    archive = tmp_path / "archive"
    archive.mkdir()
    latest.write_text(json.dumps({
        "station": "HKO",
        "actual_observation_station": "HKO",
        "date": "2026-08-06",
        "generated_at_utc": "2026-08-05T18:55:00+00:00",
        "hko_running_daily_max_c": 28.3,
    }))
    archived = {
        "station": "HKO",
        "actual_observation_station": "HKO",
        "date": "2026-08-05",
        "generated_at_utc": "2026-08-05T15:59:46+00:00",
        "observed_at_utc": "2026-08-05T15:50:00+00:00",
        "age_minutes": 9.8,
        "hko_current_temp_c": 28.2,
        "hko_running_daily_max_c": 33.1,
        "hko_final_daily_max_c": None,
        "live_source_status": "live_provisional_available",
        "final_source_status": "final_not_published",
        "settlement_source_status": "verified_live_provisional",
        "live_source": "Hong Kong Observatory Regional Weather",
        "settlement_source": "HKO Daily Extract",
        "aviation_context": {
            "station": "VHHH",
            "decision_influence": False,
        },
    }
    (archive / "snapshots_2026-08-05.jsonl").write_text(
        json.dumps(archived) + "\n"
    )
    monkeypatch.setattr(MODULE, "latest_model", lambda _path: {})
    monkeypatch.setattr(MODULE, "latest_herbie", lambda _path: {})
    monkeypatch.setattr(MODULE, "load_us_official", lambda _path: {})
    monkeypatch.setattr(MODULE, "load_us_guidance", lambda _paths: {})
    monkeypatch.setattr(MODULE, "load_day_state", lambda _path: {})
    monkeypatch.setattr(
        MODULE, "now_utc", lambda: "2026-08-05T19:00:00+00:00"
    )

    result = MODULE.enrich_targets([{
        "icao": "HKO",
        "city": "Hong Kong",
        "local_date": "2026-08-05",
        "market_unit": "C",
        "bucket_c": 33,
        "bucket_label": "33°C",
        "side": "YES",
    }], hko_official_path=latest, hko_archive_dir=archive)[0]

    facts = result["weather_facts"]
    contract = facts["market_source_contract_v10"]
    assert facts["date_aligned"] is True
    assert facts["hko_running_daily_max_c"] == 33.1
    assert facts["hko_final_source_status"] == "final_not_published"
    assert contract["market_date"] == "2026-08-05"
    assert contract["market_station"] == "HKO"
    assert contract["settlement_station"] == "HKO"
    assert contract["nearby_aviation_reference"] == "VHHH"
    assert contract["market_reference_max_c"] == 33.1
    assert contract["market_final_daily_max_c"] is None


def test_hko_atomic_enrichment_overlays_city_truth_and_nests_vhhh(monkeypatch, tmp_path):
    official_path = tmp_path / "hko.json"
    official_path.write_text(json.dumps({
        "station": "HKO",
        "actual_observation_station": "HKO",
        "date": "2026-08-01",
        "generated_at_utc": "2026-08-01T07:00:00+00:00",
        "observed_at_utc": "2026-08-01T06:55:00+00:00",
        "age_minutes": 5,
        "hko_current_temp_c": 27.3,
        "hko_running_daily_max_c": 28.9,
        "hko_reported_running_daily_max_c": 28.9,
        "hko_observation_derived_daily_max_c": 28.9,
        "hko_rollover_baseline_reported_max_c": None,
        "hko_source_day_epoch_status": "confirmed_outside_rollover_guard",
        "hko_source_day_epoch_confirmed": True,
        "hko_final_daily_max_c": None,
        "vhhh_current_temp_c": 30.5,
        "vhhh_running_daily_max_c": 30.5,
        "vhhh_date_aligned": True,
        "vhhh_observed_at_utc": "2026-08-01T06:50:00+00:00",
        "vhhh_observation_local_date": "2026-08-01",
        "vhhh_running_max_contract_version": "vhhh_metar_only_running_max_v1",
        "vhhh_legacy_contamination_evidence": {"retained": True},
        "hko_vhhh_delta_c": -3.2,
        "hko_vhhh_running_max_delta_c": -1.6,
        "daily_max_c": 28.9,
        "market_bucket": 28,
        "settlement_source_status": "verified_live_provisional",
        "live_source_status": "live_provisional_available",
        "final_source_status": "final_not_published",
        "live_source": "Hong Kong Observatory Regional Weather",
        "settlement_source": "HKO Daily Extract",
        "aviation_context": {"station": "VHHH", "temp_c": 30.5, "decision_influence": False},
    }), encoding="utf-8")
    monkeypatch.setattr(MODULE, "latest_model", lambda _path: {})
    monkeypatch.setattr(MODULE, "latest_herbie", lambda _path: {})
    monkeypatch.setattr(MODULE, "load_us_official", lambda _path: {})
    monkeypatch.setattr(MODULE, "load_us_guidance", lambda _paths: {})
    monkeypatch.setattr(MODULE, "now_utc", lambda: "2026-08-01T07:00:00+00:00")
    monkeypatch.setattr(MODULE, "load_day_state", lambda _path: {
        "HKO": {
            "date": "2026-08-01",
            "day_max": 30.5,
            "day_max_time_local": "11:14",
            "last_good_metar": {
                "obs_dt": "2026-08-01T06:50:00+00:00",
                "temp_c": 30.0,
                "source": "AviationWX",
                "phenomena": ["TSRA"],
            },
            "last_day_state_info": {
                "state": "PEAK_LOCKED",
                "temperature_phase": "past_peak",
                "remaining_gain": 0.0,
            },
        }
    })

    rows = MODULE.enrich_targets([{
        "icao": "HKO",
        "city": "Hong Kong",
        "local_date": "2026-08-01",
        "market_unit": "C",
        "bucket_c": 28,
        "bucket_label": "28°C",
        "side": "YES",
    }], hko_official_path=official_path)

    assert rows[0]["bucket_interval_c"] == {"low": 28.0, "high": 29.0}
    facts = rows[0]["weather_facts"]
    assert facts["current_temp_c"] == 27.3
    assert facts["observed_max_c"] == 28.9
    assert facts["observation_source_station"] == "HKO"
    assert facts["temperature_phase"] is None
    assert facts["aviation_context"]["station"] == "VHHH"
    assert facts["aviation_context"]["decision_influence"] is False
    contract = facts["market_source_contract_v10"]
    assert contract["hko_day_epoch"] == {
        "reported_running_daily_max_c": 28.9,
        "observation_derived_daily_max_c": 28.9,
        "decision_running_daily_max_c": 28.9,
        "final_daily_max_c": None,
        "rollover_baseline_reported_max_c": None,
        "source_day_epoch_status": "confirmed_outside_rollover_guard",
        "source_day_epoch_confirmed": True,
        "raw_observation_retained": True,
    }
    assert contract["vhhh_date_aligned"] is True
    assert contract["hko_vhhh_delta_c"] == -3.2
    assert contract["hko_vhhh_running_max_delta_c"] == -1.6

    future = MODULE.enrich_targets([{
        "icao": "HKO",
        "city": "Hong Kong",
        "local_date": "2026-08-02",
        "market_unit": "C",
        "bucket_c": 28,
        "bucket_label": "28°C",
        "side": "YES",
    }], hko_official_path=official_path)[0]
    future_facts = future["weather_facts"]
    future_contract = future_facts["market_source_contract_v10"]
    assert future_facts["date_aligned"] is False
    assert future_facts["hko_current_temp_c"] is None
    assert future_facts["hko_running_daily_max_c"] is None
    assert future_facts["vhhh_current_temp_c"] == 30.5
    assert future_facts["vhhh_running_daily_max_c"] == 30.5
    assert future_facts["vhhh_date_aligned"] is False
    assert future_facts["hko_vhhh_delta_c"] is None
    assert future_facts["hko_vhhh_running_max_delta_c"] is None
    assert future_contract["date_aligned"] is False
    assert future_contract["market_reference_max_c"] is None
    assert future_contract["physical_bucket_state"]["state"] == "date_mismatch"
    assert future_contract["vhhh_date_aligned"] is False
    assert future_contract["hko_vhhh_delta_c"] is None
    assert future_contract["hko_vhhh_running_max_delta_c"] is None
    assert future_contract["vhhh_decision_influence"] is False


def test_hko_four_book_observations_share_one_generation():
    rows = [
        {"side": "YES", "bucket_label": "28°C", "weather_facts": {}},
        {"side": "NO", "bucket_label": "28°C", "weather_facts": {}},
        {"side": "YES", "bucket_label": "29°C", "weather_facts": {}},
        {"side": "YES", "bucket_label": "30°C", "weather_facts": {}},
    ]
    for row in rows:
        row.update({
            "captured_at_utc": "2026-08-01T07:00:00+00:00",
            "fetch_status": "ok",
            "best_ask": 0.1,
            "best_bid": 0.09,
            "ask_depth_usd": 100,
            "bid_depth_usd": 100,
            "asks_top": [],
            "bids_top": [],
            "spread": 0.01,
            "fill_1usd": {"fully_filled": True, "cost_usd": 1.0},
            "book_timestamp": "1",
            "book_hash": "hash",
        })
    MODULE.add_generation_metadata(rows, generation_id="hko-generation", builder_sha256="a" * 64)

    assert {row["capture_generation_id"] for row in rows} == {"hko-generation"}
    assert {row["weather_facts"]["capture_generation_id"] for row in rows} == {"hko-generation"}
    assert {(row["side"], row["bucket_label"]) for row in rows} == {
        ("YES", "28°C"), ("NO", "28°C"), ("YES", "29°C"), ("YES", "30°C")
    }


def test_wu_market_contract_keeps_saez_summary_separate_from_metar_v9(monkeypatch):
    monkeypatch.setattr(MODULE, "latest_model", lambda _path: {})
    monkeypatch.setattr(MODULE, "latest_herbie", lambda _path: {})
    monkeypatch.setattr(MODULE, "load_us_official", lambda _path: {})
    monkeypatch.setattr(MODULE, "load_us_guidance", lambda _paths: {})
    monkeypatch.setattr(MODULE, "load_hko_official", lambda _path: {})
    monkeypatch.setattr(MODULE, "load_wu_history_confirm", lambda _path: {})
    monkeypatch.setattr(MODULE, "now_utc", lambda: "2026-07-31T18:10:00+00:00")
    monkeypatch.setattr(MODULE, "load_day_state", lambda _path: {
        "SAEZ": {
            "date": "2026-07-31",
            "day_max": 21.0,
            "wu_temp": 24.0,
            "wu_time_utc": "2026-07-31T18:05:00+00:00",
            "last_good_metar": {
                "obs_dt": "2026-07-31T18:00:00+00:00",
                "temp_c": 21.0,
                "source": "NOAA",
            },
            "last_wu_history_confirm": {
                "target_local_date": "2026-07-31",
                "source_confirmed_intraday": True,
                "source_summary_max_c": 25.0,
                "source_summary_bucket": 25,
                "confirm_status": "current_day_summary_open",
                "finalized": False,
                "fetched_at_utc": "2026-07-31T18:06:00+00:00",
            },
        }
    })

    row = MODULE.enrich_targets([{
        "icao": "SAEZ",
        "city": "Buenos Aires",
        "local_date": "2026-07-31",
        "market_unit": "C",
        "bucket_c": 25,
        "bucket_label": "25°C",
        "side": "YES",
    }])[0]

    facts = row["weather_facts"]
    contract = facts["market_source_contract_v10"]
    assert facts["observed_max_c"] == 21.0  # frozen v9 is not silently changed
    assert contract["decision_influence"] is False
    assert contract["market_station"] == "SAEZ"
    assert contract["market_running_daily_max_c"] == 25.0
    assert contract["market_reference_max_c"] == 25.0
    assert contract["source_roles"]["official_settlement"] == (
        "weather_underground_daily_history_summary"
    )
    assert contract["physical_bucket_state"]["state"] == "inside_bucket"
    assert contract["aviation_context"]["running_daily_max_c"] == 21.0
    assert contract["aviation_context"]["decision_influence"] is False


def test_wu_contract_preserves_missing_and_date_mismatch_as_observations(monkeypatch):
    monkeypatch.setattr(MODULE, "latest_model", lambda _path: {})
    monkeypatch.setattr(MODULE, "latest_herbie", lambda _path: {})
    monkeypatch.setattr(MODULE, "load_us_official", lambda _path: {})
    monkeypatch.setattr(MODULE, "load_us_guidance", lambda _paths: {})
    monkeypatch.setattr(MODULE, "load_hko_official", lambda _path: {})
    monkeypatch.setattr(MODULE, "load_wu_history_confirm", lambda _path: {})
    monkeypatch.setattr(MODULE, "now_utc", lambda: "2026-08-01T18:10:00+00:00")
    monkeypatch.setattr(MODULE, "load_day_state", lambda _path: {
        "SAEZ": {
            "date": "2026-08-01",
            "day_max": 24.0,
            "last_good_metar": {"temp_c": 24.0, "source": "NOAA"},
            "last_wu_history_confirm": {
                "target_local_date": "2026-07-31",
                "source_confirmed_intraday": False,
                "source_summary_max_c": None,
                "confirm_status": "fetch_failed",
                "fetched_at_utc": "2026-08-01T18:06:00+00:00",
            },
        }
    })

    row = MODULE.enrich_targets([{
        "icao": "SAEZ",
        "city": "Buenos Aires",
        "local_date": "2026-08-01",
        "market_unit": "C",
        "bucket_c": 25,
        "bucket_label": "25°C",
        "side": "YES",
    }])[0]
    contract = row["weather_facts"]["market_source_contract_v10"]

    assert contract["source_status"] == "date_mismatch"
    assert contract["market_reference_max_c"] is None
    assert contract["physical_bucket_state"]["state"] == "date_mismatch"
    assert contract["aviation_context"]["running_daily_max_c"] == 24.0
    assert contract["decision_influence"] is False


def test_independent_wu_cache_supplies_contract_when_day_state_lacks_it(monkeypatch, tmp_path):
    wu_path = tmp_path / "wu_daily_history_confirm.json"
    wu_path.write_text(json.dumps({
        "generated_at_utc": "2026-07-31T18:06:00Z",
        "cities": {
            "SAEZ": {
                "target_local_date": "2026-07-31",
                "source_confirmed_intraday": True,
                "source_summary_max_c": 25.0,
                "source_summary_bucket": 25,
                "confirm_status": "current_day_summary_open",
                "finalized": False,
                "fetched_at_utc": "2026-07-31T18:06:00Z",
            }
        },
    }), encoding="utf-8")
    monkeypatch.setattr(MODULE, "latest_model", lambda _path: {})
    monkeypatch.setattr(MODULE, "latest_herbie", lambda _path: {})
    monkeypatch.setattr(MODULE, "load_us_official", lambda _path: {})
    monkeypatch.setattr(MODULE, "load_us_guidance", lambda _paths: {})
    monkeypatch.setattr(MODULE, "load_hko_official", lambda _path: {})
    monkeypatch.setattr(MODULE, "now_utc", lambda: "2026-07-31T18:10:00+00:00")
    monkeypatch.setattr(MODULE, "load_day_state", lambda _path: {
        "SAEZ": {
            "date": "2026-07-31",
            "day_max": 21.0,
            "last_good_metar": {
                "obs_dt": "2026-07-31T18:00:00+00:00",
                "temp_c": 21.0,
                "source": "NOAA",
            },
        }
    })

    result = MODULE.enrich_targets([{
        "icao": "SAEZ",
        "city": "Buenos Aires",
        "local_date": "2026-07-31",
        "market_unit": "C",
        "bucket_c": 25,
        "bucket_label": "25°C",
        "side": "YES",
    }], wu_history_path=wu_path)[0]
    contract = result["weather_facts"]["market_source_contract_v10"]

    assert contract["market_reference_max_c"] == 25.0
    assert contract["source_roles"]["official_settlement"] == (
        "weather_underground_daily_history_summary"
    )
    assert contract["physical_bucket_state"]["state"] == "inside_bucket"


def test_weather_snapshot_is_temporally_aligned_and_immutable():
    target = {"icao": "EFHK", "local_date": "2026-07-12"}
    states = {"EFHK": {"date": "2026-07-12", "day_max": 27, "day_max_time_local": "13:10", "last_good_metar": {"obs_dt": "2026-07-12T10:00:00+00:00", "temp_c": 26, "phenomena": ["TSRA"]}, "last_good_metar_first_seen_at": "2026-07-12T10:01:05+00:00", "last_good_metar_observation_id": "efhk-metar-1000", "last_good_metar_first_seen_status": "PROVEN", "last_day_state_info": {"state": "STALLING", "temperature_phase": "past_peak", "remaining_gain": .3, "trading_bias": "cancel_upper_tail"}, "last_source_qc_info": {"source_quality_grade": "A", "observation_trust_score": .9, "source_consistency_score": .95, "verification_ready_flag": True, "wu_present": True, "wu_age_min": 2, "wu_metar_delta": 0.1}}}
    fact = MODULE.weather_snapshot(target, states, "2026-07-12T10:10:00+00:00", "2026-07-12T10:09:00+00:00")
    assert fact["fresh"] is True
    assert fact["observed_max_c"] == 27
    assert fact["current_temp_c"] == 26
    assert fact["phenomena"] == ["TSRA"]
    assert fact["remaining_gain_c"] == .3
    assert fact["source_quality_grade"] == "A"
    assert fact["wu_present"] is True
    assert fact["wu_metar_delta_c"] == .1
    assert fact["observation_utc"] == "2026-07-12T10:00:00+00:00"
    assert fact["source_first_seen_at_utc"] == "2026-07-12T10:01:05+00:00"
    assert fact["source_observation_id"] == "efhk-metar-1000"
    assert fact["source_first_seen_status"] == "PROVEN"
    assert fact["observation_local_time"] == "2026-07-12T13:00:00+03:00"
    assert fact["local_time"] == "2026-07-12T13:10:00+03:00"
    assert fact["capture_local_time"] == "2026-07-12T13:10:00+03:00"
    assert fact["station_timezone"] == "Europe/Helsinki"


def test_weather_snapshot_recovers_noaa_metar_time_and_station_clock():
    target = {"icao": "CYYZ", "local_date": "2026-07-31"}
    states = {
        "CYYZ": {
            "date": "2026-07-31",
            "day_max": 29,
            "day_max_time_local": "14:00",
            "last_good_metar": {
                "obs_dt": None,
                "obs_age_min": 65,
                "time_utc": "17:00Z",
                "raw": "CYYZ 311700Z 15008KT 15SM FEW035 28/14 A2997",
                "temp_c": 28,
            },
        }
    }

    fact = MODULE.weather_snapshot(
        target,
        states,
        "2026-07-31T22:05:08+00:00",
        "2026-07-31T22:03:22+00:00",
    )

    assert fact["observation_utc"] == "2026-07-31T17:00:00+00:00"
    assert fact["observation_local_time"] == "2026-07-31T13:00:00-04:00"
    assert fact["local_time"] == "2026-07-31T18:05:08-04:00"
    assert fact["station_timezone"] == "America/Toronto"


def test_us_official_fallback_adds_source_time_without_changing_v9_freshness():
    observed = datetime(2026, 8, 1, 6, 52, tzinfo=timezone.utc)
    official = {
        "KATL": {
            "local_date": "2026-08-01",
            "freshest_source": "aviationweather_metar",
            "freshest_temp_c": 25.0,
            "awc": {"observation_utc": observed.timestamp(), "temp_c": 25.0},
            "nws": {
                "observation_utc": "2026-08-01T06:50:00+00:00",
                "temp_c": 25.0,
            },
        }
    }

    fact = MODULE.weather_snapshot(
        {"icao": "KATL", "local_date": "2026-08-01", "market_unit": "F"},
        {"KATL": {"date": "2026-07-31"}},
        "2026-08-01T07:14:00+00:00",
        "2026-08-01T07:13:00+00:00",
        official,
    )

    assert fact["date_aligned"] is False
    assert fact["fresh"] is False
    assert fact["source"] == "aviationweather_metar"
    assert fact["source_role"] == "us_official_fallback"
    assert fact["observation_utc"] == "2026-08-01T06:52:00+00:00"
    assert fact["observation_local_time"] == "2026-08-01T02:52:00-04:00"
    assert fact["capture_local_time"] == "2026-08-01T03:14:00-04:00"
    assert fact["observed_max_market_unit"] == 77.0


def test_us_official_high_water_uses_its_own_observation_identity_not_awc_clock():
    states = {
        "KSEA": {
            "date": "2026-08-28",
            "day_max": 17.2,
            "day_max_source_observation": {
                "obs_dt": "2026-08-28T17:53:00+00:00",
                "temp_c": 17.2,
                "source": "aviationweather_metar",
            },
            "day_max_source_observation_id": "awc-1753-17.2",
            "day_max_source_first_seen_at": "2026-08-28T17:56:35+00:00",
            "day_max_source_first_seen_status": "PROVEN",
            "last_good_metar": {
                "obs_dt": "2026-08-28T17:53:00+00:00",
                "temp_c": 17.2,
                "source": "aviationweather_metar",
            },
        }
    }
    official = {
        "KSEA": {
            "local_date": "2026-08-28",
            "freshest_temp_c": 18.0,
            "freshest_source": "nws_madis_latest",
            "day_max_c": 18.0,
            "day_max_observation_utc": "2026-08-28T18:20:00+00:00",
            "day_max_first_seen_at_utc": "2026-08-28T18:22:56+00:00",
            "day_max_source_observation_id": "nws-1820-18.0",
            "day_max_source": "nws_madis_latest",
            "day_max_source_temp_c": 18.0,
            "day_max_first_seen_status": "PROVEN",
            "nws": {
                "observation_utc": "2026-08-28T18:20:00+00:00",
                "temp_c": 18.0,
                "temp_precision": "nws_decoded",
            },
        }
    }

    fact = MODULE.weather_snapshot(
        {"icao": "KSEA", "local_date": "2026-08-28", "market_unit": "F"},
        states,
        "2026-08-28T18:25:00+00:00",
        "2026-08-28T18:24:00+00:00",
        official,
    )

    assert fact["observed_max_c"] == 18.0
    assert fact["observation_utc"] == "2026-08-28T18:20:00+00:00"
    assert fact["source_first_seen_at_utc"] == "2026-08-28T18:22:56+00:00"
    assert fact["source_observation_id"] == "nws-1820-18.0"
    assert fact["source"] == "nws_madis_latest"
    assert fact["source_role"] == "us_official_station_day_high_water"
    assert fact["official_day_max_identity_status"] == "PROVEN"
    assert fact["high_water_source_identity_required"] is True


def test_unproven_hotter_us_official_max_cannot_borrow_day_state_identity():
    states = {
        "KSEA": {
            "date": "2026-08-28",
            "day_max": 17.2,
            "day_max_source_observation": {
                "obs_dt": "2026-08-28T17:53:00+00:00",
                "temp_c": 17.2,
                "source": "aviationweather_metar",
            },
            "day_max_source_observation_id": "awc-1753-17.2",
            "day_max_source_first_seen_at": "2026-08-28T17:56:35+00:00",
            "day_max_source_first_seen_status": "PROVEN",
            "last_good_metar": {
                "obs_dt": "2026-08-28T17:53:00+00:00",
                "temp_c": 17.2,
                "source": "aviationweather_metar",
            },
        }
    }
    official = {
        "KSEA": {
            "local_date": "2026-08-28",
            "freshest_temp_c": 18.0,
            "freshest_source": "nws_madis_latest",
            "day_max_c": 18.0,
            "day_max_first_seen_status": "NO_EVIDENCE",
        }
    }

    fact = MODULE.weather_snapshot(
        {"icao": "KSEA", "local_date": "2026-08-28", "market_unit": "F"},
        states,
        "2026-08-28T18:25:00+00:00",
        "2026-08-28T18:24:00+00:00",
        official,
    )

    assert fact["observed_max_c"] == 18.0
    assert fact["source_observation_id"] is None
    assert fact["source_first_seen_at_utc"] is None
    assert fact["source_first_seen_status"] == "NO_EVIDENCE"
    assert fact["source_role"] == "us_official_station_day_high_water_unproven"
    assert fact["high_water_source_identity_required"] is True


def test_precise_us_official_max_owns_identity_for_same_rounded_metar_observation():
    states = {
        "KBKF": {
            "date": "2026-08-28",
            "day_max": 34.0,
            "day_max_source_observation": {
                "obs_dt": "2026-08-28T18:58:00+00:00",
                "temp_c": 34.0,
                "source": "aviationweather_metar",
            },
            # This legacy clock is deliberately impossible: it predates the
            # observation and must not survive merely because 33.7 C rounded
            # to 34 C in the primary day-state.
            "day_max_source_observation_id": "rounded-awc-34",
            "day_max_source_first_seen_at": "2026-08-28T18:56:59+00:00",
            "day_max_source_first_seen_status": "PROVEN",
            "last_good_metar": {
                "obs_dt": "2026-08-28T18:58:00+00:00",
                "temp_c": 34.0,
                "source": "aviationweather_metar",
            },
        }
    }
    official = {
        "KBKF": {
            "local_date": "2026-08-28",
            "freshest_temp_c": 33.7,
            "freshest_source": "aviationweather_metar",
            "day_max_c": 33.7,
            "day_max_observation_utc": "2026-08-28T18:58:00+00:00",
            "day_max_first_seen_at_utc": "2026-08-28T18:58:56+00:00",
            "day_max_source_observation_id": "precise-awc-1858-33.7",
            "day_max_source": "aviationweather_metar",
            "day_max_source_temp_c": 33.7,
            "day_max_first_seen_status": "PROVEN",
            "awc": {
                "observation_utc": "2026-08-28T18:58:00+00:00",
                "temp_c": 33.7,
                "temp_precision": "metar_t_group_0.1c",
            },
        }
    }

    fact = MODULE.weather_snapshot(
        {"icao": "KBKF", "local_date": "2026-08-28", "market_unit": "F"},
        states,
        "2026-08-28T19:13:14+00:00",
        "2026-08-28T19:12:56+00:00",
        official,
    )

    assert fact["observed_max_c"] == 34.0
    assert fact["official_day_max_c"] == 33.7
    assert fact["observation_utc"] == "2026-08-28T18:58:00+00:00"
    assert fact["source_first_seen_at_utc"] == "2026-08-28T18:58:56+00:00"
    assert fact["source_observation_id"] == "precise-awc-1858-33.7"
    assert fact["source_first_seen_status"] == "PROVEN"
    assert fact["official_day_max_identity_status"] == "PROVEN"
    assert fact["high_water_source_identity_required"] is True


def test_metar_time_reconstruction_handles_month_boundary():
    observed = MODULE.metar_observation_time_utc(
        {"raw": "METAR WSSS 312330Z 18004KT 9999 FEW018 29/25 Q1008"},
        "2026-08-01T00:05:00+00:00",
    )

    assert observed.isoformat() == "2026-07-31T23:30:00+00:00"


def test_weather_snapshot_rejects_future_or_stale_observation():
    target = {"icao": "X", "local_date": "2026-07-12"}
    future = {"X": {"date": "2026-07-12", "last_good_metar": {"obs_dt": "2026-07-12T10:10:01+00:00", "temp_c": 20}}}
    fact = MODULE.weather_snapshot(target, future, "2026-07-12T10:00:00+00:00", None)
    assert fact["fresh"] is False


def test_weather_snapshot_uses_parser_age_when_observation_datetime_is_absent():
    target = {"icao": "KSFO", "local_date": "2026-07-30", "market_unit": "F"}
    states = {
        "KSFO": {
            "date": "2026-07-30",
            "day_max": 15.6,
            "day_max_time_local": "00:00",
            "last_good_metar": {
                "obs_dt": None,
                "obs_age_min": 21,
                "temp_c": 15.0,
            },
        }
    }
    fact = MODULE.weather_snapshot(
        target,
        states,
        "2026-07-30T14:24:00+00:00",
        "2026-07-30T14:23:00+00:00",
    )
    assert fact["fresh"] is True
    assert fact["observation_age_minutes"] == 21.0
    assert fact["observed_max_market_unit"] == 60.08


def test_fahrenheit_new_local_day_uses_fresh_current_as_running_max_floor():
    target = {
        "icao": "KAUS", "local_date": "2026-07-24", "market_unit": "F"
    }
    states = {
        "KAUS": {
            "date": "2026-07-24",
            "day_max": None,
            "last_good_metar": {
                "obs_dt": "2026-07-24T05:00:00+00:00",
                "temp_c": 27.8,
            },
        }
    }
    fact = MODULE.weather_snapshot(
        target, states, "2026-07-24T05:05:00+00:00", None
    )
    assert fact["fresh"] is True
    assert fact["observed_max_c"] == 27.8
    assert fact["observed_max_market_unit"] == 82.04
