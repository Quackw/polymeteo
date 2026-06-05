import json
from pathlib import Path

from scripts import weather_brain_lesson_engine as engine


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def truth_row(icao: str = "ZGSZ", **overrides: object) -> dict:
    row = {
        "icao": icao,
        "city": "Shenzhen",
        "local_date": "2026-06-04",
        "audit_verdict": "exact_hit",
        "brain_verdict": "brain_primary_bucket_focus",
        "primary_bucket": 34,
        "runner_up_buckets": [{"bucket": 33, "probability": 0.21}],
        "truth_bucket": 34,
        "bucket_error": 0,
        "confidence": 86,
        "heating_path": "accelerating",
        "source_trust": "high_weather_trust",
        "bucket_risk": "focused_bucket_risk",
        "why_this_bucket": "temperature/heating supports 34C",
    }
    row.update(overrides)
    return row


def build(
    tmp_path: Path,
    *,
    truth_rows: list[dict],
    gap_rows: list[dict] | None = None,
    weather_rows: list[dict] | None = None,
    heat_rows: list[dict] | None = None,
    timing_rows: list[dict] | None = None,
) -> dict:
    truth = tmp_path / "truth.json"
    gap = tmp_path / "gap.json"
    weather = tmp_path / "weather.json"
    heat = tmp_path / "heat.json"
    timing = tmp_path / "timing.json"
    write_json(truth, {"rows": truth_rows})
    write_json(gap, {"rows": gap_rows or []})
    write_json(weather, {"rows": weather_rows or []})
    write_json(heat, {"rows": heat_rows or []})
    write_json(timing, {"rows": timing_rows or []})
    return engine.build_payload(
        truth_audit_json=truth,
        gap_repair_json=gap,
        weather_impact_json=weather,
        heating_path_json=heat,
        signal_timing_json=timing,
        generated_at_utc="2026-06-04T00:00:00+00:00",
    )


def test_lesson_engine_reinforces_exact_weather_reasoning(tmp_path: Path) -> None:
    payload = build(tmp_path, truth_rows=[truth_row()])

    row = payload["rows"][0]
    assert row["priority"] == "P2"
    assert row["lesson_type"] == "reinforce_primary_bucket_reasoning"
    assert row["diagnosis_layer"] == "reinforce_weather_reasoning"
    assert row["core_law"] == "temperature=heating_path=time_of_day"
    assert row["model_quality_only"] is True
    assert row["market_inputs_used"] is False


def test_lesson_engine_promotes_runner_up_when_truth_was_runner(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        truth_rows=[
            truth_row(
                audit_verdict="runner_up_hit",
                primary_bucket=34,
                runner_up_buckets=[{"bucket": 33, "probability": 0.31}],
                truth_bucket=33,
                bucket_error=1,
            )
        ],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P1"
    assert row["lesson_type"] == "promote_runner_up_hypothesis"
    assert row["repair_action"] == "tighten_primary_vs_runner_up_weather_separation"
    assert "runner-up" in row["brain_rule"]


def test_lesson_engine_prioritizes_time_heating_bucket_alignment(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        truth_rows=[
            truth_row(
                "WSSS",
                audit_verdict="wrong_bucket",
                primary_bucket=33,
                truth_bucket=34,
                bucket_error=-1,
                heating_path="accelerating",
                confidence=78,
            )
        ],
        heat_rows=[
            {
                "icao": "WSSS",
                "local_date": "2026-06-04",
                "heating_path": "accelerating",
                "current_temp_c": 32,
                "day_max_c": 34,
                "warm_rate_60m_c_h": 1.2,
                "hours_to_peak": None,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P0"
    assert row["lesson_type"] == "repair_time_heating_bucket_alignment"
    assert row["diagnosis_layer"] == "time_heating_bucket_alignment"
    assert row["repair_action"] == "add_or_tighten_time_heating_bucket_gate"
    assert "time-of-day heating" in row["brain_rule"]


def test_lesson_engine_does_not_train_from_context_only(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        truth_rows=[
            truth_row(
                "RPLL",
                audit_verdict="context_only_not_claimed",
                brain_verdict="brain_blocked_source",
                source_trust="source_repair_required",
                primary_bucket=35,
                truth_bucket=33,
                bucket_error=2,
            )
        ],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P1"
    assert row["diagnosis_layer"] == "source_trust"
    assert row["lesson_type"] == "repair_source_before_bucket_lesson"
    assert "until source/runtime trust is repaired" in row["brain_rule"]


def test_lesson_engine_does_not_promote_pending_source_without_current_gap(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        truth_rows=[
            truth_row(
                "CYYZ",
                audit_verdict="pending_truth",
                brain_verdict="brain_blocked_source",
                source_trust="source_repair_required",
                primary_bucket=30,
                truth_bucket=None,
                bucket_error=None,
            )
        ],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P2"
    assert row["diagnosis_layer"] == "truth_pending"
    assert row["lesson_type"] == "wait_for_truth_before_lesson"


def test_lesson_engine_keeps_pending_source_when_current_gap_confirms_block(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        truth_rows=[
            truth_row(
                "RPLL",
                audit_verdict="pending_truth",
                brain_verdict="brain_blocked_source",
                source_trust="source_repair_required",
                primary_bucket=35,
                truth_bucket=None,
                bucket_error=None,
            )
        ],
        gap_rows=[
            {
                "icao": "RPLL",
                "local_date": "2026-06-04",
                "priority": "P1",
                "brain_gaps": ["pending_truth", "source_blocks_brain"],
            }
        ],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P1"
    assert row["diagnosis_layer"] == "source_trust"
    assert row["lesson_type"] == "repair_source_before_bucket_lesson"


def test_lesson_engine_demotes_pending_source_when_gap_is_only_validation(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        truth_rows=[
            truth_row(
                "KATL",
                audit_verdict="pending_truth",
                brain_verdict="brain_blocked_source",
                source_trust="source_repair_required",
                primary_bucket=82,
                truth_bucket=None,
                bucket_error=None,
            )
        ],
        gap_rows=[
            {
                "icao": "KATL",
                "local_date": "2026-06-04",
                "priority": "P2",
                "brain_gaps": ["pending_truth", "late_context_only"],
            }
        ],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P2"
    assert row["diagnosis_layer"] == "truth_pending"
    assert payload["summary"]["active_repairs"] == []


def test_lesson_engine_turns_taf_conflict_gap_into_rulebook_repair(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        truth_rows=[
            truth_row(
                "KBKF",
                audit_verdict="pending_truth",
                brain_verdict="brain_uncertain",
                source_trust="low_or_watch_weather_trust",
                primary_bucket=89,
                truth_bucket=None,
                bucket_error=None,
                heating_path="accelerating",
                confidence=2,
            )
        ],
        gap_rows=[
            {
                "icao": "KBKF",
                "local_date": "2026-06-04",
                "priority": "P1",
                "brain_gaps": ["pending_truth", "surface_too_broad", "taf_conflict_blocks_brain"],
                "primary_repair": "resolve_taf_conflict_against_observed_heating_path",
            }
        ],
        heat_rows=[
            {
                "icao": "KBKF",
                "local_date": "2026-06-04",
                "heating_path": "accelerating",
                "current_temp_c": 31.0,
                "day_max_c": 31.0,
                "warm_rate_60m_c_h": 5.248,
                "hours_to_peak": 1.19,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P1"
    assert row["diagnosis_layer"] == "taf_vs_observed_heating_path"
    assert row["lesson_type"] == "repair_taf_vs_observed_heating_path"
    assert row["repair_action"] == "add_taf_vs_observed_heating_rule"
    assert "TAF" in row["brain_rule"]

    rulebook = engine.build_rulebook(payload)
    rules = {row["rule_id"]: row for row in rulebook["rows"]}
    assert "taf_vs_observed_heating_path" in rules
    assert rules["taf_vs_observed_heating_path"]["priority"] == "P1"
    assert rules["taf_vs_observed_heating_path"]["affected_icaos"] == ["KBKF"]


def test_rulebook_builds_core_rules_from_active_lessons(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        truth_rows=[
            truth_row(
                "WSSS",
                audit_verdict="wrong_bucket",
                primary_bucket=33,
                truth_bucket=34,
                bucket_error=-1,
                heating_path="accelerating",
            ),
            truth_row(
                "RPLL",
                audit_verdict="pending_truth",
                brain_verdict="brain_blocked_source",
                source_trust="source_repair_required",
                primary_bucket=35,
                truth_bucket=None,
                bucket_error=None,
            ),
        ],
        gap_rows=[
            {"icao": "RPLL", "local_date": "2026-06-04", "priority": "P1", "brain_gaps": ["source_blocks_brain"]},
        ],
        heat_rows=[{"icao": "WSSS", "local_date": "2026-06-04", "heating_path": "accelerating", "hours_to_peak": None}],
    )

    rulebook = engine.build_rulebook(payload)
    rule_ids = {row["rule_id"] for row in rulebook["rows"]}
    assert "time_heating_bucket_alignment" in rule_ids
    assert "source_trust_before_bucket_learning" in rule_ids
    assert rulebook["core_law"] == "temperature=heating_path=time_of_day"
    assert "WSSS" in rulebook["summary"]["affected_icaos"]
    assert "RPLL" in rulebook["summary"]["affected_icaos"]


def test_rulebook_promotes_current_bucket_vision_gap_to_p0(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        truth_rows=[
            truth_row(
                "ZBAA",
                audit_verdict="pending_truth",
                brain_verdict="brain_late_context",
                source_trust="late_context_only",
                primary_bucket=26,
                truth_bucket=None,
                bucket_error=None,
            )
        ],
        gap_rows=[
            {
                "icao": "ZBAA",
                "local_date": "2026-06-04",
                "priority": "P0",
                "brain_gaps": ["bucket_vision_incomplete", "pending_truth", "late_context_only"],
            }
        ],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P0"
    assert row["diagnosis_layer"] == "bucket_vision_or_surface"
    assert row["lesson_type"] == "repair_bucket_surface_coverage"
    rulebook = engine.build_rulebook(payload)
    rules = {row["rule_id"]: row for row in rulebook["rows"]}
    assert rules["complete_bucket_vision_before_claim"]["priority"] == "P0"
    assert rules["complete_bucket_vision_before_claim"]["affected_icaos"] == ["ZBAA"]


def test_rulebook_ingests_city_lesson_queue_as_city_rules(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        truth_rows=[
            truth_row("ZGSZ"),
        ],
    )
    city_queue = tmp_path / "city_queue.json"
    write_json(
        city_queue,
        {
            "rows": [
                {
                    "lesson_id": "ZUUU|time_heating_early_detection|32",
                    "priority": "P1",
                    "icao": "ZUUU",
                    "lesson_lane": "time_heating_early_detection",
                    "focus_bucket": 32,
                    "historical_gap_buckets": [30, 31, 32],
                    "market_evidence_used_for_lesson": True,
                    "market_inputs_used_for_core_decision": False,
                    "orders_sent": 0,
                },
                {
                    "lesson_id": "OEJN|runner_up_heating_rule|37",
                    "priority": "P1",
                    "icao": "OEJN",
                    "lesson_lane": "runner_up_heating_rule",
                    "focus_bucket": 37,
                    "runner_up_buckets": [38],
                    "market_evidence_used_for_lesson": True,
                    "market_inputs_used_for_core_decision": False,
                    "orders_sent": 0,
                },
            ]
        },
    )

    rulebook = engine.build_rulebook(payload, city_lesson_queue_json=city_queue)
    rules = {row["rule_id"]: row for row in rulebook["rows"]}

    assert "city_zuuu_time_heating_early_detection" in rules
    assert "city_oejn_runner_up_heating_rule" in rules
    zuuu = rules["city_zuuu_time_heating_early_detection"]
    assert zuuu["priority"] == "P1"
    assert zuuu["affected_icaos"] == ["ZUUU"]
    assert zuuu["focus_bucket"] == 32
    assert zuuu["market_inputs_used_for_core_decision"] is False
    assert zuuu["orders_sent"] == 0
    assert "temperature" in zuuu["rule"]
    assert "ZUUU" in rulebook["summary"]["affected_icaos"]
    assert rulebook["summary"]["by_rule_type"]["city_weather_brain_rule"] == 2


def test_lesson_engine_summarizes_pattern_rules(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        truth_rows=[
            truth_row("ZGSZ"),
            truth_row("WSSS", audit_verdict="runner_up_hit", primary_bucket=33, truth_bucket=34, bucket_error=-1),
        ],
    )

    assert payload["summary"]["rows"] == 2
    assert payload["summary"]["by_lesson_type"]["reinforce_primary_bucket_reasoning"] == 1
    assert payload["summary"]["by_lesson_type"]["promote_runner_up_hypothesis"] == 1
    assert payload["by_pattern"]


def test_lesson_engine_turns_after_fact_timing_into_repair(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        truth_rows=[
            truth_row(
                "ZBAA",
                audit_verdict="exact_hit",
                brain_verdict="brain_late_context",
                source_trust="late_context_only",
                primary_bucket=26,
                truth_bucket=26,
                bucket_error=0,
            )
        ],
        gap_rows=[
            {
                "icao": "ZBAA",
                "local_date": "2026-06-04",
                "priority": "P2",
                "brain_gaps": ["late_context_only"],
            }
        ],
        timing_rows=[
            {
                "icao": "ZBAA",
                "local_date": "2026-06-04",
                "timing_class": "after_fact",
                "timing_learning_candidate": True,
                "late_detection_reason": "market_already_repriced",
                "expected_early_signal": "pre_move_bucket_watch_from_heating_path_and_neighbor_surface",
                "timing_repair_action": "add_pre_move_timing_watch_before_after_fact",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["priority"] == "P1"
    assert row["diagnosis_layer"] == "timing_detection"
    assert row["lesson_type"] == "repair_late_timing_detection"
    assert row["repair_action"] == "add_timing_learning_loop_for_late_or_after_fact_signal"
    assert row["late_detection_reason"] == "market_already_repriced"
    assert row["expected_early_signal"] == "pre_move_bucket_watch_from_heating_path_and_neighbor_surface"

    rulebook = engine.build_rulebook(payload)
    rules = {row["rule_id"]: row for row in rulebook["rows"]}
    assert rules["timing_learning_late_or_after_fact"]["rule_type"] == "timing_learning"
    assert rules["timing_learning_late_or_after_fact"]["affected_icaos"] == ["ZBAA"]
