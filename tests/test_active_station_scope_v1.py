import copy
import json
import runpy
from pathlib import Path

from core.active_station_scope_v1 import station_is_active
from core.atomic_probability_passport import build_atomic_probability_passport
from work import capture_temperature_ladder_books as ladder
from work import capture_wu_fast_current as fast
from work import capture_wu_intraday_station_observations as intraday


def test_paused_cities_never_reach_calibration_and_other_events_are_unchanged():
    fixture = runpy.run_path(str(Path(__file__).with_name("test_atomic_probability_passport.py")))
    clean = fixture["payload"]()
    source = copy.deepcopy(clean)
    for station in ("ZSJN", "ZHCC"):
        for row in clean["rows"]:
            source["rows"].append({**copy.deepcopy(row), "icao": station})
    saved = copy.deepcopy(source)
    calls = []

    def calibration(station, *args):
        assert station_is_active(station)
        calls.append(station)
        return fixture["calibration"](station, *args)

    actual = build_atomic_probability_passport(
        source, calibration_loader=calibration, reference_utc=fixture["NOW"])
    expected = build_atomic_probability_passport(
        clean, calibration_loader=fixture["calibration"], reference_utc=fixture["NOW"])
    assert actual == expected
    assert calls
    assert source == saved


def test_cached_market_roster_and_wu_targets_cannot_reintroduce_paused_cities(tmp_path):
    stations = ("ZSJN", "ZHCC", "KATL")
    cache = tmp_path / "cache.json"
    cache.write_text(json.dumps({"rows": [
        {"icao": station, "token_id": station, "active": True,
         "accepting_orders": True, "local_date": "2026-09-07"}
        for station in stations
    ]}))
    assert [r["icao"] for r in ladder.load_targets(cache)] == ["KATL"]
    cache.write_text(json.dumps({"targets": [
        {"station": station, "date": "2026-09-07"} for station in stations
    ]}))
    assert [r["station"] for r in intraday.load_active_targets(cache)] == ["KATL"]


def test_fast_wu_rotation_and_retained_history_do_not_spend_slots_on_paused_cities():
    rows = [{"station": s, "date": "2026-09-07"} for s in ("ZSJN", "ZHCC", "KATL")]
    selected = fast.select_hot_stations(rows, limit=12)
    assert [r["station"] for r in selected] == ["KATL"]
    history = {s: {"station": s, "observed_local_date": "2026-09-07"}
               for s in ("ZSJN", "ZHCC", "EHAM")}
    saved = copy.deepcopy(history)
    retained = fast.retain_same_day_stations(selected, history, "2026-09-07", 12)
    assert {r["station"] for r in retained} == {"KATL", "EHAM"}
    assert history == saved
