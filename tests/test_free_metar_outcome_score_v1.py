"""Synthetic outcome/clock tests; none of these fixtures is trading evidence."""
from copy import deepcopy
import gzip
import json
import math
from pathlib import Path
import sqlite3
import time

import pytest

from core.free_market_model_v2 import fingerprint
from core.free_metar_intraday_v1 import predict
from core.free_metar_outcome_score_v1 import case_losses,scoreboard
from core.native_outcome_score_v1 import resolved_event
from work.collect_free_metar_intraday_v1 import run as collect
from work.run_free_metar_outcome_score_v1 import (import_cases,import_shared,initialize_hourly,metric_rows,
    run,score_new_cases,sha,encoded)
from work.run_native_outcome_score_v1 import initialize,load_finals,record_response
from test_free_metar_collector_v1 import fixture
from test_free_metar_intraday_v1 import AT,P,prepared,product

ROOT=Path(__file__).resolve().parents[1]
POLICY=json.loads((ROOT/'config/free_metar_outcome_score_v1.json').read_bytes())
LATER='2026-09-09T01:00:00+00:00'


def example():
    ready,event,rule=prepared();prediction=predict(ready,event,product(),rule,P,AT)
    vectors={'observed_max_plus_remaining':[.1,.2,.6,.1],'decayed_current_bias':[.05,.15,.7,.1],
        'noaa_only':[.1,.2,.6,.1],'dwd_only':[.2,.2,.5,.1]}
    for i,c in enumerate(prediction['contracts']):
        c['probabilities']={name:values[i] for name,values in vectors.items()}
        c['native_full_probability']=[.2,.2,.4,.2][i];c['saved_current_probability']=[.1,.1,.7,.1][i]
    row=dict(id='synthetic',station='LTAC',local_date='2026-09-08',local_hour=14,prediction=prediction)
    gamma=json.loads(rule['body_utf8'])
    for i,m in enumerate(gamma['markets']):m.update(closed=True,umaResolutionStatus='resolved',
        closedTime='2026-09-09T00:01:00+00:00',outcomePrices=[int(i==2),int(i!=2)])
    raw=encoded(gamma);receipt=dict(url=rule['receipt']['url'],request_started_at_utc=LATER,received_at_utc=LATER,http_status=200,sha256=sha(raw))
    response=dict(status='OK',raw=raw,receipt=receipt)
    return row,resolved_event(raw,receipt,gamma['slug'],LATER,'2026-09-08'),response


def database():
    db=sqlite3.connect(':memory:');initialize_hourly(db,'test',POLICY,'synthetic_test',{});return db


def source_fixture(tmp_path):
    root,inputs,source_output,_=fixture(tmp_path);collect(root,source_output,inputs,AT)
    path=source_output/'evidence.sqlite'
    # Turn the explicitly synthetic test journal into the producer schema the
    # consumer accepts. No real prospective claim is made by this fixture.
    with sqlite3.connect(path) as db:
        meta=dict(db.execute('SELECT key,value FROM meta'));code=json.loads(meta['code'])
        key,blob=db.execute('SELECT id,body FROM cases').fetchone();row=json.loads(gzip.decompress(blob))
        identity=fingerprint(dict(code=code,model_identity=meta['model_identity'],collection_policy_sha256=row['input_ids']['collection_policy'],mode='prospective_hourly_shadow'))
        db.execute("UPDATE meta SET value='prospective_hourly_shadow' WHERE key='evaluation_mode'")
        db.execute("UPDATE meta SET value='2026-09-08T00:00:00+00:00' WHERE key='epoch'")
        db.execute("UPDATE meta SET value=? WHERE key='identity'",(identity,))
        row.update(identity=identity,evaluation_mode='prospective_hourly_shadow')
        row['id']=fingerprint([identity,row['station'],row['local_date'],row['prediction']['event_slug'],row['local_hour']])
        db.execute('UPDATE cases SET id=?,body=? WHERE id=?',(row['id'],gzip.compress(encoded(row),mtime=0),key))
    policy=dict(POLICY,source_collection_identity=identity,source_model_identity=meta['model_identity'])
    (root/'config/free_metar_outcome_score_v1.json').write_text(json.dumps(policy))
    return root,inputs,path,policy,row


def test_proper_losses_and_ordinal_score_match_independent_numbers():
    row,event,_=example();metric=case_losses(row,event,LATER,POLICY)
    values=metric['losses']['observed_max_plus_remaining']
    assert values['multiclass_brier']==pytest.approx(.22)
    assert values['mean_binary_brier']==pytest.approx(.055)
    assert values['log_loss']==pytest.approx(-math.log(.6))
    assert values['ranked_probability_score']==pytest.approx(.11/3)
    assert metric['label_reference']['raw_gamma_sha256']==event['raw_gamma_sha256']
    assert metric['baseline_clock']==row['prediction']['native_generated_at_utc']


@pytest.mark.parametrize('failure',['token','condition','side','partition','mass','nan','late_prediction','variant'])
def test_no_partial_ladder_or_wrong_outcome_becomes_a_valid_full_score(failure):
    row,event,_=example();r=row['prediction'];c=r['contracts'][0]
    if failure=='token':c['token_id']='999'
    if failure=='condition':c['condition_id']='0x'+'f'*64
    if failure=='side':c['side']='NO'
    if failure=='partition':c['interval_c']['high']-=1
    if failure=='mass':c['probabilities']['noaa_only']=.3
    if failure=='nan':c['probabilities']['noaa_only']=float('nan')
    if failure=='late_prediction':r['decision_at_utc']='2026-09-09T00:02:00Z'
    if failure=='variant':del c['probabilities']['noaa_only']
    if failure=='mass':
        metric=case_losses(row,event,LATER,POLICY)
        assert 'noaa_only' not in metric['losses'] and metric['rejections']['noaa_only']=='probability_mass_mismatch'
    else:
        with pytest.raises((ValueError,KeyError,TypeError)):case_losses(row,event,LATER,POLICY)


def test_partial_or_unnormalized_baseline_is_not_imputed_or_renormalized():
    row,event,_=example();row['prediction']['contracts'][0]['native_full_probability']=None
    row['prediction']['contracts'][0]['saved_current_probability']=.5
    metric=case_losses(row,event,LATER,POLICY)
    assert set(metric['losses'])==set(POLICY['variants'])
    assert metric['rejections']=={'saved_native_full':'missing_probability','saved_current_model':'probability_mass_mismatch'}


def test_phase_weighting_and_pairs_use_only_common_complete_cases():
    row,event,_=example();one=case_losses(row,event,LATER,POLICY)
    records=[]
    for hour in range(12):
        r=deepcopy(one);r.update(local_hour=hour,case_id=str(hour))
        r['losses']={name:{k:0. for k in values} for name,values in r['losses'].items()};records.append(r)
    second=deepcopy(one);second.update(station='EHAM',event_slug='second',local_date='2026-09-09',local_hour=12,case_id='second')
    second['losses']={name:{k:1. for k in values} for name,values in second['losses'].items()};del second['losses']['saved_native_full'];records.append(second)
    result=scoreboard(iter(records),LATER)
    full=next(m for m in result['metrics'] if m['variant']=='noaa_only' and m['scope']=='ALL')
    assert full['multiclass_brier']==.5 and full['event_decisions']==13 and full['station_days']==2
    pair=next(m for m in result['paired_metrics'] if m['left']=='noaa_only' and m['right']=='saved_native_full' and m['scope']=='ALL')
    assert pair['event_decisions']==12 and pair['station_days']==1 and pair['multiclass_brier']==0
    assert not result['promotion_allowed'] and not result['profit_verified']
    with pytest.raises(ValueError,match='duplicate_event_hour'):scoreboard([one,one],LATER)


def test_source_copy_is_byte_exact_and_deleted_or_changed_cases_quarantined(tmp_path):
    _,_,path,p,row=source_fixture(tmp_path);before=path.read_bytes();db=database()
    assert import_cases(path,db,p,LATER,time.monotonic()+10)['new_copied_cases']==1
    with sqlite3.connect(path) as src:source_blob=src.execute('SELECT body FROM cases').fetchone()[0]
    assert db.execute('SELECT body FROM cases').fetchone()[0]==source_blob and path.read_bytes()==before
    assert import_cases(path,db,p,LATER,time.monotonic()+10)['new_copied_cases']==0
    with sqlite3.connect(path) as src:src.execute('UPDATE cases SET body=?',(gzip.compress(encoded(row)+b' '),))
    assert import_cases(path,db,p,LATER,time.monotonic()+10)['new_conflicts']==1
    assert db.execute('SELECT body FROM cases').fetchone()[0]==source_blob
    with sqlite3.connect(path) as src:src.execute('DELETE FROM cases')
    assert import_cases(path,db,p,LATER,time.monotonic()+10)['new_conflicts']==1


@pytest.mark.parametrize('failure',['identity','mode','future','phase','policy'])
def test_wrong_source_never_enters_scoring(tmp_path,failure):
    _,_,path,p,row=source_fixture(tmp_path)
    with sqlite3.connect(path) as src:
        if failure=='identity':src.execute("UPDATE meta SET value='bad' WHERE key='identity'")
        if failure=='mode':src.execute("UPDATE meta SET value='offline_replay' WHERE key='evaluation_mode'")
        if failure=='future':src.execute("UPDATE meta SET value='2026-09-10T00:00:00Z' WHERE key='epoch'")
        if failure=='phase':src.execute('UPDATE cases SET hour=2')
        if failure=='policy':src.execute('DELETE FROM inputs WHERE sha=?',(row['input_ids']['model_policy'],))
    with pytest.raises((ValueError,KeyError)):import_cases(path,database(),p,LATER,time.monotonic()+10)


def test_realistic_lifecycle_waits_for_local_day_and_does_not_recompute_cached_losses(tmp_path):
    root,inputs,path,p,row=source_fixture(tmp_path);target=inputs/'hourly_evidence.sqlite';target.write_bytes(path.read_bytes())
    _,event,response=example();slug=event['event_slug']
    (inputs/'responses.json').write_text(json.dumps({slug:dict(body_utf8=response['raw'].decode(),receipt=response['receipt'])}))
    (inputs/'settlements.json').write_text('{}');out=tmp_path/'scoring'
    first=run(root,out,inputs,AT)
    assert first['status']=='OK' and first['pending_case_count']==1 and first['accepted_final_events']==0
    assert first['scoreboard']['metrics']==[] and first['http_requests']==0
    second=run(root,out,inputs,LATER)
    assert second['status']=='OK' and second['scoreboard']['scored_event_decisions']==1 and second['pending_case_count']==0
    with sqlite3.connect(out/'evidence.sqlite') as db:before=db.execute('SELECT * FROM hourly_scores').fetchall()
    again=run(root,out,inputs,'2026-09-09T01:05:00Z')
    assert again['new_score_status_counts']=={}
    with sqlite3.connect(out/'evidence.sqlite') as db:assert db.execute('SELECT * FROM hourly_scores').fetchall()==before
    from work.replay_free_metar_outcome_score_v1 import replay
    assert replay(out/'evidence.sqlite',out/'latest.json')['evaluated_cases_checked']==1
    report=json.loads((out/'latest.json').read_bytes());report['scoreboard']['metrics'][0]['multiclass_brier']+=.01
    (out/'latest.json').write_text(json.dumps(report))
    with pytest.raises(ValueError,match='aggregate_changed'):replay(out/'evidence.sqlite',out/'latest.json')


def test_shared_raw_outcome_is_reused_with_original_receipt_and_revision_quarantines_cached_score(tmp_path):
    _,_,path,p,row=source_fixture(tmp_path);db=database();import_cases(path,db,p,LATER,time.monotonic()+10)
    events={slug:json.loads(body) for slug,body in db.execute('SELECT slug,body FROM hourly_events')}
    _,event,response=example();slug=event['event_slug'];shared=tmp_path/'shared.sqlite'
    with sqlite3.connect(shared) as other:
        initialize(other,p['shared_outcome_identity'],p,'synthetic',{})
        record_response(other,slug,response,events[slug],LATER,p);other.commit()
    before=shared.read_bytes()
    result=import_shared(shared,db,events,p,'2026-09-09T01:05:00Z',time.monotonic()+10)
    assert result['imported']==1 and shared.read_bytes()==before
    assert db.execute('SELECT at FROM fetches').fetchone()[0]==LATER
    finals=load_finals(db,p,LATER);score_new_cases(db,finals,p,LATER,time.monotonic()+10)
    assert len(list(metric_rows(db,finals)))==1
    revised=json.loads(response['raw'])
    for i,m in enumerate(revised['markets']):m['outcomePrices']=[int(i==1),int(i!=1)]
    raw=encoded(revised);receipt=dict(response['receipt'],sha256=sha(raw))
    record_response(db,slug,dict(status='OK',raw=raw,receipt=receipt),events[slug],LATER,p)
    assert load_finals(db,p,LATER)=={} and list(metric_rows(db,{}))==[]


def test_cached_score_tampering_and_source_blob_tampering_are_detected(tmp_path):
    _,_,path,p,_=source_fixture(tmp_path);db=database();import_cases(path,db,p,LATER,time.monotonic()+10)
    _,event,response=example();slug=event['event_slug'];events={s:json.loads(b) for s,b in db.execute('SELECT slug,body FROM hourly_events')}
    record_response(db,slug,response,events[slug],LATER,p);finals=load_finals(db,p,LATER);score_new_cases(db,finals,p,LATER,time.monotonic()+10)
    old=db.execute('SELECT body FROM hourly_scores').fetchone()[0];db.execute("UPDATE hourly_scores SET body='{}'")
    with pytest.raises(ValueError,match='score_body_changed'):list(metric_rows(db,finals))
    db.execute('UPDATE hourly_scores SET body=?',(old,));db.execute('UPDATE cases SET body=?',(gzip.compress(b'changed'),))
    with pytest.raises(ValueError,match='score_source_changed'):list(metric_rows(db,finals))
