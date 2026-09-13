"""Synthetic paper scenarios. No fixture here proves executable profit."""
from copy import deepcopy
from datetime import timedelta
import gzip,json,sqlite3
from pathlib import Path
import pytest

from core.free_metar_paper_v1 import MODELS,quote_views,select,settlement
from core.free_paper_strategies_v2 import fill_leg,source_role
from core.native_outcome_score_v1 import resolved_event
from work.run_free_metar_paper_v1 import run,sha,encoded,signature,portfolios,stored,read_source
from work.run_free_metar_outcome_score_v1 import CODE as SCORE_CODE,initialize_hourly
from work.run_native_outcome_score_v1 import save_input,record_response
from work.replay_free_metar_paper_v1 import replay
from test_free_paper_strategies_v2 import sample,inputs,NOW

ROOT=Path(__file__).resolve().parents[1]
POLICY=json.loads((ROOT/'config/free_metar_paper_v1.json').read_bytes())
AT=(NOW+timedelta(seconds=1)).isoformat()


def forecast():
    view,gamma,_=sample();p=deepcopy(POLICY);when=(NOW-timedelta(minutes=5)).isoformat()
    for c in view['contracts']:c['quote']['received_at_utc']=(NOW-timedelta(seconds=1)).isoformat()
    r=dict(schema_version='free_metar_intraday_prediction_v1',id='synthetic-prediction',station=view['station'],local_date=view['local_date'],
        timezone=view['timezone'],event_slug=view['event_slug'],decision_at_utc=when,capture_generation_id='old-weather-generation',
        native_generated_at_utc=when,observation={'current_available_at_utc':when},primary_rule_receipt={'received_at_utc':when},
        contracts=[],distributions={name:{} for name in MODELS[:4]},source_role=source_role(gamma,view),native_full_day_status='unavailable',
        shadow_only=True,decision_influence=False,actual_orders_sent=False,economic_eligible=False,paid_api_used=False,outcome=None,
        model_identity=p['source_model_identity'])
    for c in view['contracts']:
        r['contracts'].append(dict(side='YES',token_id=c['token_id'],condition_id=c['condition_id'],market_slug=c['quote']['market_slug'],
            bucket_label=c['bucket_label'],interval_c=deepcopy(c['interval_c']),native_full_probability=c['probabilities']['full'],
            saved_current_probability=c['baseline_probability'],probabilities={m:c['probabilities']['full'] for m in MODELS[:4]}))
    row=dict(schema_version='free_metar_hourly_case_v1',id='synthetic-hourly-case',station=view['station'],local_date=view['local_date'],local_hour=14,
        cutoff_utc=when,prediction=r,identity=p['source_collection_identity'],model_identity=p['source_model_identity'],evaluation_mode='prospective_hourly_shadow')
    return row,view,gamma,p


def public(kind,key,body,at):
    raw=encoded(body);url={'event':'https://gamma-api.polymarket.com/events/slug/','info':'https://clob.polymarket.com/clob-markets/',
        'book':'https://clob.polymarket.com/book?token_id='}[kind]+key
    return dict(body_utf8=raw.decode(),receipt=dict(url=url,http_status=200,sha256=sha(raw),request_started_at_utc=at,received_at_utc=at))


def fixture(tmp_path):
    row,view,gamma,p=forecast();root=tmp_path/'root';(root/'config').mkdir(parents=True);data=tmp_path/'inputs';data.mkdir()
    (root/'config/free_metar_paper_v1.json').write_bytes(encoded(p));spraw=(ROOT/'config/free_metar_outcome_score_v1.json').read_bytes();sp=json.loads(spraw)
    code={name:sha((ROOT/name).read_bytes()) for name in SCORE_CODE};path=data/'source.sqlite'
    index=encoded(dict(station=row['station'],day=row['local_date'],hour=row['local_hour'],cutoff=row['cutoff_utc'])).decode()
    blob=gzip.compress(encoded(row),mtime=0);sig=signature(row['id'],row['local_date'],row['cutoff_utc'],index,blob)
    with sqlite3.connect(path) as db:
        initialize_hourly(db,p['source_score_identity'],sp,'prospective_hourly_score_collection',code)
        db.execute("UPDATE meta SET value=? WHERE key='epoch'",((NOW-timedelta(hours=1)).isoformat(),))
        db.execute("INSERT INTO meta VALUES('policy_sha256',?)",(sha(spraw),));save_input(db,spraw)
        db.execute('INSERT INTO cases VALUES(?,?,?,?,?,?,?,?,?)',(row['id'],row['prediction']['event_slug'],row['local_date'],row['cutoff_utc'],'EVENT_LADDER',index,blob,sig,AT))
    source_report=dict(status='OK',identity=p['source_score_identity'],generated_at_utc=NOW.isoformat())
    (data/'source_latest.json').write_bytes(encoded(source_report))
    event=dict(icao=view['station'],event_slug=view['event_slug'],local_date=view['local_date'],capture_generation_id='g1',market_unit='C',
        market_ladder=[dict(c['quote'],side='YES',condition_id=c['condition_id'],token_id=c['token_id'],bucket_label=c['bucket_label'],bucket_interval_c=c['interval_c']) for c in view['contracts']])
    passport=dict(capture_generation_id='g1',generated_at_utc=NOW.isoformat(),events=[event]);pr=encoded(passport)
    native=dict(model_identity=p['source_native_identity'],evaluation_mode='prospective_shadow',shadow_only=True,live_trading_allowed=False,decision_influence=False,
        capture_generation_id='g1',generated_at_utc=NOW.isoformat(),input_sha256=dict(passport=sha(pr)),events=[dict(view,status='unavailable',contracts=[])])
    (data/'native.json').write_bytes(encoded(native));(data/'passport.json').write_bytes(pr)
    responses={'event:'+view['event_slug']:public('event',view['event_slug'],gamma,AT)}
    for c in view['contracts']:
        leg=dict(condition_id=c['condition_id'],token_id=c['token_id'])
        info,book,_=inputs(leg,NOW+timedelta(seconds=4))
        for kind,key,body in [('info',c['condition_id'],info),('book',c['token_id'],book)]:responses[kind+':'+key]=public(kind,key,body,(NOW+timedelta(seconds=4)).isoformat())
    (data/'responses.json').write_bytes(encoded(responses))
    return root,data,tmp_path/'output',row,view,gamma,p


def test_probability_variants_use_same_quotes_and_keep_original_inputs():
    row,view,gamma,p=forecast();before=deepcopy((row,view,gamma))
    one=select(row,view,gamma,'decayed_current_bias','exact_yes',AT,p)
    old=select(row,view,gamma,'saved_current_model','exact_yes',AT,p)
    assert one['legs'][0]['token_id']=='101' and old['legs'][0]['token_id']=='102'
    assert one['capture_generation_id']==old['capture_generation_id']=='g1'
    assert one['forecast_generation_id']=='old-weather-generation'
    assert one['adapter']['native_full_day_status']=='unavailable'
    assert (row,view,gamma)==before


@pytest.mark.parametrize('failure',['stale_forecast','future_forecast','wrong_event','new_interval','new_token','rules_changed','mass','missing_baseline','source_changed','paused'])
def test_invalid_binding_never_becomes_an_intent(failure):
    row,view,gamma,p=forecast();model='noaa_only'
    if failure=='stale_forecast':row['prediction']['decision_at_utc']=(NOW-timedelta(hours=2)).isoformat()
    if failure=='future_forecast':row['prediction']['decision_at_utc']=(NOW+timedelta(hours=1)).isoformat()
    if failure=='wrong_event':view['event_slug']='wrong'
    if failure=='new_interval':view['contracts'][1]['interval_c']['low']+=.1
    if failure=='new_token':view['contracts'][1]['token_id']='999'
    if failure=='rules_changed':gamma['description']+=' rule change'
    if failure=='mass':row['prediction']['contracts'][1]['probabilities']['noaa_only']=.1
    if failure=='missing_baseline':row['prediction']['contracts'][0]['native_full_probability']=None;model='saved_native_full'
    if failure=='source_changed':gamma['resolutionSource']='https://www.wunderground.com/history/daily/tr/ankara/LTAC'
    if failure=='paused':row['prediction']['station']='ZSJN'
    with pytest.raises((ValueError,KeyError,TypeError)):select(row,view,gamma,model,'exact_yes',AT,p)


def test_new_paper_decisions_fills_and_original_source_are_immutable(tmp_path):
    root,data,out,row,view,gamma,p=fixture(tmp_path);before=(data/'source.sqlite').read_bytes()
    result=run(root,out,input_dir=data,as_of=AT)
    assert result['status']=='OK' and result['new_decisions']==12
    assert result['attempted_legs']==18 and result['simulated_filled_legs']==18
    assert all(v['open_positions']==1 for v in result['portfolios'].values())
    assert all(v['lower_fee_scenario_closed_pnl_usd']==0 for v in result['portfolios'].values())
    replayed=replay(out/'evidence.sqlite',out/'latest.json')
    assert replayed['decisions_checked']==12 and replayed['fills_checked']==18
    with sqlite3.connect(out/'evidence.sqlite') as db:
        old=list(db.execute('SELECT * FROM decisions'));attempts=list(db.execute('SELECT * FROM attempts'))
        assert db.execute('SELECT body FROM forecasts').fetchone()[0]==gzip.compress(encoded(row),mtime=0)
    second=run(root,out,input_dir=data,as_of=AT)
    assert second['new_decisions']==0 and second['attempted_legs']==0
    with sqlite3.connect(out/'evidence.sqlite') as db:
        assert list(db.execute('SELECT * FROM decisions'))==old and list(db.execute('SELECT * FROM attempts'))==attempts
    assert (data/'source.sqlite').read_bytes()==before
    assert replay(out/'evidence.sqlite',out/'latest.json')['closed_positions_checked']==0


def test_native_full_absence_does_not_remove_quotes_or_other_models(tmp_path):
    root,data,out,row,view,gamma,p=fixture(tmp_path)
    with sqlite3.connect(data/'source.sqlite') as db:
        for c in row['prediction']['contracts']:c['native_full_probability']=None
        index=db.execute('SELECT input_ids FROM cases').fetchone()[0];blob=gzip.compress(encoded(row),mtime=0)
        sig=signature(row['id'],row['local_date'],row['cutoff_utc'],index,blob)
        db.execute('UPDATE cases SET body=?,source_signature=?',(blob,sig))
    r=run(root,out,input_dir=data,as_of=AT)
    assert r['status']=='OK' and r['new_decisions']==12
    assert r['portfolios']['saved_native_full/exact_yes']['status_counts']=={'NO_ENTRY':1}
    assert r['portfolios']['noaa_only/exact_yes']['open_positions']==1


def test_partial_basket_failed_book_and_independent_closed_cashflow(tmp_path):
    root,data,out,row,view,gamma,p=fixture(tmp_path);responses=json.loads((data/'responses.json').read_bytes())
    b=responses['book:101'];body=json.loads(b['body_utf8']);body['asks']=[]
    responses['book:101']=public('book','101',body,(NOW+timedelta(seconds=4)).isoformat());(data/'responses.json').write_bytes(encoded(responses))
    r=run(root,out,input_dir=data,as_of=AT);assert r['portfolios']['noaa_only/adjacent_basket']['partial_baskets']==1
    with sqlite3.connect(out/'evidence.sqlite') as db:
        rows=stored(db,'decisions');attempts=stored(db,'attempts')
        position=next(dict(v,**attempts[k]) for k,v in rows.items() if v['cohort']=='noaa_only/adjacent_basket')
    final_at='2026-09-09T01:00:00+00:00'
    for i,m in enumerate(gamma['markets']):m.update(closed=True,umaResolutionStatus='resolved',closedTime='2026-09-08T22:00:00+00:00',outcomePrices=[int(i==1),int(i!=1)])
    pub=public('event',view['event_slug'],gamma,final_at);raw=pub['body_utf8'].encode();final=resolved_event(raw,pub['receipt'],view['event_slug'],final_at,row['local_date'])
    closed=settlement(position,row,final,gamma,final_at)
    assert closed['cash_fee_pnl_usd']==pytest.approx(-.5225) and closed['share_fee_pnl_usd']==pytest.approx(-.5)
    assert closed['final_receipt']==pub['receipt']
    bad=deepcopy(final);bad['yes_tokens'].pop()
    with pytest.raises(ValueError,match='ladder_changed'):settlement(position,row,bad,gamma,final_at)


def test_changed_source_quarantines_existing_exposure_and_never_rewrites_it(tmp_path):
    root,data,out,*_=fixture(tmp_path);run(root,out,input_dir=data,as_of=AT)
    with sqlite3.connect(out/'evidence.sqlite') as db:original=list(db.execute('SELECT * FROM decisions'))
    with sqlite3.connect(data/'source.sqlite') as db:db.execute('DELETE FROM cases')
    result=run(root,out,input_dir=data,as_of=AT)
    assert result['changed_forecasts']==1
    for v in result['portfolios'].values():
        assert v['status_counts']=={'QUARANTINED':1} and v['entry_frozen'] and v['reserved_usd']>0
        assert v['lower_fee_scenario_closed_pnl_usd']==0
    with sqlite3.connect(out/'evidence.sqlite') as db:assert list(db.execute('SELECT * FROM decisions'))==original


def test_stale_or_nonmatching_quote_packet_does_not_freeze_bad_decisions(tmp_path):
    root,data,out,*_=fixture(tmp_path);native=json.loads((data/'native.json').read_bytes());native['input_sha256']['passport']='0'*64
    (data/'native.json').write_bytes(encoded(native));r=run(root,out,input_dir=data,as_of=AT)
    assert r['status']=='ENTRY_UNAVAILABLE' and 'exact_quote_packet' in r['entry_error'] and r['new_decisions']==0


def test_interrupted_intent_is_not_retried_with_later_depth(tmp_path):
    root,data,out,*_=fixture(tmp_path);run(root,out,input_dir=data,as_of=AT)
    with sqlite3.connect(out/'evidence.sqlite') as db:db.execute('DELETE FROM attempts')
    r=run(root,out,input_dir=data,as_of=AT)
    assert r['attempted_legs']==0 and all(v['status_counts']=={'UNFILLED':1} for v in r['portfolios'].values())


def test_confirmed_outcomes_close_without_weather_and_revision_removes_pnl(tmp_path):
    root,data,out,row,view,gamma,p=fixture(tmp_path);run(root,out,input_dir=data,as_of=AT)
    with sqlite3.connect(out/'evidence.sqlite') as db:
        original=list(db.execute('SELECT * FROM decisions'));original_attempts=list(db.execute('SELECT * FROM attempts'))
    final_at='2026-09-09T01:00:00+00:00';sp=json.loads((ROOT/'config/free_metar_outcome_score_v1.json').read_bytes())
    for i,m in enumerate(gamma['markets']):m.update(closed=True,umaResolutionStatus='resolved',closedTime='2026-09-08T22:00:00+00:00',outcomePrices=[int(i==1),int(i!=1)])
    def update_source(at):
        pub=public('event',view['event_slug'],gamma,at)
        with sqlite3.connect(data/'source.sqlite') as db:
            record_response(db,view['event_slug'],dict(status='OK',raw=pub['body_utf8'].encode(),receipt=pub['receipt']),dict(day=row['local_date']),at,sp)
        (data/'source_latest.json').write_bytes(encoded(dict(status='OK',identity=p['source_score_identity'],generated_at_utc=at)))
    update_source(final_at);result=run(root,out,input_dir=data,as_of=final_at)
    assert result['status']=='ENTRY_UNAVAILABLE' and all(v['closed_positions']==1 for v in result['portfolios'].values())
    assert result['portfolios']['noaa_only/exact_yes']['lower_fee_scenario_closed_pnl_usd']>0
    assert result['portfolios']['saved_current_model/exact_yes']['lower_fee_scenario_closed_pnl_usd']<0
    assert replay(out/'evidence.sqlite',out/'latest.json')['closed_positions_checked']==12
    for i,m in enumerate(gamma['markets']):m['outcomePrices']=[int(i==2),int(i!=2)]
    revised_at='2026-09-09T02:00:00+00:00';update_source(revised_at);result=run(root,out,input_dir=data,as_of=revised_at)
    for v in result['portfolios'].values():
        assert v['closed_positions']==0 and v['lower_fee_scenario_closed_pnl_usd']==0 and v['entry_frozen']
        assert v['status_counts']=={'QUARANTINED':1} and v['reserved_usd']>0
    assert replay(out/'evidence.sqlite',out/'latest.json')['closed_positions_checked']==12
    with sqlite3.connect(out/'evidence.sqlite') as db:
        assert list(db.execute('SELECT * FROM decisions'))==original and list(db.execute('SELECT * FROM attempts'))==original_attempts


@pytest.mark.parametrize('target',['decision','fill','balance','forecast','summary','decision_id'])
def test_replay_detects_record_changes_even_with_recomputed_record_hash(tmp_path,target):
    root,data,out,*_=fixture(tmp_path);run(root,out,input_dir=data,as_of=AT)
    with sqlite3.connect(out/'evidence.sqlite') as db:
        if target in {'decision','balance','decision_id'}:
            key,blob=db.execute('SELECT id,body FROM decisions LIMIT 1').fetchone();value=json.loads(gzip.decompress(blob))
            if target=='decision':value['legs'][0]['probability']+=.01
            elif target=='decision_id':value['id']='wrong-id'
            else:value['eligibility_context']['balance']['paper_cash_available_usd']+=1
            raw=encoded(value);db.execute('UPDATE decisions SET body=?,sha=? WHERE id=?',(gzip.compress(raw,mtime=0),sha(raw),key))
        if target=='fill':
            key,blob=db.execute('SELECT id,body FROM attempts LIMIT 1').fetchone();value=json.loads(gzip.decompress(blob));value['fills'][0]['cost_usd']-=.01
            raw=encoded(value);db.execute('UPDATE attempts SET body=?,sha=? WHERE id=?',(gzip.compress(raw,mtime=0),sha(raw),key))
        if target=='forecast':db.execute('UPDATE forecasts SET body=?',(gzip.compress(b'{}',mtime=0),))
    if target=='summary':
        value=json.loads((out/'latest.json').read_bytes());value['portfolios']['noaa_only/exact_yes']['lower_fee_scenario_closed_pnl_usd']=1234
        (out/'latest.json').write_bytes(encoded(value))
    with pytest.raises((ValueError,KeyError)):replay(out/'evidence.sqlite',out/'latest.json')


def test_false_post_read_endpoint_leaves_durable_unattempted_intent(tmp_path):
    root,data,out,*_=fixture(tmp_path);r=json.loads((data/'responses.json').read_bytes())
    r['book:101']['receipt']['url']='https://example.com/book';(data/'responses.json').write_bytes(encoded(r))
    result=run(root,out,input_dir=data,as_of=AT)
    assert result['status']=='ENTRY_UNAVAILABLE' and result['new_decisions']==12
    assert all(v['reserved_usd']>0 for v in result['portfolios'].values())
    second=run(root,out,input_dir=data,as_of=AT)
    assert second['new_decisions']==0 and all(v['reserved_usd']==0 for v in second['portfolios'].values())


def test_idle_run_does_not_archive_unused_new_quote_or_source_reports(tmp_path):
    root,data,out,*_=fixture(tmp_path);run(root,out,input_dir=data,as_of=AT)
    with sqlite3.connect(out/'evidence.sqlite') as db:before=list(db.execute('SELECT sha FROM inputs ORDER BY sha'))
    passport=json.loads((data/'passport.json').read_bytes());passport['unused_synthetic_marker']='new-generation-no-new-decisions'
    raw=encoded(passport);(data/'passport.json').write_bytes(raw)
    native=json.loads((data/'native.json').read_bytes());native['input_sha256']['passport']=sha(raw);(data/'native.json').write_bytes(encoded(native))
    source=json.loads((data/'source_latest.json').read_bytes());source['unused_synthetic_marker']='report-2';(data/'source_latest.json').write_bytes(encoded(source))
    result=run(root,out,input_dir=data,as_of=AT);assert result['status']=='OK' and result['new_decisions']==0
    with sqlite3.connect(out/'evidence.sqlite') as db:assert list(db.execute('SELECT sha FROM inputs ORDER BY sha'))==before
    assert replay(out/'evidence.sqlite',out/'latest.json')['decisions_checked']==12


def test_all_variants_of_event_are_deferred_together_when_query_budget_is_insufficient(tmp_path):
    root,data,out,row,view,gamma,p=fixture(tmp_path);p['execution']['max_http_requests']=1
    (root/'config/free_metar_paper_v1.json').write_bytes(encoded(p));r=run(root,out,input_dir=data,as_of=AT)
    assert r['status']=='OK' and r['new_decisions']==r['attempted_legs']==0
    assert r['post_read_budget_deferred_from_event']==view['event_slug']
    with sqlite3.connect(out/'evidence.sqlite') as db:assert db.execute('SELECT COUNT(*) FROM forecasts').fetchone()[0]==0


def test_strict_description_primary_is_preserved_through_execution_adapter():
    from test_weather_primary_rule_v3 import fixture as description_fixture
    from core.weather_primary_rule_v3 import source_role as strict_role
    row,_,_,p=forecast();view,gamma=description_fixture()
    row['station']=row['prediction']['station']=view['station'];row['prediction']['source_role']=strict_role(gamma,view)
    original=deepcopy(gamma);choice=select(row,view,gamma,'noaa_only','exact_yes',AT,p)
    assert choice['status']=='INTENT_FROZEN' and choice['adapter']['description_url_derived']
    assert choice['source_role']['original_resolution_source'] is None and gamma==original
