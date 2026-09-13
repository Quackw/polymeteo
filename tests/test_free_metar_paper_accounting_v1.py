"""Synthetic lifecycle/revision scenarios for incremental read-only accounting."""
import gzip
import json
from pathlib import Path
import shutil
import sqlite3

import pytest

from core.free_metar_paper_evaluation_v1 import scoreboard
from core.free_metar_paper_scoreboard_v2 import scoreboard as fast_scoreboard,pack_dates,unpack_dates
from work.collect_free_metar_paper_accounting_v1 import run,encoded,sha
from work.run_free_metar_paper_v1 import run as paper_run
from work.evaluate_free_metar_paper_v1 import evaluate
from work.replay_free_metar_paper_accounting_v1 import replay
from test_free_metar_paper_evaluation_v1 import prepare,source_final,ROOT,FINAL_AT


def setup(tmp_path,**kwargs):
    data,paper,row,view,gamma,p=prepare(tmp_path,**kwargs)
    shutil.copyfile(paper/'evidence.sqlite',data/'paper.sqlite')
    root=tmp_path/'account_root';(root/'config').mkdir(parents=True)
    (root/'config/free_metar_paper_accounting_v1.json').write_bytes((ROOT/'config/free_metar_paper_accounting_v1.json').read_bytes())
    at=json.loads((paper/'latest.json').read_bytes())['generated_at_utc']
    return root,data,tmp_path/'accounting',paper,row,view,gamma,p,at


def test_new_records_replayed_once_and_match_full_offline_evaluation(tmp_path):
    root,data,out,paper,*rest=setup(tmp_path);at=rest[-1]
    before={name:(data/name).read_bytes() for name in ['paper.sqlite','source.sqlite','source_latest.json']}
    first=run(root,out,input_dir=data,as_of=at)
    assert first['status']=='OK' and first['new_decisions_checked']==12 and first['new_attempts_checked']==12 and first['new_legs_checked']==18
    full=evaluate(data/'paper.sqlite',paper/'latest.json',data/'source.sqlite',data/'source_latest.json',tmp_path/'full',at)
    expanded=unpack_dates(first['scoreboard'])
    assert expanded=={key:full[key] for key in expanded}
    with sqlite3.connect(out/'evidence.sqlite') as db:
        old=list(db.execute('SELECT * FROM assessment_history'));inputs=db.execute('SELECT COUNT(*) FROM inputs').fetchone()[0]
    second=run(root,out,input_dir=data,as_of=at)
    assert second['status']=='OK' and second['new_decisions_checked']==second['new_attempts_checked']==second['new_legs_checked']==0
    assert second['assessments_recomputed']==0 and second['new_raw_input_bytes']==0
    assert second['scoreboard']==first['scoreboard']
    with sqlite3.connect(out/'evidence.sqlite') as db:
        assert list(db.execute('SELECT * FROM assessment_history'))==old
        assert db.execute('SELECT COUNT(*) FROM inputs').fetchone()[0]==inputs
    assert all((data/name).read_bytes()==raw for name,raw in before.items())
    assert replay(out/'evidence.sqlite',out/'latest.json')['leg_scenarios_checked']==18


def test_independent_closeout_and_revision_without_weather_or_old_paper_report(tmp_path):
    root,data,out,paper,row,view,gamma,p,at=setup(tmp_path,empty_token='101',missing_native=True)
    assert run(root,out,input_dir=data,as_of=at)['status']=='OK'
    original=(data/'paper.sqlite').read_bytes()
    for path in [data/'native.json',data/'passport.json',paper/'latest.json']:path.unlink()
    source_final(data,row,view,gamma,p)
    closed=run(root,out,input_dir=data,as_of=FINAL_AT)
    assert closed['status']=='OK' and closed['new_decisions_checked']==closed['new_legs_checked']==0
    assert closed['assessments_recomputed']==12
    assert closed['scoreboard']['assessment_counts']=={'EVALUATED_FINAL':12}
    assert closed['scoreboard']['absolute_alternatives']['noaa_only/adjacent_basket']['total_pnl_usd']['cash_fee_pnl_usd']==pytest.approx(-.5225)
    assert (data/'paper.sqlite').read_bytes()==original
    assert replay(out/'evidence.sqlite',out/'latest.json')['independently_evaluated_final_decisions']==12
    with sqlite3.connect(out/'evidence.sqlite') as db:
        old=list(db.execute('SELECT * FROM assessment_history'));assert len(old)==24
        assert db.execute('SELECT COUNT(*) FROM closed').fetchone()[0]==0
    revised='2026-09-09T02:00:00+00:00';source_final(data,row,view,gamma,p,at=revised,winner=2)
    result=run(root,out,input_dir=data,as_of=revised)
    assert result['status']=='OK' and result['scoreboard']['assessment_counts']=={'QUARANTINED':12}
    assert replay(out/'evidence.sqlite',out/'latest.json')['independently_evaluated_final_decisions']==0
    with sqlite3.connect(out/'evidence.sqlite') as db:
        for oldrow in old:assert db.execute('SELECT * FROM assessment_history WHERE id=? AND digest=?',oldrow[:2]).fetchone()==oldrow
        assert db.execute('SELECT COUNT(*) FROM assessment_history').fetchone()[0]==36


def test_original_paper_later_closes_without_double_counting_independent_pnl(tmp_path):
    root,data,out,paper,row,view,gamma,p,at=setup(tmp_path)
    run(root,out,input_dir=data,as_of=at);source_final(data,row,view,gamma,p)
    independent=run(root,out,input_dir=data,as_of=FINAL_AT)
    assert independent['scoreboard']['evaluated_positions_missing_from_original_ledger']==12
    old=paper_run(tmp_path/'root',paper,input_dir=data,as_of=FINAL_AT)
    assert old['status']=='ENTRY_UNAVAILABLE'
    shutil.copyfile(paper/'evidence.sqlite',data/'paper.sqlite')
    caught_up=run(root,out,input_dir=data,as_of=FINAL_AT)
    assert caught_up['status']=='OK' and caught_up['new_closed_checked']==12
    assert caught_up['scoreboard']['evaluated_positions_missing_from_original_ledger']==0
    assert caught_up['scoreboard']['absolute_alternatives']==independent['scoreboard']['absolute_alternatives']
    assert replay(out/'evidence.sqlite',out/'latest.json')['original_closed_records_checked']==12


def test_independent_replay_detects_cached_result_even_with_new_checksum(tmp_path):
    root,data,out,*rest=setup(tmp_path);at=rest[-1]
    run(root,out,input_dir=data,as_of=at)
    with sqlite3.connect(out/'evidence.sqlite') as db:
        key,digest,blob=db.execute('SELECT id,digest,body FROM assessment_history LIMIT 1').fetchone()
        value=json.loads(gzip.decompress(blob));value['filled_cost_usd']+=1;raw=encoded(value)
        db.execute('UPDATE assessment_history SET sha=?,body=? WHERE id=? AND digest=?',(sha(raw),gzip.compress(raw,mtime=0),key,digest))
    with pytest.raises(ValueError,match='cached_result_changed'):
        replay(out/'evidence.sqlite',out/'latest.json')


@pytest.mark.parametrize('target',['source_decision','source_attempt','source_input','source_missing','mirror_decision','cache'])
def test_changed_data_never_reuses_successful_monetary_report(tmp_path,target):
    root,data,out,*rest=setup(tmp_path);at=rest[-1]
    assert run(root,out,input_dir=data,as_of=at)['status']=='OK'
    path=data/'paper.sqlite' if target.startswith('source') else out/'evidence.sqlite'
    with sqlite3.connect(path) as db:
        if target in {'source_decision','mirror_decision'}:db.execute('UPDATE decisions SET body=? WHERE id=(SELECT id FROM decisions LIMIT 1)',(gzip.compress(b'{}',mtime=0),))
        elif target=='source_attempt':db.execute('UPDATE attempts SET sha=? WHERE id=(SELECT id FROM attempts LIMIT 1)',('wrong',))
        elif target=='source_input':db.execute('UPDATE inputs SET body=? WHERE sha=(SELECT sha FROM inputs LIMIT 1)',(b'wrong',))
        elif target=='source_missing':db.execute('DELETE FROM decisions WHERE id=(SELECT id FROM decisions LIMIT 1)')
        elif target=='cache':db.execute('UPDATE assessment_history SET body=?',(gzip.compress(b'{}',mtime=0),))
    result=run(root,out,input_dir=data,as_of=at)
    assert result['status']=='ACCOUNTING_UNAVAILABLE' and 'scoreboard' not in result
    assert json.loads((out/'latest.json').read_bytes())['monetary_results_unavailable'] is True


@pytest.mark.parametrize('target',['choice','fill','balance','decision_index'])
def test_new_record_requires_replay_not_just_its_new_hash(tmp_path,target):
    root,data,out,*rest=setup(tmp_path);at=rest[-1]
    with sqlite3.connect(data/'paper.sqlite') as db:
        table='attempts' if target=='fill' else 'decisions'
        key,body=db.execute('SELECT id,body FROM '+table+' LIMIT 1').fetchone();value=json.loads(gzip.decompress(body))
        if target=='choice':value['legs'][0]['probability']+=.01
        elif target=='balance':value['eligibility_context']['balance']['paper_cash_available_usd']+=1
        elif target=='fill':value['fills'][0]['cost_usd']=0
        else:db.execute('UPDATE decisions SET event=? WHERE id=?',('wrong',key))
        if target!='decision_index':
            raw=encoded(value);db.execute('UPDATE '+table+' SET sha=?,body=? WHERE id=?',(sha(raw),gzip.compress(raw,mtime=0),key))
    result=run(root,out,input_dir=data,as_of=at)
    assert result['status']=='ACCOUNTING_UNAVAILABLE' and 'scoreboard' not in result


def test_late_attempt_after_saved_intent_is_verified_once(tmp_path):
    root,data,out,*rest=setup(tmp_path);at=rest[-1]
    with sqlite3.connect(data/'paper.sqlite') as db:
        attempts=list(db.execute('SELECT rowid,* FROM attempts'));db.execute('DELETE FROM attempts')
    first=run(root,out,input_dir=data,as_of=at)
    assert first['status']=='OK' and first['scoreboard']['assessment_counts']=={'ATTEMPT_UNFINISHED':12}
    with sqlite3.connect(data/'paper.sqlite') as db:
        db.executemany('INSERT INTO attempts(rowid,id,sha,body) VALUES(?,?,?,?)',attempts)
    second=run(root,out,input_dir=data,as_of=at)
    assert second['status']=='OK' and second['new_decisions_checked']==0 and second['new_attempts_checked']==12
    assert second['new_legs_checked']==18 and second['assessments_recomputed']==12


def test_outcome_source_case_disappears_but_original_paper_stays_intact(tmp_path):
    root,data,out,*rest=setup(tmp_path);at=rest[-1]
    run(root,out,input_dir=data,as_of=at)
    with sqlite3.connect(data/'source.sqlite') as db:db.execute('DELETE FROM cases')
    result=run(root,out,input_dir=data,as_of=at)
    assert result['status']=='OK' and result['changed_forecasts']==1
    assert result['scoreboard']['assessment_counts']=={'QUARANTINED':12}


def test_fast_date_aggregation_is_exact_across_mixed_dates_phases_and_sources(tmp_path):
    root,data,out,*rest=setup(tmp_path);at=rest[-1];run(root,out,input_dir=data,as_of=at)
    with sqlite3.connect(out/'evidence.sqlite') as db:
        originals=[json.loads(gzip.decompress(blob)) for blob, in db.execute('SELECT body FROM assessment_history')]
    rows=[]
    for i in range(32):
        for j,old in enumerate(originals):
            r=dict(old,common_context='synthetic-'+str(i),event_slug='event-'+str(i//2),
                local_date='2026-09-'+str(i//5+1).zfill(2),phase='phase-'+str(i%2),
                station='LTAC' if i%3 else 'ZBAA',primary_family='NOAA' if i%5 else 'WU',
                outcome_signature='result-'+str(i),assessment_status='EVALUATED_FINAL' if i%7 else 'PENDING_OUTCOME',
                monetary_result=dict(cash_fee_pnl_usd=(j-i)*.001,share_fee_pnl_usd=(j-i)*.0007,lower_fee_scenario_pnl_usd=(j-i)*.001))
            rows.append(r)
    result=fast_scoreboard(rows,at)
    assert encoded(result)==encoded(scoreboard(rows,at))
    packed=pack_dates(result)
    assert encoded(unpack_dates(packed))==encoded(result)
    series=next(iter(packed['date_series'].values()))
    series.append(dict(local_date='wrong'))
    with pytest.raises(ValueError,match='date_series_changed'):unpack_dates(packed)
