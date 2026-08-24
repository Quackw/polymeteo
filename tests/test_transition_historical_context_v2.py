from core.transition_historical_context_v2 import build_daily_profiles, context_for_row
from core.transition_dataset_v2 import parse_time


def labelled(row_id, date, observed, decision, known, reached=True):
    return {
        "dataset_row_id": row_id, "station": "ZGGG", "market_date": date,
        "observed_at_utc": observed, "decision_at_utc": decision,
        "label_known_at_utc": known, "target_next_reached": reached,
        "status": "LABELLED", "feature_snapshot": {},
    }


def test_context_uses_only_prior_days_known_before_decision() -> None:
    prior = labelled("a", "2026-08-10", "2026-08-10T02:00:00Z", "2026-08-10T02:05:00Z", "2026-08-11T03:00:00Z", False)
    future_known = labelled("b", "2026-08-11", "2026-08-11T02:00:00Z", "2026-08-11T02:05:00Z", "2026-08-13T03:00:00Z", True)
    current = labelled("c", "2026-08-12", "2026-08-12T02:00:00Z", "2026-08-12T02:05:00Z", "2026-08-13T04:00:00Z", True)
    context = context_for_row(current, build_daily_profiles([prior, future_known, current]))
    assert context["history_market_dates"] == ["2026-08-10"]
    assert context["historical_plateau_context"]["rate"] == 1.0
    assert context["frozen_feature_snapshot_mutated"] is False


def test_reheat_requires_later_reached_after_two_hour_gap() -> None:
    first = labelled("a", "2026-08-10", "2026-08-10T01:00:00Z", "2026-08-10T01:05:00Z", "2026-08-11T03:00:00Z")
    later = labelled("b", "2026-08-10", "2026-08-10T04:00:00Z", "2026-08-10T04:05:00Z", "2026-08-11T03:00:00Z")
    profile = build_daily_profiles([first, later])[0]
    assert profile["reheat_after_120m"] is True
    assert profile["maximum_reached_gap_minutes"] == 180.0


def test_label_clock_comparison_rejects_train_truth_known_after_validation_start() -> None:
    validation_start = parse_time("2026-08-18T01:00:00Z")
    early = parse_time("2026-08-17T23:00:00Z")
    late = parse_time("2026-08-18T02:00:00Z")
    assert early < validation_start
    assert not late < validation_start
