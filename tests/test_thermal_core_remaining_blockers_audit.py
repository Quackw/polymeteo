from __future__ import annotations

import json
from pathlib import Path

from scripts.thermal_core_remaining_blockers_audit import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_remaining_blockers_dedupes_hard_source_and_grade_c(tmp_path: Path) -> None:
    source_conflict = tmp_path / "source_conflict.json"
    source_grade = tmp_path / "source_grade.json"
    hard_source = tmp_path / "hard_source.json"
    strategy = tmp_path / "strategy.json"
    corridor = tmp_path / "corridor.json"
    paper = tmp_path / "paper.json"
    write_json(
        source_conflict,
        {
            "rows": [
                {
                    "classification": "hard_source_conflict",
                    "icao": "ZSPD",
                    "city": "Shanghai",
                    "blockers": "taf_conflict|source_grade_not_AB",
                }
            ]
        },
    )
    write_json(
        source_grade,
        {
            "rows": [
                {
                    "classification": "hard_grade_c",
                    "icao": "ZSPD",
                    "city": "Shanghai",
                    "blockers": "taf_conflict",
                },
                {
                    "classification": "grade_c_advisory",
                    "icao": "EPWA",
                    "city": "Warsaw",
                    "blockers": "model_or_closeout_grade_pressure",
                },
            ]
        },
    )
    write_json(
        hard_source,
        {
            "rows": [
                {
                    "icao": "ZSPD",
                    "repair_lane": "taf_mapping_watch",
                    "repair_priority": "P1",
                    "operator_action": "P1 taf_mapping_watch: check TAF/nowcast station mapping",
                }
            ]
        },
    )
    write_json(strategy, {"rows": []})
    write_json(corridor, {"summary": {"pass_live_corridor": 0, "too_expensive_now": 4, "missed_repricing_too_late": 2}})
    write_json(paper, {"summary": {"by_label": {"pre_peak_stall_upper_NO": 1}, "cities_with_new_simulated_orders": 1}})

    payload = build_payload(
        source_conflict_json=source_conflict,
        source_grade_json=source_grade,
        hard_source_drilldown_json=hard_source,
        strategy_promotion_json=strategy,
        live_corridor_json=corridor,
        paper_sim_json=paper,
        generated_at_utc="2026-05-24T15:00:00+00:00",
    )

    assert payload["summary"]["hard_source_icaos"] == ["ZSPD"]
    assert payload["summary"]["hard_source_scope"] == "city_scoped_only"
    assert payload["summary"]["repair_lane_counts"]["taf_mapping_watch"] == 1
    assert payload["summary"]["by_blocker_type"]["hard_source_conflict"] == 1
    assert "hard_source_grade" not in payload["summary"]["by_blocker_type"]
    assert payload["summary"]["by_blocker_type"]["pre_peak_stall_evidence_gap"] == 1
    assert payload["summary"]["by_blocker_type"]["no_live_pass"] == 1


def test_remaining_blockers_includes_yes_lp_shadow_gaps(tmp_path: Path) -> None:
    source_conflict = tmp_path / "source_conflict.json"
    source_grade = tmp_path / "source_grade.json"
    hard_source = tmp_path / "hard_source.json"
    strategy = tmp_path / "strategy.json"
    corridor = tmp_path / "corridor.json"
    paper = tmp_path / "paper.json"
    write_json(source_conflict, {"rows": []})
    write_json(source_grade, {"rows": []})
    write_json(hard_source, {"rows": []})
    write_json(
        strategy,
        {
            "rows": [
                {
                    "class": "yes_ladder_hot",
                    "promotion_verdict": "keep_shadow",
                    "promotion_reason": "win rate too low",
                    "operator_action": "keep shadow; do not promote",
                }
            ]
        },
    )
    write_json(corridor, {"summary": {"pass_live_corridor": 1}})
    write_json(paper, {"summary": {"by_label": {"pre_peak_stall_upper_NO": 9}, "cities_with_new_simulated_orders": 4}})

    payload = build_payload(
        source_conflict_json=source_conflict,
        source_grade_json=source_grade,
        hard_source_drilldown_json=hard_source,
        strategy_promotion_json=strategy,
        live_corridor_json=corridor,
        paper_sim_json=paper,
    )

    assert payload["summary"]["live_pass"] == 1
    assert payload["summary"]["by_blocker_type"] == {"strategy_promotion_gap": 1}
    assert payload["rows"][0]["class_or_strategy"] == "yes_ladder_hot"
    assert payload["rows"][0]["status"] == "keep_shadow"
