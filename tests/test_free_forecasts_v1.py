from datetime import datetime,timezone,timedelta
import pytest
from forecast.free_source_fields_v1 import gfs_range,grib_bytes,utc,temperature_meta
from work.capture_free_forecasts_v1 import summarize


def test_index_rejects_ambiguity_and_invalid_range():
    assert gfs_range(b'1:0:d=x:TMP:2 m above ground:anl:\n2:123:d=x:RH:2 m above ground:anl:')==(0,122)
    with pytest.raises(ValueError):gfs_range(b'1:0:TMP:2 m above ground:\n2:20:TMP:2 m above ground:\n3:30:X:')
    with pytest.raises(ValueError):gfs_range(b'1:100:TMP:2 m above ground:\n2:20:X:')


def test_rejects_incomplete_grib_and_naive_timestamp():
    with pytest.raises(ValueError):grib_bytes(b'GRIBnot-complete')
    with pytest.raises(ValueError):utc('2026-09-07T00:00:00')


def test_metadata_rejects_wrong_level_cycle_and_validity():
    class EC:
        def codes_get(self,h,k):return h[k]
    cycle=utc('2026-09-07T12:00:00Z')
    meta=dict(shortName='2t',units='K',typeOfLevel='heightAboveGround',level=2,dataDate=20260907,dataTime=1200,validityDate=20260907,validityTime=1800,gridType='regular_ll',numberOfDataPoints=5)
    assert temperature_meta(meta,cycle,6,EC())==meta
    for key,value in [('level',0),('units','C'),('dataTime',600),('validityTime',1700)]:
        with pytest.raises(ValueError):temperature_meta({**meta,key:value},cycle,6,EC())


@pytest.mark.parametrize('day,tz,expected',[('2026-03-29','Europe/London',23),('2026-10-25','Europe/London',25),('2026-09-07','Asia/Kolkata',24)])
def test_full_day_handles_dst_and_half_hour_zone(day,tz,expected):
    from zoneinfo import ZoneInfo
    start=datetime.fromisoformat(day).replace(tzinfo=ZoneInfo(tz)).astimezone(timezone.utc)
    cycle=(start-timedelta(hours=3)).replace(minute=0)
    fields=[]
    for n in range(32):
        dt=cycle+timedelta(hours=n)
        fields.append(dict(model='gfs',valid_at_utc=dt.isoformat(),received_at_utc=cycle.isoformat(),points={'X':{'temperature_c':n}}))
    rows=summarize(fields,[dict(icao='X',tz=tz)],cycle)
    row=next(r for r in rows if r['local_date']==day)
    assert row['hourly_day_complete'] and row['point_count']==expected
    fields.pop(8)
    row=next(r for r in summarize(fields,[dict(icao='X',tz=tz)],cycle) if r['local_date']==day)
    assert not row['hourly_day_complete'] and row['missing_hours']==1


def test_ignored_http_range_is_rejected_without_body_download(monkeypatch):
    from forecast.free_source_fields_v1 import Fetcher
    class Response:
        status=200
        headers={}
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def read(self,n):raise AssertionError('must not read full global file')
    monkeypatch.setattr('urllib.request.urlopen',lambda *a,**k:Response())
    f=Fetcher(dict(max_requests=1,max_wall_seconds=30,max_download_bytes=1000,request_timeout_seconds=1))
    with pytest.raises(ValueError,match='range'):f.get('https://example.test/field',byte_range=(0,99))
    with pytest.raises(ValueError,match='budget'):f.get('https://example.test/field')


def test_coordinate_change_has_new_generation_and_keeps_previous_history(tmp_path,monkeypatch):
    from work.capture_free_forecasts_v1 import run
    from datetime import datetime
    now=datetime.now(timezone.utc);cycle=now.replace(hour=now.hour//6*6,minute=0,second=0,microsecond=0)
    def fake(model,cycle,lead,stations,*args):
        return dict(model=model,cycle_utc=cycle.isoformat(),valid_at_utc=cycle.isoformat(),received_at_utc=now.isoformat(),payload_sha256='same_global_file',points={s['icao']:{'temperature_c':s['lat']} for s in stations})
    monkeypatch.setattr('work.capture_free_forecasts_v1.fetch_field',fake)
    plan=dict(shadow_only=True,decision_influence=False,max_requests=1,max_wall_seconds=10,max_download_bytes=1,request_timeout_seconds=1,stations=[dict(icao='X',lat=1.,lon=1.,tz='UTC'),dict(icao='ZSJN',lat=1.,lon=1.,tz='UTC')])
    a=run(plan,tmp_path/'latest.json',tmp_path/'cache',cycle,['gfs'],0)
    plan['stations'][0]['lat']=2.
    b=run(plan,tmp_path/'latest.json',tmp_path/'cache',cycle,['gfs'],0)
    assert a['generation']!=b['generation'] and a['scope_sha256']!=b['scope_sha256']
    assert a['station_count']==b['station_count']==1
    assert len(list((tmp_path/'history').glob('*.json')))==2
