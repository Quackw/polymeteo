import csv
import importlib.util
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "work" / "build_weather_hardening_guard.py"
SPEC = importlib.util.spec_from_file_location("weather_hardening_guard", SCRIPT)
assert SPEC and SPEC.loader
guard = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(guard)


def write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def write_rows(path: Path, count: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["station", "date", "bucket"])
        writer.writeheader()
        for index in range(count):
            writer.writerow({"station": f"T{index}", "date": "2026-08-06", "bucket": index})


def test_complete_city_health_replaces_legacy_full_universe_row_assumption(
    tmp_path: Path, monkeypatch,
) -> None:
    out = tmp_path / "outputs"
    pm = tmp_path / "pm"
    cal = tmp_path / "cal"
    monkeypatch.setattr(guard, "OUT", out)
    monkeypatch.setattr(guard, "PM", pm)
    monkeypatch.setattr(guard, "CAL", cal)
    monkeypatch.setattr(guard, "DAY_STATE", pm / "data/day_state.json")
    monkeypatch.setattr(guard, "DAY_STATE_SHADOW", out / "weather_day_state_full_shadow.json")
    monkeypatch.setattr(guard, "DAY_STATE_GUARD", out / "weather_day_state_guard.json")
    monkeypatch.setattr(guard, "LEGACY_DAY_STATE_GUARD", out / f"weather_day_state_guard_{guard.RUN_DATE}.json")
    monkeypatch.setattr(guard, "CITY_STATION_DAY_HEALTH", out / "city_station_day_health/latest.json")
    monkeypatch.setattr(guard, "QUOTE_CACHE", pm / "data/polymarket_connection_quote_cache.json")
    monkeypatch.setattr(guard, "FRESH_PAIR_CSV", cal / "outputs/fresh_pair_candidates.csv")
    monkeypatch.setattr(guard, "REPORT_JSON", out / f"weather_hardening_guard_{guard.RUN_DATE}.json")
    monkeypatch.setattr(guard, "REPORT_MD", out / f"weather_hardening_guard_{guard.RUN_DATE}.md")

    weather = {f"T{index}": {"temp": 20} for index in range(48)}
    write_json(guard.DAY_STATE, weather)
    write_json(guard.DAY_STATE_SHADOW, weather)
    write_json(guard.DAY_STATE_GUARD, {"status": "ok"})
    write_json(guard.CITY_STATION_DAY_HEALTH, {"summary": {
        "current_day_events": 48,
        "current_day_proven": 48,
        "current_day_no_evidence": 0,
        "current_day_broken": 0,
    }})
    write_json(out / f"weather_live_preprint_loop_{guard.RUN_DATE}.json", {
        "status": "blocked_integrity",
        "failed_steps": ["build_project_integrity_audit"],
    })
    write_json(out / f"weather_hot_city_watch_loop_{guard.RUN_DATE}.json", {"status": "ok", "mode": "hot"})
    write_json(out / f"weather_core_data_integrity_audit_{guard.RUN_DATE}.json", {
        "status": "repair_first",
        "blockers": ["live loop status=blocked_integrity"],
    })
    for name in (
        "weather_signal_passport", "weather_city_passports",
        "weather_live_preprint_pult",
    ):
        write_rows(out / f"{name}_{guard.RUN_DATE}.csv", 5)
    write_rows(guard.FRESH_PAIR_CSV, 55)

    guard.main()

    result = json.loads(guard.REPORT_JSON.read_text(encoding="utf-8"))
    assert result["status"] == "warn"
    assert result["blockers"] == []
    assert result["protected_weather"]["guard_path"] == str(guard.DAY_STATE_GUARD)
    assert result["protected_weather"]["city_station_day_health"]["status"] == "PROVEN"
    assert sum("intentionally narrow" in row for row in result["warnings"]) == 3
    assert any("integrity state is non-fatal" in row for row in result["warnings"])


def test_local_midnight_rollover_no_evidence_does_not_latch_integrity_block(
    tmp_path: Path, monkeypatch,
) -> None:
    out = tmp_path / "outputs"
    pm = tmp_path / "pm"
    cal = tmp_path / "cal"
    monkeypatch.setattr(guard, "OUT", out)
    monkeypatch.setattr(guard, "PM", pm)
    monkeypatch.setattr(guard, "CAL", cal)
    monkeypatch.setattr(guard, "DAY_STATE", pm / "data/day_state.json")
    monkeypatch.setattr(guard, "DAY_STATE_SHADOW", out / "weather_day_state_full_shadow.json")
    monkeypatch.setattr(guard, "DAY_STATE_GUARD", out / "weather_day_state_guard.json")
    monkeypatch.setattr(guard, "LEGACY_DAY_STATE_GUARD", out / f"weather_day_state_guard_{guard.RUN_DATE}.json")
    monkeypatch.setattr(guard, "CITY_STATION_DAY_HEALTH", out / "city_station_day_health/latest.json")
    monkeypatch.setattr(guard, "QUOTE_CACHE", pm / "data/polymarket_connection_quote_cache.json")
    monkeypatch.setattr(guard, "FRESH_PAIR_CSV", cal / "outputs/fresh_pair_candidates.csv")
    monkeypatch.setattr(guard, "REPORT_JSON", out / f"weather_hardening_guard_{guard.RUN_DATE}.json")
    monkeypatch.setattr(guard, "REPORT_MD", out / f"weather_hardening_guard_{guard.RUN_DATE}.md")

    weather = {f"T{index}": {"temp": 20} for index in range(48)}
    write_json(guard.DAY_STATE, weather)
    write_json(guard.DAY_STATE_SHADOW, weather)
    write_json(guard.DAY_STATE_GUARD, {"status": "ok"})
    write_json(guard.CITY_STATION_DAY_HEALTH, {
        "summary": {
            "current_day_events": 47,
            "current_day_proven": 46,
            "current_day_no_evidence": 1,
            "current_day_broken": 0,
        },
        "events": [{
            "status": "NO_EVIDENCE",
            "source_contract": {
                "event_phase": "current_day",
                "missing_evidence": ["source_day_rollover_pending"],
            },
        }],
    })
    write_json(out / f"weather_live_preprint_loop_{guard.RUN_DATE}.json", {
        "status": "blocked_integrity",
        "failed_steps": ["build_project_integrity_audit"],
    })
    write_json(out / f"weather_hot_city_watch_loop_{guard.RUN_DATE}.json", {"status": "ok"})
    write_json(out / f"weather_core_data_integrity_audit_{guard.RUN_DATE}.json", {
        "status": "repair_first",
        "blockers": ["live loop status=blocked_integrity"],
    })
    for name in ("weather_signal_passport", "weather_city_passports", "weather_live_preprint_pult"):
        write_rows(out / f"{name}_{guard.RUN_DATE}.csv", 5)
    write_rows(guard.FRESH_PAIR_CSV, 55)

    guard.main()
    result = json.loads(guard.REPORT_JSON.read_text(encoding="utf-8"))
    assert result["status"] == "warn"
    assert result["blockers"] == []
    assert any("bounded source rollover" in row for row in result["warnings"])


def test_bounded_integrity_warning_is_non_fatal_only_without_failed_steps() -> None:
    assert guard.loop_integrity_warning_only({
        "status": "warning_integrity_incomplete",
        "failed_steps": [],
        "warning_steps": ["build_project_integrity_audit"],
    })
    assert not guard.loop_integrity_warning_only({
        "status": "warning_integrity_incomplete",
        "failed_steps": ["build_live_preprint_pult"],
        "warning_steps": ["build_project_integrity_audit"],
    })


def test_live_loop_staleness_allows_configured_ten_minute_cadence() -> None:
    assert guard.LIVE_LOOP_STALE_LIMIT_MINUTES >= 15.0


def test_hot_loop_safe_deferral_matches_configured_cadence() -> None:
    assert guard.HOT_LOOP_STALE_LIMIT_MINUTES >= 15.0
    assert guard.hot_loop_covers_hotlist({
        "status": "ok",
        "mode": "hot_deferred_recent_main_cycle",
    })
    assert guard.hot_loop_covers_hotlist({
        "status": "ok",
        "mode": "hot_deferred_server_load",
    })
    assert not guard.hot_loop_covers_hotlist({"status": "ok", "mode": "idle"})
