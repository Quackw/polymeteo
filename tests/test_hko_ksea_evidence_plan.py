from __future__ import annotations

from scripts import build_hko_ksea_evidence_plan as plan


def test_evidence_gap_needs_more_when_no_and_avoid_samples_are_small() -> None:
    assert plan.evidence_gap(no_candidates=2, avoid_total=0) == "needs_more_closed_outcomes"


def test_evidence_gap_accepts_no_or_avoid_sample_floor() -> None:
    assert plan.evidence_gap(no_candidates=3, avoid_total=0) == "sample_floor_met"
    assert plan.evidence_gap(no_candidates=0, avoid_total=5) == "sample_floor_met"


def test_build_rows_computes_hko_ksea_needed_samples(monkeypatch) -> None:
    manual_rows = [
        {
            "icao": "HKO",
            "city": "Hong Kong",
            "manual_outcome": "keep_shadow_more_evidence",
            "forward_snapshot_days": "14",
            "no_record": "2/2",
            "avoid_record": "0/0",
            "active_window_present": "true",
            "source_false_upside_risk": "false",
        },
        {
            "icao": "KSEA",
            "city": "Seattle",
            "manual_outcome": "keep_shadow_more_evidence",
            "forward_snapshot_days": "14",
            "no_record": "3/3",
            "avoid_record": "0/0",
            "active_window_present": "true",
            "source_false_upside_risk": "false",
        },
    ]

    monkeypatch.setattr(plan, "read_csv", lambda path: manual_rows if path == plan.MANUAL_REVIEW_CSV else [])

    rows = {row["icao"]: row for row in plan.build_rows()}

    assert rows["HKO"]["needed_no_candidates"] == 1
    assert rows["HKO"]["evidence_gap"] == "needs_more_closed_outcomes"
    assert rows["KSEA"]["needed_no_candidates"] == 0
    assert rows["KSEA"]["evidence_gap"] == "sample_floor_met"
