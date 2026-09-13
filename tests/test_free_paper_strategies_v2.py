from copy import deepcopy
from datetime import timedelta
import json
from pathlib import Path

import pytest

from core.free_market_model_v2 import utc
from core.free_paper_strategies_v2 import closeout, fee_upper, fill_leg, select, source_role
from work.run_free_paper_strategies_v2 import initialize, portfolio, read_cases, save_case

ROOT = Path(__file__).resolve().parents[1]
NOW = utc('2026-09-08T12:00:00Z')


def sample():
    policy = json.loads((ROOT/'config/free_paper_strategies_v2.json').read_text())
    event = dict(station='LTAC',local_date='2026-09-08',timezone='Europe/Istanbul',
        event_slug='highest-temperature-in-ankara-on-september-8-2026',capture_generation_id='g1',
        contract_context=dict(market_unit='C'),status='forecast_probability_available',contracts=[])
    gamma = dict(slug=event['event_slug'],eventDate=event['local_date'],
        active=True,closed=False,archived=False,
        resolutionSource='https://www.weather.gov/wrh/timeseries?site=ltac',
        description='NOAA maximum; WU Daily Observations is only the fallback.',markets=[])
    for n,(low,high,prob,old,ask) in enumerate([(None,10.5,.03,.03,.01),(10.5,11.5,.65,.25,.25),(11.5,12.5,.30,.70,.1),(12.5,None,.02,.02,.01)]):
        token=str(100+n);condition='0x'+str(n)*64;slug=event['event_slug']+'-'+str(n)
        quote=dict(market_slug=slug,received_at_utc=NOW.isoformat(),capture_generation_id='g1',fetch_status='ok',
            asks_top=[dict(price=ask,size=20)],best_ask=ask,best_bid=ask-.001)
        event['contracts'].append(dict(side='YES',token_id=token,condition_id=condition,interval_c=dict(low=low,high=high),
            bucket_label=str(n),quote=quote,probabilities=dict(full=prob),baseline_probability=old))
        gamma['markets'].append(dict(conditionId=condition,slug=slug,clobTokenIds=[token,token+'0'],outcomes=['Yes','No'],
            active=True,closed=False,archived=False,acceptingOrders=True,enableOrderBook=True,
            description='Maximum recorded by NOAA at LTAC.',question='Will the maximum be this interval?',
            feesEnabled=True,feeSchedule=dict(rate=.05,exponent=1,takerOnly=True),orderMinSize=5,orderPriceMinTickSize=.01))
    return event,gamma,policy


def inputs(leg,when=NOW+timedelta(seconds=3)):
    info=dict(c=leg['condition_id'],ao=True,t=[dict(t=leg['token_id'],o='Yes')],mos=5,mts=.01,fd=dict(r=.05,e=1,to=True),mbf=1000,tbf=1000)
    price=.25 if leg['token_id']=='101' else .1
    book=dict(asset_id=leg['token_id'],market=leg['condition_id'],min_order_size=5,tick_size=.01,
        timestamp=str(int(when.timestamp()*1000)),asks=[dict(price=price,size=20)],bids=[dict(price=price-.01,size=20)],hash='opaque')
    receipt=dict(request_started_at_utc=when.isoformat(),received_at_utc=(when+timedelta(milliseconds=100)).isoformat(),sha256='a'*64)
    return info,book,[deepcopy(receipt),deepcopy(receipt)]


def test_source_and_distribution_contract_before_selection():
    event,gamma,p=sample()
    assert source_role(gamma,event)['primary_source_family']=='noaa_wrh_primary'
    assert not source_role(gamma,event)['observation_floor_applied']
    gamma['resolutionSource']='https://www.weather.gov/wrh/timeseries?site=ksea'
    with pytest.raises(ValueError,match='station_mismatch'):select(event,gamma,'free_v2','exact_yes',NOW,p)
    event,gamma,p=sample();event['contracts'][1]['baseline_probability']=.9
    with pytest.raises(ValueError,match='probability_distribution'):select(event,gamma,'current_model','adjacent_basket',NOW,p)


def test_models_choose_their_own_exact_but_identical_execution_constraints():
    event,gamma,p=sample()
    free=select(event,gamma,'free_v2','exact_yes',NOW,p);current=select(event,gamma,'current_model','exact_yes',NOW,p)
    assert free['legs'][0]['token_id']=='101' and current['legs'][0]['token_id']=='102'
    basket=select(event,gamma,'free_v2','adjacent_basket',NOW,p)
    assert [l['token_id'] for l in basket['legs']]==['101','102']
    assert all(l['requested_shares']==5 for l in basket['legs']) and basket['reservation_usd']<=5
    assert free['economic_eligible'] is False


@pytest.mark.parametrize('failure',['pre_decision','wrong_asset','fee_change','min_change','thin_book','price_moved','future_book','closed'])
def test_failed_leg_never_becomes_a_fill(failure):
    event,gamma,p=sample();intent=select(event,gamma,'free_v2','exact_yes',NOW,p);leg=intent['legs'][0]
    info,book,receipts=inputs(leg)
    if failure=='pre_decision':receipts[0]['request_started_at_utc']=NOW.isoformat()
    if failure=='wrong_asset':book['asset_id']='wrong'
    if failure=='fee_change':info['fd']['r']=.07
    if failure=='min_change':book['min_order_size']=info['mos']=10
    if failure=='thin_book':book['asks'][0]['size']=9
    if failure=='price_moved':book['asks'][0]['price']=.5
    if failure=='future_book':book['timestamp']=str(int((NOW+timedelta(hours=1)).timestamp()*1000))
    if failure=='closed':info['ao']=False
    fill=fill_leg(intent,leg,info,book,receipts,p)
    assert fill['status']=='UNFILLED' and fill['cost_usd']==0 and fill['shares']==0 and not fill['actual_fill']
    assert fill['receipts']==receipts


def test_partial_basket_retains_loss_and_two_fee_conventions():
    event,gamma,p=sample();intent=select(event,gamma,'free_v2','adjacent_basket',NOW,p)
    first,second=intent['legs'];info,book,receipts=inputs(first);book['asks']=[]
    missed=fill_leg(intent,first,info,book,receipts,p)
    info,book,receipts=inputs(second);filled=fill_leg(intent,second,info,book,receipts,p)
    assert missed['shares']==0 and filled['shares']==5
    assert filled['cost_usd']==pytest.approx(.5) and filled['fee_upper_usd']==pytest.approx(.0225)
    position=dict(intent,status='PARTIAL_BASKET',fills=[missed,filled],attempt_completed_at_utc=(NOW+timedelta(seconds=4)).isoformat())
    for m in gamma['markets']:m.update(closed=True,umaResolutionStatus='resolved',closedTime='2026-09-09T01:00:00Z',outcomePrices=[0,1])
    result=closeout(position,gamma,'2026-09-09T02:00:00Z')
    assert result['cash_fee_pnl_usd']==pytest.approx(-.5225)
    assert result['share_fee_pnl_usd']==pytest.approx(-.5)
    assert result['lower_fee_scenario_pnl_usd']==pytest.approx(-.5225)
    gamma['markets'][2]['outcomePrices']=[1,0]
    result=closeout(position,gamma,'2026-09-09T02:00:00Z')
    assert result['cash_fee_pnl_usd']==pytest.approx(4.4775)
    assert result['share_fee_pnl_usd']==pytest.approx(4.275)
    assert result['lower_fee_scenario_pnl_usd']==pytest.approx(4.275)


def test_ambiguous_or_early_outcome_never_closes_position():
    event,gamma,p=sample();intent=select(event,gamma,'free_v2','exact_yes',NOW,p);leg=intent['legs'][0]
    fill=fill_leg(intent,leg,*inputs(leg),p)
    position=dict(intent,fills=[fill],attempt_completed_at_utc=(NOW+timedelta(seconds=4)).isoformat())
    with pytest.raises(ValueError,match='pending'):closeout(position,gamma,'2026-09-09T02:00:00Z')
    gamma['markets'][1].update(closed=True,umaResolutionStatus='resolved',outcomePrices=[1,0],closedTime=NOW.isoformat())
    with pytest.raises(ValueError,match='time_mismatch'):closeout(position,gamma,'2026-09-09T02:00:00Z')


def test_paper_journal_identity_and_reserved_cash(tmp_path):
    import sqlite3
    event,gamma,p=sample();intent=select(event,gamma,'free_v2','exact_yes',NOW,p);leg=intent['legs'][0]
    fill=fill_leg(intent,leg,*inputs(leg),p)
    position=dict(intent,id='one',status='OPEN_PAPER',fills=[fill])
    with sqlite3.connect(tmp_path/'paper.sqlite') as db:
        initialize(db,'a',p);save_case(db,position);save_case(db,position)
        rows=read_cases(db);assert len(rows)==1
        ledger=portfolio(rows,p)['free_v2/exact_yes']
        assert ledger['reserved_usd']==pytest.approx(1.29688)
        assert ledger['lower_fee_scenario_closed_pnl_usd']==0
        assert ledger['paper_cash_available_usd']==pytest.approx(998.70312)
        with pytest.raises(ValueError,match='identity_changed'):initialize(db,'b',p)
    assert fee_upper(100,.5,.05)==1.25


def hko_sample():
    event,gamma,p=sample();event['station']='HKO';event['timezone']='Asia/Hong_Kong'
    event['event_slug']=gamma['slug']='highest-temperature-in-hong-kong-on-september-8-2026'
    gamma['resolutionSource']=None
    gamma['description']=("This market will resolve to the temperature range that contains the highest temperature "
        "recorded by the Hong Kong Observatory in degrees Celsius on 8 Sep '26.\n\n"
        'The resolution source for this market will be information from the Hong Kong Observatory, specifically the '
        '"Absolute Daily Max (deg. C)" the specified date once information is finalized in the relevant "Daily Extract", '
        'available here: https://www.weather.gov.hk/en/cis/climat.htm')
    for m in gamma['markets']:m['description']=gamma['description']
    return event,gamma,p


def test_hko_description_is_primary_and_full_rule_is_frozen():
    event,gamma,p=hko_sample();chosen=select(event,gamma,'free_v2','exact_yes',NOW,p)
    assert chosen['status']=='INTENT_FROZEN'
    role=chosen['source_role']
    assert role['primary_source_family']=='hko_primary'
    assert role['primary_source_location']=='description_daily_extract_v1'
    assert role['full_event_rule']==gamma['description']
    assert len(role['full_event_rule_sha256'])==64


@pytest.mark.parametrize('failure',['wrong_date','airport','wrong_url','two_urls','wrong_station','wrong_field','conflicting_source','market_conflict'])
def test_hko_does_not_promote_ambiguous_rules(failure):
    event,gamma,p=hko_sample()
    if failure=='wrong_date':gamma['description']=gamma['description'].replace("8 Sep '26","9 Sep '26")
    if failure=='airport':gamma['description']+=' Observations at VHHH airport.'
    if failure=='wrong_url':gamma['description']=gamma['description'].replace('weather.gov.hk','weather.gov.hk.example.com')
    if failure=='two_urls':gamma['description']+=' https://www.wunderground.com/history/daily/hk/hong-kong/VHHH'
    if failure=='wrong_station':event['station']='VHHH'
    if failure=='wrong_field':gamma['description']=gamma['description'].replace('Absolute Daily Max','Mean Daily Temperature')
    if failure=='conflicting_source':gamma['resolutionSource']='https://www.weather.gov/wrh/timeseries?site=VHHH'
    if failure=='market_conflict':gamma['markets'][1]['description']+=' Extra conflicting resolution text.'
    with pytest.raises(ValueError):select(event,gamma,'free_v2','exact_yes',NOW,p)


def wider_sample(unit='F'):
    event,gamma,p=sample();event['contract_context']['market_unit']=unit
    for c,lo,hi in zip(event['contracts'],[None,10,10+10/9,13],[10,10+10/9,13,None]):
        c['interval_c']=dict(low=lo,high=hi)
    return event,gamma,p


def test_two_degree_f_and_unequal_adjacent_widths_are_real_market_intervals():
    event,gamma,p=wider_sample()
    exact=select(event,gamma,'free_v2','exact_yes',NOW,p)
    basket=select(event,gamma,'free_v2','adjacent_basket',NOW,p)
    assert exact['status']=='INTENT_FROZEN' and exact['legs'][0]['interval_c']==event['contracts'][1]['interval_c']
    assert basket['status']=='INTENT_FROZEN' and len(basket['legs'])==2
    assert all(l['interval_c']['low'] is not None and l['interval_c']['high'] is not None for l in basket['legs'])


@pytest.mark.parametrize('failure',['gap','overlap','missing_tail','duplicate_token','duplicate_condition','duplicate_gamma','wrong_tail_token','zero_width'])
def test_bad_whole_ladder_blocks_selection_even_if_best_bucket_looks_fine(failure):
    event,gamma,p=wider_sample()
    if failure=='gap':event['contracts'][2]['interval_c']['low']+=.1
    if failure=='overlap':event['contracts'][2]['interval_c']['low']-=.1
    if failure=='missing_tail':event['contracts'][0]['interval_c']['low']=0
    if failure=='duplicate_token':event['contracts'][0]['token_id']=event['contracts'][1]['token_id']
    if failure=='duplicate_condition':event['contracts'][0]['condition_id']=event['contracts'][1]['condition_id']
    if failure=='duplicate_gamma':gamma['markets'].append(deepcopy(gamma['markets'][0]))
    if failure=='wrong_tail_token':gamma['markets'][0]['clobTokenIds'][0]='wrong'
    if failure=='zero_width':event['contracts'][2]['interval_c']['high']=event['contracts'][2]['interval_c']['low']
    with pytest.raises(ValueError):select(event,gamma,'free_v2','exact_yes',NOW,p)


def test_old_book_remains_unfilled_despite_fresh_http_receipt():
    event,gamma,p=sample();intent=select(event,gamma,'free_v2','exact_yes',NOW,p);leg=intent['legs'][0]
    info,book,receipts=inputs(leg)
    book['timestamp']=str(int((NOW-timedelta(hours=1)).timestamp()*1000))
    filled=fill_leg(intent,leg,info,book,receipts,p)
    assert filled['status']=='UNFILLED' and filled['reason']=='book_server_time_stale_or_future'
