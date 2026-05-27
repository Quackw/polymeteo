from __future__ import annotations

from scripts.build_city_manual_promotion_review import false_upside_risk, manual_outcome_for


def test_manual_review_keeps_shadow_when_source_warns_false_upside() -> None:
    outcome, risks, next_action = manual_outcome_for(
        {"decision": "PROMOTION_REVIEW", "no_candidates": 4, "no_wins": 3, "no_losses": 0},
        {"note": "verified history warns about closeout false upside"},
        active_window_present=True,
    )

    assert false_upside_risk({"note": "verified history warns about closeout false upside"}) is True
    assert outcome == "keep_shadow_source_risk"
    assert "false upside" in risks
    assert "shadow-only" in next_action


def test_false_upside_risk_reads_quality_note_and_rate() -> None:
    assert false_upside_risk({"quality_note": "verified history warns about closeout false upside"}) is True
    assert false_upside_risk({"false_upside_after_closeout_rate": "0.50"}) is True


def test_manual_review_allows_operator_review_only_when_clean() -> None:
    outcome, risks, next_action = manual_outcome_for(
        {"decision": "PROMOTION_REVIEW", "no_candidates": 3, "no_wins": 3, "no_losses": 0},
        {"note": "verified source history available"},
        active_window_present=True,
    )

    assert outcome == "ready_for_operator_micro_live_review"
    assert "clean enough" in risks
    assert "no automatic gate change" in next_action


def test_manual_review_keeps_shadow_for_small_sample() -> None:
    outcome, risks, _next_action = manual_outcome_for(
        {"decision": "PROMOTION_REVIEW", "no_candidates": 2, "no_wins": 2, "no_losses": 0, "avoid_total": 0},
        {"note": "verified source history available"},
        active_window_present=True,
    )

    assert outcome == "keep_shadow_more_evidence"
    assert "sample is still small" in risks
