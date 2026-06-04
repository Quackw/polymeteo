import json
from pathlib import Path

from scripts import weather_brain_rulebook_application_audit as audit


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload), encoding="utf-8")


def build(tmp_path: Path, *, decisions: list[dict], rules: list[dict]) -> dict:
    decision = tmp_path / "decision.json"
    rulebook = tmp_path / "rulebook.json"
    gap = tmp_path / "gap.json"
    truth = tmp_path / "truth.json"
    write_json(decision, {"rows": decisions})
    write_json(rulebook, {"rows": rules})
    write_json(gap, {"summary": {"p0_icaos": ["ZBAA"], "p1_icaos": ["RPLL"]}, "rows": []})
    write_json(truth, {"summary": {"rows": 1}, "rows": []})
    return audit.build_payload(
        decision_json=decision,
        rulebook_json=rulebook,
        gap_repair_json=gap,
        truth_audit_json=truth,
        generated_at_utc="2026-06-04T00:00:00+00:00",
    )


def city_rule(icao: str = "ZUUU", focus: int = 32) -> dict:
    return {
        "rule_id": f"city_{icao.lower()}_time_heating_early_detection",
        "rule_type": "city_weather_brain_rule",
        "affected_icaos": [icao],
        "source_lesson_lane": "time_heating_early_detection",
        "focus_bucket": focus,
    }


def test_rulebook_application_audit_confirms_applied_city_rule(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        rules=[city_rule()],
        decisions=[
            {
                "icao": "ZUUU",
                "brain_verdict": "brain_primary_with_neighbor_watch",
                "primary_bucket": 31,
                "runner_up_buckets": [{"bucket": 32, "source": "weather_brain_rulebook"}],
                "rulebook_applied": True,
                "applicable_rule_ids": ["city_zuuu_time_heating_early_detection"],
            }
        ],
    )

    row = payload["rows"][0]
    assert row["priority"] == "OK"
    assert row["application_status"] == "applied_to_decision"
    assert row["visible_buckets"] == [31, 32]
    assert payload["summary"]["applied_city_rule_icaos"] == ["ZUUU"]
    assert payload["orders_sent"] == 0


def test_rulebook_application_audit_flags_rule_not_attached(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        rules=[city_rule()],
        decisions=[
            {
                "icao": "ZUUU",
                "brain_verdict": "brain_primary_with_neighbor_watch",
                "primary_bucket": 31,
                "runner_up_buckets": [{"bucket": 32}],
                "rulebook_applied": False,
                "applicable_rule_ids": [],
            }
        ],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P0"
    assert row["application_status"] == "rule_not_applied"
    assert row["next_repair"] == "wire_rulebook_city_rule_into_weather_brain_decision"


def test_rulebook_application_audit_flags_missing_focus_bucket(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        rules=[city_rule()],
        decisions=[
            {
                "icao": "ZUUU",
                "brain_verdict": "brain_primary_with_neighbor_watch",
                "primary_bucket": 31,
                "runner_up_buckets": [{"bucket": 30}],
                "rulebook_applied": True,
                "applicable_rule_ids": ["city_zuuu_time_heating_early_detection"],
            }
        ],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P0"
    assert row["application_status"] == "focus_bucket_not_visible"
    assert row["next_repair"] == "keep_rule_focus_bucket_visible_in_primary_or_runner_up"
