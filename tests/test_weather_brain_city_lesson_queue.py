import json
from pathlib import Path

from scripts import weather_brain_city_lesson_queue as queue


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload), encoding="utf-8")


def build_queue(tmp_path: Path, *, decisions=None, ladders=None, gaps=None, rulebook=None) -> dict:
    decision = tmp_path / "decision.json"
    ladder = tmp_path / "ladder.json"
    gap = tmp_path / "gap.json"
    weather = tmp_path / "weather.json"
    heat = tmp_path / "heat.json"
    rules = tmp_path / "rulebook.json"
    write_json(decision, {"rows": decisions or []})
    write_json(ladder, {"rows": ladders or []})
    write_json(gap, {"rows": gaps or []})
    write_json(weather, {"rows": []})
    write_json(heat, {"rows": []})
    write_json(rules, {"rows": rulebook or []})
    return queue.build_payload(
        decision_json=decision,
        gap_repair_json=gap,
        ladder_json=ladder,
        weather_impact_json=weather,
        heating_path_json=heat,
        rulebook_json=rules,
        generated_at_utc="2026-06-04T00:00:00+00:00",
    )


def by_icao(payload: dict) -> dict[str, dict]:
    return {row["icao"]: row for row in payload["rows"]}


def test_city_lesson_queue_promotes_zuuu_early_detection(tmp_path: Path) -> None:
    payload = build_queue(
        tmp_path,
        decisions=[
            {
                "icao": "ZUUU",
                "city": "Chengdu",
                "local_date": "2026-06-03",
                "brain_verdict": "brain_missing_bucket",
                "heating_path": "fragile",
            }
        ],
    )

    zuuu = by_icao(payload)["ZUUU"]
    assert zuuu["priority"] == "P1"
    assert zuuu["lesson_lane"] == "time_heating_early_detection"
    assert zuuu["focus_bucket"] == 32
    assert zuuu["brain_issue"] == "head_saw_bucket_too_late_or_not_at_all"
    assert zuuu["market_inputs_used_for_core_decision"] is False
    assert zuuu["orders_sent"] == 0


def test_city_lesson_queue_keeps_oejn_37_38_joint_hypothesis(tmp_path: Path) -> None:
    payload = build_queue(
        tmp_path,
        decisions=[
            {
                "icao": "OEJN",
                "city": "Jeddah",
                "local_date": "2026-06-03",
                "primary_bucket": 37,
                "runner_up_buckets": [{"bucket": 36}, {"bucket": 38}],
                "brain_verdict": "brain_late_context",
                "heating_path": "fragile",
            }
        ],
    )

    oejn = by_icao(payload)["OEJN"]
    assert oejn["lesson_lane"] == "runner_up_heating_rule"
    assert oejn["focus_bucket"] == 37
    assert 38 in oejn["runner_up_buckets"]
    assert "37C and 38C" in oejn["repair_rule"]


def test_city_lesson_queue_marks_wmkk_tropical_humidity_rule(tmp_path: Path) -> None:
    payload = build_queue(
        tmp_path,
        ladders=[{"icao": "WMKK", "surface_status": "surface_ok", "action": "watch_ok"}],
    )

    wmkk = by_icao(payload)["WMKK"]
    assert wmkk["priority"] == "P1"
    assert wmkk["lesson_lane"] == "tropical_humidity_heating_rule"
    assert wmkk["focus_bucket"] == 34
    assert "humidity" in wmkk["repair_rule"].lower()


def test_city_lesson_queue_separates_historical_memory_from_active_learning(tmp_path: Path) -> None:
    payload = build_queue(tmp_path)
    rows = by_icao(payload)

    assert payload["summary"]["active_repair_learning"] == ["OEJN", "WMKK", "ZUUU"]
    assert payload["summary"]["historical_lesson_queue"] == ["KLGA", "NZWN"]
    assert rows["NZWN"]["priority"] == "P2"
    assert rows["NZWN"]["historical_lesson_queue"] is True
    assert rows["KLGA"]["lesson_lane"] == "us_timing_history_pattern"
    assert 80 in rows["KLGA"]["historical_gap_buckets"]


def test_city_lesson_queue_closes_active_learning_when_rulebook_integrated(tmp_path: Path) -> None:
    payload = build_queue(
        tmp_path,
        rulebook=[
            {"rule_id": "city_oejn_runner_up_heating_rule"},
            {"rule_id": "city_wmkk_tropical_humidity_heating_rule"},
            {"rule_id": "city_zuuu_time_heating_early_detection"},
        ],
    )
    rows = by_icao(payload)

    assert payload["summary"]["active_repair_learning"] == []
    assert payload["summary"]["rulebook_integrated"] == ["OEJN", "WMKK", "ZUUU"]
    assert rows["OEJN"]["priority"] == "P2"
    assert rows["OEJN"]["rulebook_integrated"] is True
    assert rows["ZUUU"]["expected_rule_id"] == "city_zuuu_time_heating_early_detection"
