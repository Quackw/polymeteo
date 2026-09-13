"""The required 20-close gate must reject outlier-dependent apparent profit."""
from test_exact_boundary_candidate_v2 import fixture
from work.exact_boundary_cohort_v2 import initialize, apply_event, report


def cohort(count, *, only_outlier_wins=False):
    state = initialize(cohort_id='review-gate-synthetic', activated_at_utc='2026-09-07T14:00:00Z')
    for index in range(count):
        receipt, candidate = fixture()
        station = f'T{index:03d}'
        receipt['station'] = candidate['station'] = station
        receipt['rows'][1]['probability'] = .5; receipt['rows'][2]['probability'] = .3
        if only_outlier_wins and index == 0:
            candidate['quote']['asks_top'] = [dict(price=.01, size=10000)]
        state = apply_event(state, dict(event_id=f'entry-{index}', kind='candidate', candidate=candidate,
            probability_receipt=receipt), now_utc='2026-09-07T14:00:30Z')
    for index in range(count):
        station = f'T{index:03d}'
        event = dict(event_id=f'official-{index}', kind='settlement', opportunity_id=station+'|2026-09-07',
            station=station, local_date='2026-09-07', token_id='yes11', source_sha256='b'*64,
            received_at_utc='2026-09-08T08:00:01Z', status='RESOLVED',
            payout=int(not only_outlier_wins or index == 0), closed_at_utc='2026-09-08T08:00:00Z')
        state = apply_event(state, event, now_utc='2026-09-08T08:00:02Z')
    return state


def test_twenty_closes_with_one_large_winner_do_not_pass():
    summary = report(cohort(20, only_outlier_wins=True))
    assert summary['independent_official_closed_station_days'] == 20
    for lane in summary['lanes'].values():
        assert lane['known_pnl_usd'] > 0
        assert lane['pnl_without_largest_win_usd'] < 0
        assert lane['review_gate_passed'] is False


def test_nineteen_profitable_closes_are_insufficient():
    summary = report(cohort(19))
    assert summary['remaining_official_closes'] == 1
    assert all(not lane['review_gate_passed'] for lane in summary['lanes'].values())


def test_twenty_profitable_closes_pass_only_the_review_gate():
    summary = report(cohort(20))
    assert all(lane['review_gate_passed'] for lane in summary['lanes'].values())
    assert summary['profit_proven'] is False
