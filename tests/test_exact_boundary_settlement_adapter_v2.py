import json

import pytest

from test_exact_boundary_cohort_v2 import entered
from work import exact_boundary_source_archive_v2 as archive
from work.exact_boundary_settlement_adapter_v2 import adapt_official_settlement
from work.exact_boundary_cohort_v2 import apply_event, report


def fixture(tmp_path, monkeypatch, damage=None):
    state, _ = entered()
    position = state['positions']['SAEZ|2026-09-07']
    position['entry'].update(event_slug='event-day', market_slug='market-11', condition_id='condition-11')
    market = dict(slug='market-11', conditionId='condition-11', closed=True, umaResolutionStatus='resolved',
        closedTime='2026-09-08T08:00:00Z', clobTokenIds=json.dumps(['no11', 'yes11']),
        outcomes=json.dumps(['No', 'Yes']), outcomePrices=json.dumps(['1', '0']))
    payload = [dict(slug='event-day', markets=[market])]
    if damage == 'open': market['closed'] = False
    if damage == 'unconfirmed': market['umaResolutionStatus'] = 'proposed'
    if damage == 'condition': market['conditionId'] = 'other'
    if damage == 'event': payload[0]['slug'] = 'other'
    if damage == 'token': market['clobTokenIds'] = ['no11', 'other']
    if damage == 'wrong_side': market['outcomes'] = ['Yes', 'No']
    if damage == 'duplicate': payload[0]['markets'].append(dict(market))
    if damage == 'no_time': del market['closedTime']
    if damage == 'future': market['closedTime'] = '2026-09-09T08:00:00Z'
    if damage == 'pre_entry': market['closedTime'] = '2026-09-07T08:00:00Z'
    if damage == 'incomplete_payout': market['outcomePrices'] = ['1', '1']
    if damage == 'bool_payout': market['outcomePrices'] = [True, False]
    if damage == 'cache': payload = {'event-day': dict(resolution_status='resolved', token_settlements={'yes11':0})}
    source = tmp_path / 'gamma.json'; source.write_text(json.dumps(payload))
    monkeypatch.setattr(archive, 'utc_now', lambda: '2026-09-08T08:00:01Z')
    store = tmp_path / 'archive'; receipt = archive.capture_file(source, store)
    result = adapt_official_settlement(store, receipt['source_sha256'], opportunity_id='SAEZ|2026-09-07', position=position)
    return state, result


def test_raw_official_exact_token_loss_closes_all_unhit_tp(tmp_path, monkeypatch):
    state, result = fixture(tmp_path, monkeypatch)
    assert result['status'] == 'OFFICIAL_EVENT_READY'
    assert result['event']['payout'] == 0
    state = apply_event(state, result['event'], now_utc='2026-09-08T08:00:02Z')
    assert report(state)['independent_official_closed_station_days'] == 1
    assert all(l['known_pnl_usd'] < 0 for l in report(state)['lanes'].values())


@pytest.mark.parametrize('damage', ['open', 'unconfirmed', 'condition', 'event', 'token', 'wrong_side',
    'duplicate', 'no_time', 'future', 'pre_entry', 'incomplete_payout', 'bool_payout', 'cache'])
def test_ambiguous_or_unresolved_primary_response_cannot_settle(tmp_path, monkeypatch, damage):
    _, result = fixture(tmp_path, monkeypatch, damage)
    assert result['event'] is None
    assert result['status'] == 'OBSERVATION_ONLY'
