from work.score_remaining_closed_tokens_v1 import score


def test_mismatched_receipt_cannot_become_a_label():
    p = dict(event_slug='e', token_id='t', condition_id='c',
             settlement_receipt=dict(status='VERIFIED_FINAL', event_slug='e',
                                     token_id='other', condition_id='c', token_payout=0))
    e = dict(event_slug='e', market_ladder=[dict(token_id='t')],
             final_bucket_probabilities=dict(rows=[]))
    r = score(dict(generations=[dict(at='2026-09-12T12:00:00Z',
                                    events=[dict(event=e)])]), dict(positions=[p]))
    assert r['rows'] == []
    assert r['exclusions'] == {'NO_SETTLED_TOKEN_LABEL': 1}
    assert not r['calibration_validated']


def test_empty_sample_is_not_a_successful_calibration():
    r = score(dict(generations=[]), dict(positions=[]))
    assert r['status'] == 'DIAGNOSTIC_ONLY'
    assert not r['decision_influence']
    assert not r['calibration_validated']
    assert r['independent_dates'] == []
