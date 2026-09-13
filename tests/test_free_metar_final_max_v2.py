"""Synthetic geometry and lifecycle tests, not evidence of forecast skill."""
from copy import deepcopy
import gzip
import json
from pathlib import Path
import shutil
import sqlite3

import pytest

from core.free_market_model_v2 import fingerprint
from core.free_metar_final_max_v2 import maximum_nodes, vector, predict
from work.collect_free_metar_final_max_v2 import metric
import work.collect_free_metar_final_max_v2 as collector
from work.run_free_metar_outcome_score_v1 import initialize_hourly, signature
from work.run_native_outcome_score_v1 import encoded, sha
from test_free_metar_calibration_v1 import original, P as CP, MP, SP
from test_free_metar_outcome_score_v1 import example

ROOT=Path(__file__).resolve().parents[1]
P=json.loads((ROOT/'config/free_metar_final_max_v2.json').read_text())
AT='2026-09-08T14:06:30+00:00'
INTERVALS=[{'low':None,'high':29.5},{'low':29.5,'high':30.5},{'low':30.5,'high':31.5},{'low':31.5,'high':None}]


def test_cooling_preserves_record_atom_without_reweighting_upper_tail():
    nodes,atom=maximum_nodes(30,20,1.5)
    assert atom>.999999
    vals=vector(INTERVALS,nodes,.5)
    assert sum(vals)==pytest.approx(1) and vals[1]>.68
    assert vals[0]>0 # A signed source error remains; no hard settlement floor.
    assert vals[2]<.16


def test_future_heating_moves_probability_up_and_gap_does_not_change_record_probability():
    cool,a=maximum_nodes(30,25,1.5);hot,b=maximum_nodes(30,33,1.5)
    assert b<a
    assert vector(INTERVALS,hot,.5)[-1]>vector(INTERVALS,cool,.5)[-1]
    assert vector(INTERVALS,cool,1.5)[0]>vector(INTERVALS,cool,.5)[0]
    assert min(m for m,w in hot)>=30 and sum(w for m,w in hot)==pytest.approx(1)


@pytest.mark.parametrize('high,future',[(30,29),(30,33),(-5,-6),(30,20)])
def test_quadrature_convergence_and_full_partition(high,future):
    intervals=[{'low':None,'high':high-.5},{'low':high-.5,'high':high+.5},{'low':high+.5,'high':None}]
    a,_=maximum_nodes(high,future,1.5,256);b,_=maximum_nodes(high,future,1.5,4096)
    assert vector(intervals,a,.5)==pytest.approx(vector(intervals,b,.5),abs=2e-4)


def test_prediction_is_immutable_unselected_and_market_prices_do_not_enter():
    row,_=original();before=deepcopy(row);pred=predict(row,P,CP,MP,AT)
    assert row==before and len(pred['vectors'])==5
    assert pred['selected_scenario'] is None and not pred['settlement_floor_applied']
    assert all(sum(v)==pytest.approx(1,abs=1e-5) for v in pred['vectors'].values())
    row['prediction']['contracts'][0]['quote']={'best_ask':.999}
    assert predict(row,P,CP,MP,AT)==pred


@pytest.mark.parametrize('kind',['stale','future','settled','changed_components','bad_partition','live'])
def test_invalid_inputs_never_yield_probability(kind):
    row,_=original();p=deepcopy(P);at=AT
    if kind=='stale':at='2026-09-08T15:06:31Z'
    if kind=='future':at='2026-09-08T14:05:00Z'
    if kind=='settled':row['prediction']['outcome']='known'
    if kind=='changed_components':row['prediction']['distributions']['decayed_current_bias']['components'][0]['mean_c']+=1
    if kind=='bad_partition':row['prediction']['contracts'][0]['interval_c']['high']-=1
    if kind=='live':p['live_trading_allowed']=True
    with pytest.raises(ValueError):predict(row,p,CP,MP,at)


def test_late_label_scoring_and_exact_contract_binding():
    row,final=original();pred=predict(row,P,CP,MP,AT)
    m=metric(row,pred,final,'2026-09-09T02:00:00Z',SP)
    assert len(m['losses'])==5 and m['decision_at_utc']==AT
    final['label_known_by_utc']='2026-09-08T14:06:00Z'
    with pytest.raises(ValueError,match='label_not_future'):metric(row,pred,final,'2026-09-09T02:00:00Z',SP)


def fixture(tmp_path,monkeypatch):
    root=tmp_path/'root';root.mkdir()
    for name in collector.CODE:
        target=root/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/name,target)
    (root/'config').mkdir(exist_ok=True)
    (root/'config/free_metar_final_max_v2.json').write_text(json.dumps(P))
    source=root/'outputs/free_metar_outcome_score_v1/evidence.sqlite';source.parent.mkdir(parents=True)
    cp=deepcopy(CP); identity=fingerprint(dict(code={},policy_sha256=sha(encoded(SP)),mode='prospective_hourly_score_collection'))
    cp['source_score_identity']=identity
    (root/'config/free_metar_calibration_v1.json').write_text(json.dumps(cp))
    with sqlite3.connect(source) as db:
        initialize_hourly(db,identity,SP,'prospective_hourly_score_collection',{})
        db.execute('INSERT INTO meta VALUES(?,?)',('policy_sha256',sha(encoded(SP))))
    monkeypatch.setattr(collector,'now',lambda:'2026-09-08T14:05:00+00:00')
    output=root/'outputs/comparator';assert collector.run(root,output)['total_predictions']==0
    row,final=original();row['input_ids']={'model_policy':sha(encoded(MP))}
    index=encoded(dict(station=row['station'],day=row['local_date'],hour=row['local_hour'],cutoff=row['cutoff_utc'])).decode()
    blob=gzip.compress(encoded(row),mtime=0);sig=signature(row['id'],row['local_date'],row['cutoff_utc'],index,blob)
    with sqlite3.connect(source) as db:
        db.execute('INSERT INTO inputs VALUES(?,?)',(sha(encoded(MP)),gzip.compress(encoded(MP),mtime=0)))
        db.execute('INSERT INTO cases VALUES(?,?,?,?,?,?,?,?,?)',(row['id'],row['prediction']['event_slug'],row['local_date'],row['cutoff_utc'],'EVENT_LADDER',index,blob,sig,AT))
    monkeypatch.setattr(collector,'now',lambda:AT)
    return root,source,output,row,final


def test_prospective_append_idempotency_and_outcome_replay(tmp_path,monkeypatch):
    root,source,output,row,final=fixture(tmp_path,monkeypatch)
    first=collector.run(root,output);assert first['new_predictions']==1 and first['scored_predictions']==0
    second=collector.run(root,output);assert second['new_predictions']==0 and second['total_predictions']==1
    _,_,response=example()
    with sqlite3.connect(source) as db:
        db.execute('INSERT INTO inputs VALUES(?,?)',(sha(response['raw']),gzip.compress(response['raw'],mtime=0)))
        db.execute('INSERT INTO finals VALUES(?,?,?)',(row['prediction']['event_slug'],final['outcome_signature'],encoded(final).decode()))
    monkeypatch.setattr(collector,'now',lambda:'2026-09-09T02:00:00+00:00')
    result=collector.run(root,output);assert result['new_scores']==1 and result['scored_predictions']==1
    assert result['scoreboard']['scored_event_decisions']==1 and not result['profit_verified']
    with sqlite3.connect(source) as db:db.execute('INSERT INTO case_conflicts VALUES(?,?,?)',(row['id'],'changed','2026-09-09T02:01:00Z'))
    result=collector.run(root,output);assert result['scored_predictions']==0 and result['invalid_score_ids']==[row['id']]


def test_historical_rows_and_known_outcomes_do_not_get_backdated(tmp_path,monkeypatch):
    root,source,output,row,final=fixture(tmp_path,monkeypatch)
    with sqlite3.connect(source) as db:db.execute('INSERT INTO finals VALUES(?,?,?)',(row['prediction']['event_slug'],final['outcome_signature'],encoded(final).decode()))
    result=collector.run(root,output);assert result['total_predictions']==0
    assert result['new_rejections']=={'final_max_outcome_already_known':1}


def test_changed_recipe_requires_new_journal(tmp_path,monkeypatch):
    root,source,output,_,_=fixture(tmp_path,monkeypatch)
    path=root/'config/free_metar_final_max_v2.json';p=json.loads(path.read_text());p['notes'].append('changed version');path.write_text(json.dumps(p))
    with pytest.raises(ValueError,match='new_epoch'):collector.run(root,output)
