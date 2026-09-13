import json
import pytest
from datetime import timedelta
from forecast.free_source_fields_v1 import ecmwf_range,utc
from work.capture_aligned_free_forecasts_v1 import summarize_aligned
from work.score_free_sources_forward_v1 import normalize,score
from tests.test_free_sources_forward_v1 import fixture_db,truth
from deploy.bin.publish_compute_worker_manifest import validate_task,TASK_FILES


def test_ecmwf_index_checks_cycle_product_range_and_ambiguity():
    cycle=utc('2026-09-07T12:00:00Z');row=dict(param='2t',levtype='sfc',type='fc',stream='oper',date='20260907',time='1200',step='6',_offset=10,_length=100)
    row['class']='ai';raw=json.dumps(row).encode()
    assert ecmwf_range(raw,'aifs',cycle,6)==(10,109)
    for data in [raw+b'\n'+raw,json.dumps(dict(row,step='12')).encode(),json.dumps(dict(row,_length=-1)).encode()]:
        with pytest.raises(ValueError):ecmwf_range(data,'aifs',cycle,6)
    with pytest.raises(ValueError):ecmwf_range(raw,'ifs',cycle,6)


@pytest.mark.parametrize('day,tz,count',[('2026-09-08','Asia/Kolkata',4),('2026-03-29','Europe/London',4),('2026-10-25','Europe/London',4),('2026-11-01','America/Denver',5)])
def test_common_sampling_complete_local_day_including_dst(day,tz,count):
    cycle=utc(day+'T00:00:00Z')-timedelta(hours=12)
    fields=[dict(model=m,valid_at_utc=(cycle+timedelta(hours=h)).isoformat(),received_at_utc=cycle.isoformat(),points={'X':{'temperature_c':h}}) for m in ['ifs','aifs','gfs','icon','icon_eu'] for h in range(0,49,6)]
    rows=[r for r in summarize_aligned(fields,[dict(icao='X',tz=tz)],cycle) if r['local_date']==day]
    assert len(rows)==5
    assert all(r['sampling_day_complete'] and r['point_count']==count for r in rows)
    assert len({tuple(r['sample_times_utc']) for r in rows})==1
    normalized=normalize(rows[0],'ifs',{'X':{'tz':tz}},'scope',cycle.isoformat())
    assert normalized['comparison_cohort']=='aligned_6h_v1'
    bad=dict(rows[0],sample_times_utc=rows[0]['sample_times_utc'][1:],expected_samples=count-1)
    with pytest.raises(ValueError,match='missing aligned'):normalize(bad,'ifs',{'X':{'tz':tz}},'scope',cycle.isoformat())


def test_aligned_publisher_rejects_different_cycle_or_missing_field(tmp_path,monkeypatch):
    from tests.test_free_forecast_pair_v1 import install_pair,FrozenClock
    import core.free_forecast_pair_v1 as pair
    monkeypatch.setattr(pair,'datetime',FrozenClock)
    install_pair(tmp_path)
    p=tmp_path/TASK_FILES['free_forecast_aligned'][0]
    base=json.loads(p.read_text());validate_task(tmp_path,'free_forecast_aligned')
    for changes in [dict(field_count=44),dict(sampling_hours=3),dict(cycle_utc='2026-09-07T06:00:00Z')]:
        p.write_text(json.dumps(dict(base,**changes)))
        with pytest.raises(ValueError):validate_task(tmp_path,'free_forecast_aligned')


def test_scorer_never_mixes_cohorts_and_rejects_unequal_cycles():
    db,epoch=fixture_db();truth(db)
    for identifier,seen,day,body in list(db.execute('SELECT * FROM forecasts')):
        row=json.loads(body);row['comparison_cohort']='aligned_6h_v1';row['sample_times_utc']=['2026-09-08T00:00:00Z'];row['value']=30
        if row['model']=='gfs':row['cycle']='2026-09-07T12:00:00Z'
        db.execute('INSERT INTO forecasts VALUES (?,?,?,?)',(identifier+'aligned',seen,day,json.dumps(row)))
    r=score(db,utc('2026-09-09T02:00:00Z'),epoch)
    assert r['scored_cases']==18
    assert {p['comparison_cohort'] for p in r['paired_addition_checks']}=={'operational_exports_v1'}
    assert r['pending']['aligned_cycle_or_sample_mismatch']==3
