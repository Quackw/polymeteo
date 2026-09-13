from datetime import datetime,timedelta,timezone
from zoneinfo import ZoneInfo
import hashlib,json
import pytest
from core.legacy_max_origin_v1 import rejection
from core.research_airport_scope_v1 import ZONES

def origin(station,zone,local_day='2026-09-11'):
 t=datetime.fromisoformat(local_day+'T23:53:00').replace(tzinfo=ZoneInfo(zone)).astimezone(timezone.utc)
 raw=f'{station} {t:%d%H%M}Z 00000KT 9999 14/09 Q1010 RMK T01440090'
 ident=hashlib.sha256(json.dumps({'raw':raw},sort_keys=True,separators=(',',':')).encode()).hexdigest()
 return dict(role='day_max_source_observation',scalar_c=14.4,weather_scalar_c=14.4,envelope=dict(kind='raw_metar',payload={'raw':raw,'source':'NOAA txt'},observation_id=ident,received_at=(t+timedelta(minutes=3)).isoformat()))

@pytest.mark.parametrize('station',[s for s in ZONES if s!='HKO'])
def test_wrong_day_origin_is_checked_in_each_airport_timezone(station):
 result=rejection(origin(station,ZONES[station]),legacy_max=14.4,station=station,day='2026-09-12',timezone_name=ZONES[station],cutoff='2026-09-13T12:00:00Z')
 assert result['status']=='REJECTED_PREVIOUS_LOCAL_DAY'
 assert result['proof']['local_date']=='2026-09-11'
 assert result['settlement_authorized'] is False

def test_today_night_is_never_rejected():
 assert rejection(origin('KSEA',ZONES['KSEA'],'2026-09-12'),legacy_max=14.4,station='KSEA',day='2026-09-12',timezone_name=ZONES['KSEA'],cutoff='2026-09-13T12:00:00Z') is None

@pytest.mark.parametrize('legacy',[15,None,True,float('nan')])
def test_unknown_scalar_not_cleared(legacy):
 assert rejection(origin('KSEA',ZONES['KSEA']),legacy_max=legacy,station='KSEA',day='2026-09-12',timezone_name=ZONES['KSEA'],cutoff='2026-09-13T12:00:00Z') is None
