"""Synthetic source passports test causal joins, never historical fills."""
from copy import deepcopy
import hashlib
import json

import pytest

from test_exact_boundary_calibration_receipt_v2 import RAW
from work.adapt_exact_boundary_atomic_v2 import adapt_candidate
from work.exact_boundary_candidate_v2 import evaluate_entry


def passports():
    ladder = [dict(side='YES', token_id=token, bucket_label=token,
                   bucket_interval_c=interval, capture_generation_id='forecast-g1',
                   event_slug='test-day', market_slug='test-day-'+token, condition_id='condition-'+token,
                   captured_at_utc='2026-09-07T11:59:50Z',
                   book_hash='book-'+token, order_min_size=5, present=True, fetch_status='ok', asks_top=[dict(price=.2, size=100)])
              for token, interval in [('lower', dict(low=None, high=22.5)),
                                      ('next', dict(low=22.5, high=23.5)),
                                      ('upper', dict(low=23.5, high=None))]]
    event = dict(icao='TEST', local_date='2026-09-07', capture_generation_id='forecast-g1',
        event_slug='test-day', weather=dict(market_station='TEST', settlement_station='TEST',
            wu_intraday_settlement_station_observation=dict(status='PROVEN', new_money_authorized=False,
                paper_only=True, decision_influence=False, positive_yes_proof_candidate=True,
                settlement_source_identity_status='PROVEN', payload_quality_status='PROVEN', collector_code_identity_status='PROVEN',
                local_date='2026-09-07', capture_generation_id='forecast-g1', artifact_rejection_reasons=[])),
        model=dict(calibration_source_sha256=hashlib.sha256(RAW).hexdigest(),
            calibration_method='run_matched_all_time', calibration_sample_size=1,
            calibration_compatibility=dict(status='PROVEN', forecast_run_signature='r1', calibration_run_signature='r1')),
        probability_surface=dict(conditioning='final_tmax_at_or_above_observed_running_max', status='available',
            interval_topology='complete', conditioning_floor_c=22,
            rows=[dict(bucket_label=q['bucket_label'], interval_c=q['bucket_interval_c'], probability=p)
                  for q, p in zip(ladder, [.2, .5, .3])]),
        market_ladder=ladder, ladder_roles=dict(higher_step_1_yes=deepcopy(ladder[1])))
    forecast = dict(schema_version='atomic_probability_passport_v1', capture_generation_id='forecast-g1',
        probability_formula_version='market_interval_exact_run_calibrated_normal_v3',
        generated_at_utc='2026-09-07T12:00:00Z', events=[event])
    books = deepcopy(forecast)
    books['capture_generation_id'] = books['events'][0]['capture_generation_id'] = 'book-g2'
    for q in books['events'][0]['market_ladder']:
        q.update(capture_generation_id='book-g2', captured_at_utc='2026-09-07T12:00:20Z')
    return forecast, books


def adapt(forecast, books):
    return adapt_candidate(json.dumps(forecast).encode(), json.dumps(books).encode(), RAW,
        station='TEST', market_date='2026-09-07', forecast_received_at_utc='2026-09-07T12:00:10Z',
        book_received_at_utc='2026-09-07T12:00:30Z')


def test_later_book_keeps_forecast_lineage_and_evaluates_final_edge():
    result = adapt(*passports())
    assert result['reasons'] == []
    event = result['event']
    assert event['candidate']['capture_generation_id'] == 'forecast-g1'
    assert event['candidate']['book_capture_generation_id'] == 'book-g2'
    entry = evaluate_entry(event['probability_receipt'], event['candidate'], decision_at_utc='2026-09-07T12:00:30Z')
    assert entry['status'] == 'ELIGIBLE_PAPER_CANDIDATE'
    assert entry['final_probability'] == .5


@pytest.mark.parametrize('damage', ['old_book', 'authority', 'generation', 'interval', 'floor', 'missing_floor',
                                    'duplicate_token', 'event', 'calibration', 'malformed'])
def test_unsafe_source_join_cannot_emit_candidate(damage):
    f, b = passports()
    e, later = f['events'][0], b['events'][0]
    if damage == 'old_book': b = deepcopy(f)
    if damage == 'authority': e['weather']['wu_intraday_settlement_station_observation']['status'] = 'NO_EVIDENCE'
    if damage == 'generation': later['capture_generation_id'] = 'wrong'
    if damage == 'interval': later['market_ladder'][1]['bucket_interval_c']['high'] = 24.5
    if damage == 'floor': later['probability_surface']['conditioning_floor_c'] = 23
    if damage == 'missing_floor':
        del e['probability_surface']['conditioning_floor_c']
        del later['probability_surface']['conditioning_floor_c']
    if damage == 'duplicate_token': later['market_ladder'].append(deepcopy(later['market_ladder'][1]))
    if damage == 'event': later['event_slug'] = 'other-day'
    if damage == 'calibration': e['model']['calibration_source_sha256'] = '0'*64
    if damage == 'malformed': f['events'] = [None]
    result = adapt(f, b)
    assert result['event'] is None
    assert result['status'] == 'OBSERVATION_ONLY'


def test_live_money_flag_is_not_required_and_must_remain_disabled():
    f, b = passports()
    assert adapt(f, b)['event'] is not None
    f['events'][0]['weather']['wu_intraday_settlement_station_observation']['new_money_authorized'] = True
    assert adapt(f, b)['event'] is None
