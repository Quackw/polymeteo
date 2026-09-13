import pytest

from work.exact_boundary_candidate_v2 import evaluate_entry
from test_exact_boundary_final_probability_v2 import inputs


def fixture():
    r, c = inputs()
    c.update(selected_role='higher_step_1_yes', side='YES', crossing_probability=.99)
    c['quote'] = dict(book_hash='entry-book', order_min_size=5,
                      captured_at_utc=c['quote_captured_at_utc'],
                      asks_top=[dict(price=.2, size=100)])
    return r, c


def run(r, c):
    return evaluate_entry(r, c, decision_at_utc='2026-09-07T14:00:30Z')


def test_crossing_99_percent_final_10_percent_does_not_buy_at_20_cents():
    r, c = fixture()
    result = run(r, c)
    assert result['status'] == 'OBSERVATION_ONLY'
    assert result['final_edge'] < 0
    assert 'FINAL_MAXIMUM_EDGE_BELOW_FLOOR' in result['reasons']


def test_final_edge_drives_entry_with_fee_and_depth():
    r, c = fixture(); r['rows'][1]['probability'] = .5; r['rows'][2]['probability'] = .3
    result = run(r, c)
    assert result['status'] == 'ELIGIBLE_PAPER_CANDIDATE'
    assert .2 < result['all_in_price'] < .5
    assert sum(f['total_cost_usd'] for f in result['fills']) <= 5.000001
    assert result['shares'] >= 5


@pytest.mark.parametrize('change', ['minimum', 'depth', 'book_time', 'side'])
def test_execution_evidence_is_required(change):
    r, c = fixture(); r['rows'][1]['probability'] = .5; r['rows'][2]['probability'] = .3
    if change == 'minimum': del c['quote']['order_min_size']
    if change == 'depth': c['quote']['asks_top'][0]['size'] = 1
    if change == 'book_time': c['quote']['captured_at_utc'] = '2026-09-07T13:00:00Z'
    if change == 'side': c['side'] = 'NO'
    assert run(r, c)['status'] == 'OBSERVATION_ONLY'
