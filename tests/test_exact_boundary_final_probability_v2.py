from copy import deepcopy

import pytest

from core.exact_boundary_final_probability_v2 import FINAL_TARGET, evaluate_probability


def inputs():
    candidate = dict(station='SAEZ', local_date='2026-09-07', capture_generation_id='g1',
                     run_signature='run1', token_id='yes11', interval_c={'low': 10.5, 'high': 11.5},
                     quote_captured_at_utc='2026-09-07T14:00:20Z')
    receipt = {k: candidate[k] for k in ('station', 'local_date', 'capture_generation_id', 'run_signature')}
    receipt.update(prediction_target=FINAL_TARGET, settlement_identity_status='PROVEN',
                   source_sha256='a'*64, available_at_utc='2026-09-07T14:00:10Z', computed_at_utc='2026-09-07T14:00:00Z',
                   calibration=dict(status='PROVEN', prediction_target=FINAL_TARGET, run_signature='run1',
                                    source_sha256='b'*64, training_cutoff_utc='2026-09-06T00:00:00Z'),
                   rows=[dict(token_id='lower', interval_c={'low': None, 'high': 10.5}, probability=.2),
                         dict(token_id='yes11', interval_c={'low': 10.5, 'high': 11.5}, probability=.1),
                         dict(token_id='higher', interval_c={'low': 11.5, 'high': None}, probability=.7)])
    return receipt, candidate


def evaluate(r, c):
    return evaluate_probability(r, c, decision_at_utc='2026-09-07T14:00:30Z')


def test_high_crossing_probability_cannot_replace_low_final_probability():
    r, c = inputs(); r['crossing_probability'] = .99
    assert evaluate(r, c)['final_probability'] == .1
    r['prediction_target'] = 'REACH_NEXT_BOUNDARY'
    assert evaluate(r, c)['final_probability'] is None


@pytest.mark.parametrize('key,value', [('station', 'KSFO'), ('local_date', '2026-09-08'),
                                     ('capture_generation_id', 'g2'), ('run_signature', 'run2'),
                                     ('token_id', 'different'), ('interval_c', {'low': 10.5, 'high': 12.5})])
def test_candidate_identity_must_match(key, value):
    r, c = inputs(); c[key] = value
    assert evaluate(r, c)['final_probability'] is None


@pytest.mark.parametrize('field,value', [('available_at_utc', '2026-09-07T14:00:25Z'),
                                       ('computed_at_utc', '2026-09-07T14:00:40Z'),
                                       ('computed_at_utc', '2026-09-07T13:00:00Z'),
                                       ('available_at_utc', '2026-09-07T13:00:00Z')])
def test_future_or_stale_probability_is_not_backdated_into_book(field, value):
    r, c = inputs(); r[field] = value
    assert evaluate(r, c)['final_probability'] is None


def test_crossing_calibration_does_not_certify_final_probability():
    r, c = inputs(); r['calibration']['prediction_target'] = 'REACH_NEXT_BOUNDARY'
    assert evaluate(r, c)['final_probability'] is None


@pytest.mark.parametrize('damage', ['gap', 'mass', 'nan', 'duplicate', 'missing_tail'])
def test_invalid_distribution_is_rejected(damage):
    r, c = inputs()
    if damage == 'gap': r['rows'][0]['interval_c']['high'] = 10
    if damage == 'mass': r['rows'][1]['probability'] = .9
    if damage == 'nan': r['rows'][1]['probability'] = float('nan')
    if damage == 'duplicate': r['rows'].append(deepcopy(r['rows'][0]))
    if damage == 'missing_tail': r['rows'].pop()
    assert evaluate(r, c)['final_probability'] is None
