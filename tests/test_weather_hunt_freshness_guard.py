import importlib.util
import json
from pathlib import Path


PATH = Path(__file__).resolve().parents[1] / "deploy" / "bin" / "weather_hunt_freshness_guard.py"
SPEC = importlib.util.spec_from_file_location("weather_hunt_freshness_guard", PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(MODULE)


def write_board(root: Path, prefix: str, status: str) -> None:
    (root / f"{prefix}2026-08-03.json").write_text(json.dumps({"status": status}), encoding="utf-8")


def test_noncritical_gap_is_warning_not_failure(tmp_path):
    write_board(tmp_path, "weather_live_preprint_loop_", "warning_observation_incomplete")
    write_board(tmp_path, "weather_hot_city_watch_loop_", "ok")
    write_board(tmp_path, "weather_system_control_board_", "anything")
    problems, warnings = MODULE.check(300, tmp_path)
    assert problems == []
    assert warnings == [
        "weather_live_preprint_loop_2026-08-03.json:status:warning_observation_incomplete"
    ]


def test_integrity_gap_is_warning_not_observation_failure(tmp_path):
    write_board(tmp_path, "weather_live_preprint_loop_", "warning_integrity_incomplete")
    write_board(tmp_path, "weather_hot_city_watch_loop_", "ok")
    write_board(tmp_path, "weather_system_control_board_", "anything")
    problems, warnings = MODULE.check(300, tmp_path)
    assert problems == []
    assert warnings == [
        "weather_live_preprint_loop_2026-08-03.json:status:warning_integrity_incomplete"
    ]


def test_running_cycle_is_warming_warning_not_false_green(tmp_path):
    write_board(tmp_path, "weather_live_preprint_loop_", "running")
    write_board(tmp_path, "weather_hot_city_watch_loop_", "ok")
    write_board(tmp_path, "weather_system_control_board_", "anything")

    problems, warnings = MODULE.check(300, tmp_path)

    assert problems == []
    assert warnings == [
        "weather_live_preprint_loop_2026-08-03.json:status:running"
    ]


def test_integrity_block_is_visible_but_does_not_restart_live_process(tmp_path):
    write_board(tmp_path, "weather_live_preprint_loop_", "blocked_integrity")
    write_board(tmp_path, "weather_hot_city_watch_loop_", "ok")
    write_board(tmp_path, "weather_system_control_board_", "anything")

    problems, warnings = MODULE.check(300, tmp_path)

    assert problems == []
    assert warnings == [
        "weather_live_preprint_loop_2026-08-03.json:status:blocked_integrity"
    ]


def test_critical_degradation_still_fails(tmp_path):
    write_board(tmp_path, "weather_live_preprint_loop_", "degraded_weather_refresh")
    write_board(tmp_path, "weather_hot_city_watch_loop_", "ok")
    write_board(tmp_path, "weather_system_control_board_", "ok")
    problems, warnings = MODULE.check(300, tmp_path)
    assert problems == ["weather_live_preprint_loop_2026-08-03.json:status:degraded_weather_refresh"]
    assert warnings == []
