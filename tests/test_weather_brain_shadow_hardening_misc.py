from __future__ import annotations

import sys
from pathlib import Path

from scripts import weather_brain_calibration_hardening_board as calibration
from scripts import weather_brain_consensus_vs_primary_shadow_board as consensus
from scripts import weather_brain_probability_repair_board as probability
from scripts import weather_brain_settlement_city_verification_board as settlement
from scripts import weather_brain_source_reliability_drilldown_board as source

sys.path.append(str(Path(__file__).resolve().parent))

from weather_brain_shadow_hardening_fixtures import truth_row, write_json

def test_probability_repair_flags_overconfident_bin(tmp_path: Path) -> None:
    prob = tmp_path / "probability.json"
    write_json(
        prob,
        {
            "summary": {"scored_observations": 61, "high_probability_observations": 61, "high_probability_misses": 52},
            "by_probability_bin": [
                {
                    "probability_bin": "60-69",
                    "n": 61,
                    "expected_hit_rate": 0.643,
                    "observed_hit_rate": 0.148,
                    "calibration_gap": -0.495,
                    "mean_brier": 0.37,
                    "quality": "miscalibrated_repair",
                }
            ],
        },
    )

    payload = probability.build_payload(probability_json=prob, generated_at_utc="2026-06-08T09:00:00+00:00")

    assert payload["rows"][0]["repair_action"] == "strong_overconfidence_repair"
    assert payload["rows"][0]["shadow_probability_cap"] == 45
    assert payload["rows"][0]["rows"] == 61
    assert payload["rows"][0]["expected_hits"] == 39.223
    assert payload["rows"][0]["observed_hits"] == 9.028
    assert payload["rows"][0]["excess_expected_hits"] == 30.195
    assert payload["trading_logic_changed"] is False


def test_settlement_city_verification_blocks_mismatch(tmp_path: Path) -> None:
    settle = tmp_path / "settlement.json"
    truth = tmp_path / "truth.json"
    closeout = tmp_path / "closeout.json"
    conflict = tmp_path / "conflict.json"
    write_json(settle, {"rows": [{"icao": "LLBG", "source_match_status": "mismatch", "issues": ["station_mismatch:LLBG!=XXXX"]}]})
    write_json(truth, {"rows": [truth_row(icao="LLBG")]})
    write_json(closeout, {"rows": []})
    write_json(conflict, {"rows": [{"icao": "LLBG", "source_role": "weather_fact_primary"}]})

    payload = settlement.build_payload(
        settlement_json=settle,
        truth_audit_json=truth,
        closeout_json=closeout,
        source_conflict_json=conflict,
        generated_at_utc="2026-06-08T09:00:00+00:00",
    )

    assert payload["rows"][0]["settlement_verification_status"] == "blocked_settlement_mismatch"
    assert payload["summary"]["blocked_icaos"] == ["LLBG"]


def test_consensus_shadow_reports_missing_history_without_inventing_uplift(tmp_path: Path) -> None:
    truth = tmp_path / "truth.json"
    decision = tmp_path / "decision.json"
    journal = tmp_path / "consensus.jsonl"
    write_json(truth, {"rows": [truth_row(icao="KAUS", primary_bucket=85, truth_bucket=85, bucket_error=0)]})
    write_json(decision, {"rows": [{"icao": "KAUS", "local_date": "2026-06-01", "primary_bucket": 85}]})

    payload = consensus.build_payload(
        truth_audit_json=truth,
        decision_json=decision,
        consensus_journal_jsonl=journal,
        generated_at_utc="2026-06-08T09:00:00+00:00",
    )

    assert payload["summary"]["comparable_consensus_rows"] == 0
    assert payload["summary"]["verdict"] == "missing_consensus_history"
    assert payload["summary"]["new_snapshots_appended"] == 1
    assert payload["summary"]["journal_rows"] == 1
    assert payload["rows"][0]["comparison"] == "missing_consensus_history"


def test_consensus_shadow_compares_when_bucket_exists(tmp_path: Path) -> None:
    truth = tmp_path / "truth.json"
    decision = tmp_path / "decision.json"
    journal = tmp_path / "consensus.jsonl"
    write_json(truth, {"rows": [truth_row(icao="KAUS", primary_bucket=85, truth_bucket=90, bucket_error=-5)]})
    write_json(decision, {"rows": [{"icao": "KAUS", "local_date": "2026-06-01", "primary_bucket": 85, "consensus_bucket": 90}]})

    payload = consensus.build_payload(
        truth_audit_json=truth,
        decision_json=decision,
        consensus_journal_jsonl=journal,
        generated_at_utc="2026-06-08T09:00:00+00:00",
    )

    assert payload["summary"]["comparable_consensus_rows"] == 1
    assert payload["summary"]["verdict"] == "consensus_shows_shadow_uplift"
    assert payload["summary"]["new_snapshots_appended"] == 1
    assert payload["rows"][0]["comparison"] == "consensus_beats_primary"


def test_consensus_shadow_journal_dedupes_snapshot_rows(tmp_path: Path) -> None:
    truth = tmp_path / "truth.json"
    decision = tmp_path / "decision.json"
    journal = tmp_path / "consensus.jsonl"
    write_json(truth, {"rows": [truth_row(icao="KAUS", primary_bucket=85, truth_bucket=90, bucket_error=-5)]})
    write_json(decision, {"rows": [{"icao": "KAUS", "local_date": "2026-06-01", "primary_bucket": 85, "consensus_bucket": 90}]})

    first = consensus.build_payload(
        truth_audit_json=truth,
        decision_json=decision,
        consensus_journal_jsonl=journal,
        generated_at_utc="2026-06-08T09:00:00+00:00",
    )
    second = consensus.build_payload(
        truth_audit_json=truth,
        decision_json=decision,
        consensus_journal_jsonl=journal,
        generated_at_utc="2026-06-08T09:00:00+00:00",
    )

    assert first["summary"]["new_snapshots_appended"] == 1
    assert second["summary"]["new_snapshots_appended"] == 0
    assert second["summary"]["journal_rows"] == 1
