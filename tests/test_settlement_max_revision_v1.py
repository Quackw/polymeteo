from copy import deepcopy
from core.settlement_max_revision_v1 import revise

def fixtures():
 c=dict(event_slug='case',station='KSEA',day='2026-09-07',unit='F',timezone='America/Los_Angeles',family='NOAA_WRH',received_at='2026-09-07T08:00:00Z',rule_sha256='rule',allowed_cutoff_kinds=['next_day_row'])
 s={k:c[k] for k in ['event_slug','station','day','unit','timezone','family']}
 s.update(table='hourly_temp',received_at='2026-09-07T23:00:00Z',payload_sha256='one',payload_verified=True,scope_complete=True,rows=[dict(station='KSEA',day=c['day'],observed_at='2026-09-07T22:53:00Z',temperature_native=74)])
 return c,s
AT='2026-09-08T08:00:00Z'
def test_revision_requires_lineage_and_preserves_old_state():
 c,s=fixtures();old=revise(None,s,c,decision_at=AT)['state'];before=deepcopy(old)
 s['payload_sha256']='two';s['rows'][0]['temperature_native']=71
 assert revise(old,s,c,decision_at=AT)['status']=='BLOCKED'
 s['supersedes_sha256']='one';r=revise(old,s,c,decision_at=AT)
 assert r['state']['max_native']==71 and old==before

def test_partial_snapshot_cannot_erase_high():
 c,s=fixtures();s['scope_complete']=False
 assert revise(None,s,c,decision_at=AT)['reason']=='incomplete_snapshot'

def test_wrong_table_and_station_and_local_day():
 for field,value in [('table','omo'),('station','KBKF')]:
  c,s=fixtures();s[field]=value;assert revise(None,s,c,decision_at=AT)['status']=='BLOCKED'
 c,s=fixtures();s['rows'][0]['observed_at']='2026-09-07T00:00:00Z'
 assert revise(None,s,c,decision_at=AT)['reason']=='row_clock_mismatch'

def test_final_prevents_later_revision():
 c,s=fixtures();s['finalized']=True;s['cutoff']=dict(kind='next_day_row',received_at=AT,evidence_sha256='cutoff')
 r=revise(None,s,c,decision_at=AT);assert r['status']=='FINAL'
 s['payload_sha256']='two';s['supersedes_sha256']='one';s['rows'][0]['temperature_native']=71
 assert revise(r['state'],s,c,decision_at=AT)['reason']=='final_already_locked'

def test_hko_first_published_only():
 c,s=fixtures();c.update(station='HKO',family='HKO',unit='C',timezone='Asia/Hong_Kong');s.update({k:c[k] for k in ['station','family','unit','timezone']});s['table']='daily_extract_absolute_max';s['rows']=[dict(station='HKO',day=c['day'],temperature_native=32.1,published_at=s['received_at'])]
 assert revise(None,s,c,decision_at=AT)['status']=='BLOCKED'
 s.update(finalized=True,first_publication_verified=True)
 assert revise(None,s,c,decision_at=AT)['status']=='FINAL'

def test_wu_summary_is_not_daily_observations():
 c,s=fixtures();c['family']=s['family']='WU';s['table']='day_high_low'
 assert revise(None,s,c,decision_at=AT)['reason']=='wrong_source_or_table'
 s['table']='daily_observations';assert revise(None,s,c,decision_at=AT)['status']=='PROVISIONAL'

def test_future_or_empty_does_not_fabricate_result():
 c,s=fixtures();s['rows']=[];assert revise(None,s,c,decision_at=AT)['reason']=='empty_is_not_zero'
 c,s=fixtures();s['received_at']='2027-01-01T00:00:00Z';assert revise(None,s,c,decision_at=AT)['reason']=='snapshot_after_decision'
