from __future__ import annotations

import importlib.util
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PATH = ROOT / "work/audit_airport_transition_active_entries.py"
SPEC = importlib.util.spec_from_file_location("active_entry_audit", PATH)
assert SPEC and SPEC.loader
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def test_active_entry_audit_proves_complete_causal_entry(tmp_path: Path) -> None:
    journal = tmp_path / "journal"
    journal.mkdir()
    event = {
        "icao": "WMKK",
        "local_date": "2026-08-05",
        "source_status": "complete",
        "timing_evidence": {
            "status": "causal_available",
            "phase": "EXPECTED_PEAK_WINDOW",
            "minutes_to_peak": {"p10": 20, "p50": 60, "p90": 100},
            "fifth_layer_verdict": "HEATING_CONTINUES",
        },
        "joint_probability_surface": {"calibration_sample_size": 20},
        "single_monetary_shadow_selection": {
            "economics": {"exit_status": "executable"},
        },
    }
    record = {
        "record_id": "r1",
        "capture_generation_id": "g1",
        "events": [event],
        "portfolio_actions": [{
            "action": "OPEN",
            "exposure_key": "WMKK|2026-08-05",
            "token_id": "token-1",
        }],
    }
    (journal / "airport_degree_transition_2026-08-05.jsonl").write_text(
        json.dumps(record) + "\n", encoding="utf-8"
    )
    state = {"active_positions": {"WMKK|2026-08-05": {
        "token_id": "token-1",
        "strategy": "PRE_HIT_NEXT_YES",
        "entry_monetary_shadow_contract": {"status": "ELIGIBLE"},
    }}}

    report = MODULE.audit(state, journal)

    assert report["status_counts"] == {"PROVEN": 1, "NO_EVIDENCE": 0, "BROKEN": 0}
    assert report["journal_read_status"] == "PROVEN"


def test_active_entry_audit_marks_missing_generation_no_evidence(tmp_path: Path) -> None:
    journal = tmp_path / "journal"
    journal.mkdir()
    state = {"active_positions": {"WMKK|2026-08-05": {
        "token_id": "legacy",
        "strategy": "EARLY_FORECAST_VALUE",
    }}}

    report = MODULE.audit(state, journal)

    assert report["status_counts"]["NO_EVIDENCE"] == 1
    assert "entry_generation_not_found" in report["rows"][0]["reasons"]


def test_active_entry_audit_uses_embedded_current_receipt_without_journal_scan(
    tmp_path: Path, monkeypatch,
) -> None:
    journal = tmp_path / "journal"
    journal.mkdir()
    monkeypatch.setattr(
        MODULE,
        "_entry_snapshot",
        lambda unused: (_ for _ in ()).throw(AssertionError("journal scanned")),
    )
    state = {
        "updated_at_utc": "2026-08-06T18:00:00+00:00",
        "active_positions": {
            "EPWA|2026-08-06": {
                "token_id": "token-1",
                "capture_generation_id": "g1",
                "strategy": "POST_PEAK_UPPER_NO",
                "entry_monetary_shadow_contract": {"status": "ELIGIBLE"},
                "entry_timing_evidence": {
                    "status": "causal_available",
                    "phase": "AFTER_EXPECTED_WINDOW",
                    "minutes_to_peak": {"p10": -30, "p50": -10, "p90": 10},
                },
                "entry_weather": {"source_status": "operational_fast_available"},
                "entry_passport": {
                    "status": "PROVEN",
                    "capture_generation_id": "g1",
                },
                "entry_execution_receipt": {
                    "status": "PROVEN",
                    "token_id": "token-1",
                    "capture_generation_id": "g1",
                    "entry_fee_usd": 0.01,
                    "freshness": {"status": "fresh", "age_seconds": 299.0},
                    "fill": {"fully_filled": True},
                    "quote": {
                        "best_ask": 0.2,
                        "ask_depth_usd": 10.0,
                        "spread": 0.03,
                    },
                },
            }
        },
    }

    report = MODULE.audit(state, journal)

    assert report["overall_status"] == "PROVEN"
    assert report["status_counts"] == {
        "PROVEN": 1, "NO_EVIDENCE": 0, "BROKEN": 0,
    }
    assert report["rows"][0]["proof_source"] == "embedded_position_receipt"


def test_active_entry_audit_does_not_call_sparse_low_confidence_timing_proven(
    tmp_path: Path,
) -> None:
    journal = tmp_path / "journal"
    journal.mkdir()
    state = {
        "active_positions": {
            "EPWA|2026-08-06": {
                "token_id": "token-1",
                "capture_generation_id": "g1",
                "strategy": "POST_PEAK_UPPER_NO",
                "entry_monetary_shadow_contract": {"status": "ELIGIBLE"},
                "entry_timing_evidence": {
                    "status": "causal_available",
                    "confidence": "low",
                    "sample_count": 1,
                    "phase": "AFTER_EXPECTED_WINDOW",
                    "minutes_to_peak": {"p10": -500, "p50": -400, "p90": -300},
                },
                "entry_passport": {"status": "PROVEN", "capture_generation_id": "g1"},
                "entry_execution_receipt": {
                    "status": "PROVEN",
                    "token_id": "token-1",
                    "capture_generation_id": "g1",
                    "entry_fee_usd": 0.01,
                    "freshness": {"status": "fresh", "age_seconds": 20.0},
                    "fill": {"fully_filled": True},
                    "quote": {
                        "best_ask": 0.2,
                        "ask_depth_usd": 10.0,
                        "spread": 0.03,
                    },
                },
            }
        }
    }

    report = MODULE.audit(state, journal)

    assert report["overall_status"] == "NO_EVIDENCE"
    assert report["status_counts"] == {
        "PROVEN": 0, "NO_EVIDENCE": 1, "BROKEN": 0,
    }
    assert report["rows"][0]["reasons"] == [
        "timing_profile_low_confidence",
        "timing_profile_sparse_history",
    ]
