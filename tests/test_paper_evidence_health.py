from __future__ import annotations

import json
from pathlib import Path

from work.build_paper_evidence_health import build


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_missing_proof_is_explicit_not_green(tmp_path: Path) -> None:
    report = build(tmp_path)
    assert report["overall_status"] == "BROKEN"  # missing safety boundary is unsafe
    checks = {row["invariant"]: row for row in report["checks"]}
    assert checks["weather_to_book_generation"]["state"] == "NO_EVIDENCE"
    assert checks["book_to_entry"]["state"] == "NO_EVIDENCE"
    assert checks["book_to_entry"]["evidence"]["missing_entry_execution_proof"] == 0
    assert checks["v12_four_way_shadow"]["state"] == "NO_EVIDENCE"
    assert checks["v12_promotion_gate"]["state"] == "NO_EVIDENCE"


def test_complete_paper_chain_is_proven_without_live_permission(tmp_path: Path) -> None:
    write_json(tmp_path / "atomic_probability_passport/latest.json", {"summary": {"complete_events": 1}})
    safety = {"paper_only": True, "telegram_sent": False, "orders_sent": False, "live_changed": False, "risk_changed": False}
    write_json(tmp_path / "degree_transition_v10_shadow/latest.json", {
        "safety": safety,
        "cases": [{"atomic_generation_status": "complete", "single_monetary_paper_selection": {"entry_execution": {"entry_execution_status": "executable"}}}],
    })
    write_json(tmp_path / "degree_transition_v10_forward/state.json", {"positions": {"x": {"replacement_history": [{"real_bid": 0.2}]}}})
    write_json(tmp_path / "degree_transition_v10_forward/report.json", {
        "formula_changed": False, "decision_influence": False,
        "operational_control": {"new_position_mode": "observation_only"},
        "evidence_gate": {"eligible_officially_closed": 1, "required_closed": 20, "independent_days": 1},
    })
    write_json(tmp_path / "source_aligned_v12_shadow/latest.json", {
        "summary": {"replay_ready": 1, "shadow_selections": 1},
        "events": [{
            "capture_generation_id": "generation-1",
            "all_observations_retained": True,
            "alternatives": {
                "current_yes": {}, "current_no": {},
                "higher_step_1_yes": {}, "higher_step_2_yes": {},
            },
        }],
    })
    report = build(tmp_path)
    assert report["overall_status"] == "NEEDS_EVIDENCE"
    checks = {row["invariant"]: row for row in report["checks"]}
    assert checks["v12_four_way_shadow"]["state"] == "PROVEN"
    assert checks["v12_promotion_gate"]["state"] == "NO_EVIDENCE"
    assert all(
        row["state"] == "PROVEN"
        for row in report["checks"]
        if row["invariant"] != "v12_promotion_gate"
    )
