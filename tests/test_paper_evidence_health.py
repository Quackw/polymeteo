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
    assert checks["v12_decision_journal"]["state"] == "NO_EVIDENCE"
    assert checks["v11_master_accounting"]["state"] == "NO_EVIDENCE"
    assert checks["official_weather_closeout_passports"]["state"] == "NO_EVIDENCE"
    assert checks["v11_v12_causal_comparison"]["state"] == "NO_EVIDENCE"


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
    journal_path = tmp_path / "source_aligned_v12_shadow/journal/decisions.jsonl"
    journal_path.parent.mkdir(parents=True)
    journal_path.write_text('{"record_id":"record-1"}\n', encoding="utf-8")
    write_json(tmp_path / "source_aligned_v12_shadow/journal_state.json", {
        "last_record_id": "record-1",
        "last_journal_path": str(journal_path),
        "records": 1,
    })
    write_json(tmp_path / "source_aligned_v12_shadow/latest.json", {
        "summary": {"replay_ready": 1, "shadow_selections": 1},
        "journal": {"status": "appended", "record_id": "record-1"},
        "events": [{
            "capture_generation_id": "generation-1",
            "all_observations_retained": True,
            "alternatives": {
                "current_yes": {}, "current_no": {},
                "higher_step_1_yes": {}, "higher_step_2_yes": {},
            },
        }],
    })
    write_json(tmp_path / "post_peak_upper_no_v11_forward/state.json", {
        "closed": {"one": {"official_weather_result_confirmed": True}},
        "active": {"two": {}},
    })
    write_json(tmp_path / "project_paper_accounting/master.json", {
        "summary": {"by_version": {"v11": {"positions": 2}}},
        "source_manifests": [{"model_version": "v11"}],
        "rows": [
            {
                "model_version": "v11",
                "evidence": {"official_weather_result_confirmed": True},
            },
            {"model_version": "v11", "evidence": {}},
        ],
    })
    write_json(tmp_path / "official_weather_closeouts/latest.json", {
        "passports": {
            "one": {
                "status": "PROVEN",
                "source_finalized": True,
                "date_aligned": True,
                "station_aligned": True,
                "official_daily_max_c": 31.0,
            }
        }
    })
    write_json(tmp_path / "v11_v12_causal_comparison/latest.json", {
        "summary": {
            "v11_positions": 2,
            "causally_comparable": 1,
            "no_evidence": 1,
            "v12_scored": 1,
        }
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


def test_journal_or_master_mismatch_is_never_green(tmp_path: Path) -> None:
    write_json(tmp_path / "source_aligned_v12_shadow/latest.json", {
        "journal": {"record_id": "new-record"}, "events": [],
    })
    write_json(tmp_path / "source_aligned_v12_shadow/journal_state.json", {
        "last_record_id": "old-record", "records": 4,
    })
    write_json(tmp_path / "post_peak_upper_no_v11_forward/state.json", {
        "closed": {"one": {}}, "active": {},
    })
    write_json(tmp_path / "project_paper_accounting/master.json", {
        "summary": {"by_version": {"v11": {"positions": 0}}},
        "source_manifests": [{"model_version": "v11"}],
    })

    checks = {row["invariant"]: row for row in build(tmp_path)["checks"]}
    assert checks["v12_decision_journal"]["state"] == "NO_EVIDENCE"
    assert checks["v11_master_accounting"]["state"] == "NO_EVIDENCE"
