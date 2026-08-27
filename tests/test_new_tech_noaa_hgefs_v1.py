from __future__ import annotations

import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path


PATH = Path(__file__).parents[1] / "scripts" / "new_tech_noaa_hgefs_v1.py"
SPEC = importlib.util.spec_from_file_location("new_tech_noaa_hgefs_v1", PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(MODULE)


def test_activation_boundary_matches_config() -> None:
    config = json.loads((PATH.parents[1] / "config" / "new_tech_noaa_hgefs_v1_boundary.json").read_text())
    assert MODULE.BOUNDARY_ID == config["boundary_id"]


def test_idx_selects_only_2m_tmp_range() -> None:
    idx = "\n".join([
        "1:0:d=2026082712:UGRD:10 m above ground:6 hour fcst:P-ENS=0",
        "2:100:d=2026082712:TMP:2 m above ground:6 hour fcst:P-ENS=0",
        "3:175:d=2026082712:PRMSL:mean sea level:6 hour fcst:P-ENS=0",
    ])
    assert MODULE.parse_idx(idx) == (100, 174)


def test_bucket_probabilities_preserve_tail_intervals() -> None:
    buckets = [
        {"label": "≤20", "low_c": None, "high_c": 20.5},
        {"label": "21", "low_c": 20.5, "high_c": 21.5},
        {"label": "≥22", "low_c": 21.5, "high_c": None},
    ]
    result = MODULE.distribution([20.4, 20.5, 21.4, 21.5], buckets)
    assert [row["members"] for row in result["buckets"]] == [1, 2, 1]
    assert result["member_count"] == 4
    assert result["outside_bucket_count"] == 0


def test_build_request_is_celsius_only_and_shadow_only() -> None:
    ladder = {
        "capture_generation_id": "g1", "captured_at_utc": "2026-08-27T12:00:00Z",
        "rows": [
            {"market_unit": "C", "side": "YES", "icao": "UUWW", "local_date": "2026-08-28", "event_slug": "moscow", "city": "Moscow", "bucket_label": "20", "bucket_interval_c": {"low": 19.5, "high": 20.5}},
            {"market_unit": "C", "side": "NO", "icao": "UUWW", "local_date": "2026-08-28", "event_slug": "moscow", "bucket_label": "20", "bucket_interval_c": {"low": 19.5, "high": 20.5}},
            {"market_unit": "F", "side": "YES", "icao": "KLGA", "local_date": "2026-08-28", "event_slug": "nyc", "bucket_label": "80", "bucket_interval_c": {"low": 26.0, "high": 27.0}},
        ],
    }
    stations = {"stations": {"UUWW": {"lat": 55.6, "lon": 37.2, "timezone": "Europe/Moscow"}}}
    request = MODULE.build_request(ladder, stations, [])
    assert request["event_count"] == 1
    assert request["events"][0]["buckets"] == [{"label": "20", "low_c": 19.5, "high_c": 20.5}]
    assert request["safety"] == MODULE.SAFETY


def test_attach_never_uses_snapshot_captured_after_card() -> None:
    cards = [{"transition_event_id": "t1", "canary_card_id": "c1", "station": "UUWW", "local_date": "2026-08-28", "decision_at_utc": "2026-08-27T12:00:00Z"}]
    late = {"snapshot_id": "late", "run_completed_at_utc": "2026-08-27T12:01:00Z", "events": [{"station": "UUWW", "local_date": "2026-08-28", "status": "OK"}]}
    report = MODULE.attach(cards, [late])
    assert report["links"][0]["status"] == "MISSING"
    assert report["links"][0]["reason"] == "NO_CAUSAL_PRE_CARD_HGEFS_SNAPSHOT"


def test_required_leads_are_six_hourly_and_local_date_aligned() -> None:
    cycle = datetime(2026, 8, 27, 12, tzinfo=timezone.utc)
    events = [{"local_date": "2026-08-28", "station_mapping": {"timezone": "Europe/Moscow"}}]
    leads = MODULE.required_leads(events, cycle, max_lead=48)
    assert leads == [12, 18, 24, 30]


def test_same_local_day_cycle_is_not_reported_as_complete() -> None:
    cycle = datetime(2026, 8, 27, 12, tzinfo=timezone.utc)
    local_tz = MODULE.ZoneInfo("Europe/Moscow")
    assert not MODULE.full_local_day_available(cycle, datetime(2026, 8, 27).date(), local_tz)
    assert MODULE.full_local_day_available(cycle, datetime(2026, 8, 28).date(), local_tz)


def test_regular_global_grid_index_wraps_longitude_and_rounds_nearest() -> None:
    index, grid_lat, grid_lon = MODULE.regular_global_quarter_degree_index(55.61, 37.22)
    assert (grid_lat, grid_lon) == (55.5, 37.25)
    assert index == 138 * 1440 + 149
    west_index, _, west_lon = MODULE.regular_global_quarter_degree_index(0.0, -0.1)
    assert west_lon == 0.0
    assert west_index == 360 * 1440
