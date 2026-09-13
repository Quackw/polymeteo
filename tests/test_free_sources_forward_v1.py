import json
import sqlite3
import pytest
from work.score_free_sources_forward_v1 import init, normalize, score, utc, run


def fixture_db(seen='2026-09-07T23:00:00Z'):
    db=sqlite3.connect(':memory:');epoch=init(db,utc('2026-09-07T20:00:00Z'),'scope')
    for i,(model,value) in enumerate([('ifs',24),('aifs',24),('gfs',21)]):
        r=dict(station='EGLC',day='2026-09-08',timezone='UTC',model=model,value=value,available='2026-09-07T22:00:00Z',cycle='2026-09-07T18:00:00Z')
        db.execute('INSERT INTO forecasts VALUES (?,?,?,?)',(str(i),seen,r['day'],json.dumps(r)))
    return db,epoch


def truth(db,family='WRH',actual=21,identifier='t'):
    r=dict(station='EGLC',day='2026-09-08',family=family,actual=actual,source_sha256=identifier,available='2026-09-09T01:00:00Z')
    db.execute('INSERT INTO truths VALUES (?,?,?,?)',(identifier,'2026-09-09T01:00:00Z',r['day'],json.dumps(r)))


def test_late_receipt_never_becomes_midnight_forecast():
    db,epoch=fixture_db('2026-09-08T00:01:00Z');truth(db)
    r=score(db,utc('2026-09-09T02:00:00Z'),epoch)
    assert r['selected_forecast_cases']==6
    assert {x['hour'] for x in r['by_station_cutoff_source']}=={6,12}


def test_paired_addition_and_small_sample_no_promotion():
    db,epoch=fixture_db();truth(db)
    r=score(db,utc('2026-09-09T02:00:00Z'),epoch)
    assert r['scored_cases']==9
    assert all(x['delta_mae_c']==-1 for x in r['paired_addition_checks'])
    assert all(x['review_status']=='INSUFFICIENT_EVIDENCE' for x in r['paired_addition_checks'])


def test_truth_families_separate_and_revision_quarantines_only_conflict():
    db,epoch=fixture_db();truth(db);truth(db,'WU',23,'u');truth(db,'WRH',22,'revision')
    r=score(db,utc('2026-09-09T02:00:00Z'),epoch)
    assert r['truth_conflicts_quarantined']==1
    assert {x['family'] for x in r['by_station_cutoff_source']}=={'WU'}


def test_future_truth_not_scored_and_epoch_immutable():
    db,epoch=fixture_db();truth(db)
    assert init(db,utc('2026-09-08T20:00:00Z'),'scope')==epoch
    assert score(db,utc('2026-09-08T20:00:00Z'),epoch)['scored_cases']==0
    with pytest.raises(ValueError):init(db,epoch,'different coordinates')


@pytest.mark.parametrize('change',[{'hourly_day_complete':False},{'station':'ZSJN'},{'timezone':'Asia/Tokyo'},{'sampled_tmax_c':float('nan')}])
def test_bad_forecasts_excluded(change):
    row=dict(station='EGLC',timezone='Europe/London',local_date='2026-09-08',model='gfs',hourly_day_complete=True,sampled_tmax_c=22,available_at_utc='2026-09-07T20:00:00Z',cycle_utc='2026-09-07T18:00:00Z')
    row.update(change)
    with pytest.raises(ValueError):normalize(row,'gfs',{'EGLC':{'tz':'Europe/London'}},'scope','2026-09-07T20:01:00Z')


def test_first_seen_preserved_and_current_date_truth_allowed(tmp_path):
    plan={'stations':[{'icao':'EGLC','tz':'UTC'}]};p=tmp_path/'plan.json';p.write_text(json.dumps(plan))
    d=tmp_path/'outputs/models';d.mkdir(parents=True)
    row=dict(icao='EGLC',tz='UTC',local_date='2026-09-08',full_day_coverage=True,tmax_c=22,generated_at_utc='2026-09-07T22:00:00Z',cycle_utc='2026-09-07T18:00:00Z')
    for model in ('ifs','aifs'):(d/f'{model}_tmax_shadow.jsonl').write_text(json.dumps(dict(row,model=model))+'\n')
    out=tmp_path/'evidence';first=utc('2026-09-07T23:00:00Z');run(tmp_path,p,out,first)
    t=tmp_path/'outputs/official_weather_closeouts';t.mkdir()
    (t/'latest.json').write_text(json.dumps({'passports':{'x':dict(station='EGLC',market_date='2026-09-08',status='PROVEN',settlement_source_identity_status='PROVEN',source_finalized=True,station_aligned=True,date_aligned=True,source_payload_sha256='a'*64,official_source_family='WRH',collected_at_utc='2026-09-09T01:00:00Z',official_daily_max_c=22)}}))
    r=run(tmp_path,p,out,utc('2026-09-09T02:00:00Z'))
    assert r['scored_cases']==6
    db=sqlite3.connect(out/'evidence.sqlite')
    assert db.execute('SELECT COUNT(*),MIN(seen),MAX(seen) FROM forecasts').fetchone()==(2,first.isoformat(),first.isoformat())
