import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path


PATH = Path(__file__).resolve().parents[1] / "work" / "guard_day_state_full_snapshot.py"
SPEC = importlib.util.spec_from_file_location("guard_day_state_full_snapshot", PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(MODULE)


NOW = datetime(2026, 8, 3, 12, 0, tzinfo=timezone.utc)


def write(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")


def station(date="2026-08-03", observed="2026-08-03T11:40:00+00:00"):
    return {
        "date": date,
        "day_max": 31.0,
        "last_good_metar": {"obs_dt": observed, "temp_c": 30.0},
        "last_day_state_info": {"temperature_phase": "near_peak", "remaining_gain": 0.5},
    }


def test_stale_large_shadow_is_preserved_but_not_promoted_green(tmp_path):
    current = tmp_path / "current.json"
    shadow = tmp_path / "shadow.json"
    floor = tmp_path / "floor.json"
    report = tmp_path / "report.json"
    write(current, {})
    write(shadow, {"ZBAA": station(date="2026-08-01")})
    write(floor, {})

    result = MODULE.guard(
        current_path=current,
        shadow_path=shadow,
        floor_path=floor,
        report_path=report,
        minimum_stations=1,
        as_of_utc=NOW,
    )

    assert result["status"] == "degraded"
    assert result["action"] == "restored_rows_for_observation"
    assert json.loads(shadow.read_text())["ZBAA"]["date"] == "2026-08-01"
    assert result["stale_snapshot_promoted_as_healthy"] is False


def test_fresh_complete_current_refreshes_shadow(tmp_path):
    current = tmp_path / "current.json"
    shadow = tmp_path / "shadow.json"
    floor = tmp_path / "floor.json"
    report = tmp_path / "report.json"
    write(current, {"ZBAA": station()})
    write(shadow, {})
    write(floor, {})

    result = MODULE.guard(
        current_path=current,
        shadow_path=shadow,
        floor_path=floor,
        report_path=report,
        minimum_stations=1,
        as_of_utc=NOW,
    )

    assert result["status"] == "ok"
    assert result["action"] == "refreshed_healthy_shadow"
    assert json.loads(shadow.read_text())["ZBAA"]["day_max"] == 31.0
