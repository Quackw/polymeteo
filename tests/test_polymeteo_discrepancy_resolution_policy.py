from scripts.polymeteo_discrepancy_resolution_policy import (
    anti_circumvention_rules,
    blocked_if_floor_replay_fails,
    conflict_priority_sets,
    enhance_conflict_register,
    gate_refinement_rows,
)


def test_enhance_conflict_register_applies_catalog_metadata():
    rows = enhance_conflict_register(
        [
            {
                "area": "city_rollout",
                "artifact_a": "a",
                "artifact_b": "b",
                "inconsistency": "x",
                "correct_interpretation": "y",
                "action": "z",
            }
        ]
    )
    assert rows[0]["id"] == "CF-001"
    assert rows[0]["unsafe_action_to_avoid"] == "using older caution bucket as rollout permission"


def test_gate_refinement_rows_keep_floor_fragility_rule_visible():
    rows = gate_refinement_rows()
    matched = [row for row in rows if row["blocked_by"] == "floor_override_fragility"]
    assert len(matched) == 1
    assert matched[0]["category"] == "hard_fail"


def test_conflict_priority_sets_preserve_first_wave_conflicts():
    conflicts = enhance_conflict_register(
        [{"area": key, "artifact_a": "a", "artifact_b": "b", "inconsistency": "x", "correct_interpretation": "y", "action": "z"} for key in (
            "city_rollout",
            "station_fixes",
            "confidence_interpretation",
            "robustness_usage",
            "signal_logic",
            "deployment_readiness",
        )]
    )
    priorities = conflict_priority_sets(conflicts)
    assert [row["id"] for row in priorities["resolve_first"]] == ["CF-001", "CF-002", "CF-005"]


def test_anti_circumvention_and_blocked_rows_cover_runtime_and_proof_points():
    rules = {row["rule"] for row in anti_circumvention_rules()}
    blocked = {row["blocked_item"] for row in blocked_if_floor_replay_fails()}
    assert "no raw-score-only promotion" in rules
    assert "temperature calibration changes in runtime" in blocked
    assert "using any city as rollout proof point" in blocked
