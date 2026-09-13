from datetime import datetime,timezone
from work.build_weather_first_receipt_latency_v1 import summarize

def row(ob,rec,temp=20):return [dict(station='EFHK',current=dict(source='metar',observed_at_utc=ob,received_at_utc=rec,temperature_c=temp))]
def test_repeat_poll_does_not_inflate_first_receipt_and_prior_excluded():
 t=lambda h,m:f'2026-09-09T{h:02}:{m:02}:00+00:00'
 rows=[(t(0,59),None,row(t(0,50),t(0,59))), (t(1,2),None,row(t(0,50),t(1,2))),
 (t(1,23),t(1,24),row(t(1,20),t(1,23))), (t(1,26),t(1,27),row(t(1,20),t(1,26)))]
 r=summarize(rows,datetime(2026,9,9,7,tzinfo=timezone.utc))[0]
 assert r['new_records']==1
 assert r['observation_to_first_receipt']['p50_seconds']==180
 assert r['receipt_to_model']['p50_seconds']==60
 assert r['latest_poll']['received']==t(1,26)
