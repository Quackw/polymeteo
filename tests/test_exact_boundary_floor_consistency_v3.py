import copy
import json
from pathlib import Path

import pytest

from core.exact_boundary_floor_consistency_v3 import assess_floor

FIXTURE = json.loads((Path(__file__).parent / 'fixtures/exact_boundary_nzwn_floor_20260907.json').read_text())


def aligned():
    event = copy.deepcopy(FIXTURE['event'])
    event['weather']['source_observed_at_utc'] = '2026-09-07T10:00:00+00:00'
    event['weather']['running_daily_max_c'] = 10.0
    event['probability_surface']['conditioning_floor_c'] = 10.0
    return event


def check(event):
    return assess_floor(event, FIXTURE['entered_at_utc'])


def test_retained_nzwn_entry_rejects_previous_day_and_wrong_floor():
    result = check(FIXTURE['event'])
    assert result['status'] == 'INCONSISTENT'
    assert set(result['reasons']) == {'OPERATIONAL_SOURCE_WRONG_LOCAL_DAY', 'FLOOR_DIFFERS_FROM_APPROVED_INTRADAY'}
    assert result['observation_local_dates']['OPERATIONAL_SOURCE'] == '2026-09-06'
    assert result['conditioning_floor_c'] == 11
    assert result['approved_intraday_max_c'] == 10


def test_old_maximum_on_current_local_day_is_valid_even_on_previous_utc_day():
    result = check(aligned())
    assert result['status'] == 'CONSISTENT'
    assert result['observation_local_dates']['INTRADAY_MAX'] == '2026-09-07'
    assert result['entry_authorized'] is False
    assert result['probability_quality_proven'] is False


def test_future_observation_is_not_usable():
    event = aligned()
    event['weather']['source_observed_at_utc'] = '2026-09-07T11:00:00+00:00'
    assert 'OPERATIONAL_SOURCE_AFTER_DECISION' in check(event)['reasons']


@pytest.mark.parametrize('value', [None, '2026-09-07T10:00:00', 'broken'])
def test_unusable_source_clock_fails_closed(value):
    event = aligned()
    event['weather']['source_observed_at_utc'] = value
    assert 'OPERATIONAL_SOURCE_TIME_MISSING_OR_INVALID' in check(event)['reasons']


def test_native_fahrenheit_converts_before_comparison():
    event = aligned()
    proof = event['weather']['wu_intraday_settlement_station_observation']
    proof.update(native_unit='F', station_day_max_native=50)
    assert check(event)['status'] == 'CONSISTENT'
    proof['station_day_max_native'] = 51
    assert 'FLOOR_DIFFERS_FROM_APPROVED_INTRADAY' in check(event)['reasons']


@pytest.mark.parametrize('value', [None, float('nan'), float('inf'), True])
def test_nonphysical_floor_rejected(value):
    event = aligned()
    event['probability_surface']['conditioning_floor_c'] = value
    assert 'CONDITIONING_FLOOR_INVALID' in check(event)['reasons']


def test_different_station_cannot_prove_floor():
    event = aligned()
    event['weather']['wu_intraday_settlement_station_observation']['station'] = 'OTHER'
    assert 'STATION_OR_MARKET_DAY_MISMATCH' in check(event)['reasons']


def test_exact_match_label_cannot_authorize_wu_for_noaa_primary():
    from core.exact_boundary_floor_consistency_v3 import assess_entry_basis
    result = assess_entry_basis(aligned(), FIXTURE['book_row'], FIXTURE['entered_at_utc'])
    assert result['reasons'] == ['PRIMARY_SOURCE_NOT_WU_FALLBACK_UNPROVEN']
    assert not result['entry_authorized']


def test_matching_wu_family_still_does_not_prove_probability():
    from core.exact_boundary_floor_consistency_v3 import assess_entry_basis
    row = copy.deepcopy(FIXTURE['book_row'])
    row['event_source_contract']['polymarket_resolution_family'] = 'WU'
    result = assess_entry_basis(aligned(), row, FIXTURE['entered_at_utc'])
    assert result['status'] == 'CONSISTENT'
    assert not result['entry_authorized']
    assert not result['probability_quality_proven']


def test_other_market_contract_cannot_be_reused():
    from core.exact_boundary_floor_consistency_v3 import assess_entry_basis
    row = copy.deepcopy(FIXTURE['book_row'])
    row['event_source_contract']['local_date'] = '2026-09-08'
    result = assess_entry_basis(aligned(), row, FIXTURE['entered_at_utc'])
    assert 'MARKET_SOURCE_CONTRACT_IDENTITY_MISMATCH' in result['reasons']


def test_future_contract_cannot_prove_entry():
    from core.exact_boundary_floor_consistency_v3 import assess_entry_basis
    row = copy.deepcopy(FIXTURE['book_row'])
    row['event_source_contract']['contract_fetched_at_utc'] = '2026-09-08T00:00:00Z'
    result = assess_entry_basis(aligned(), row, FIXTURE['entered_at_utc'])
    assert 'MARKET_SOURCE_CONTRACT_NONCAUSAL_OR_MISSING' in result['reasons']
