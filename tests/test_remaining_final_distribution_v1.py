import pytest
from core.remaining_final_distribution_v1 import build

B=[{'bucket_label':str(i),'interval_c':{'low':lo,'high':hi}} for i,(lo,hi) in enumerate([(None,18.5),(18.5,19.5),(19.5,None)])]
def run(**kw):return build(**({'buckets':B,'achieved_max_c':19.,'future_peaks_c':[17.],'residual_std_c':1.}|kw))
def test_cooling_keeps_night_max_and_reheating_tail():
 r=run();assert r['rows'][0]['yes_probability']==0
 assert r['rows'][1]['yes_probability']>.99
 assert 0<r['rows'][2]['yes_probability']<.01
 assert r['probability_mass']==pytest.approx(1)
 assert not r['decision_influence']
def test_reheating_changes_distribution():
 assert run(future_peaks_c=[21.])['rows'][2]['yes_probability']>.9
def test_boundary_atom_belongs_to_upper_bucket():
 r=run(achieved_max_c=19.5)
 assert [x['yes_probability'] for x in r['rows']]==[0,0,1]
def test_native_fahrenheit_intervals():
 c=lambda f:(f-32)*5/9
 bs=[{'bucket_label':'below','interval_c':{'low':None,'high':c(89.5)}},{'bucket_label':'90','interval_c':{'low':c(89.5),'high':c(90.5)}},{'bucket_label':'above','interval_c':{'low':c(90.5),'high':None}}]
 r=run(buckets=bs,achieved_max_c=c(90),future_peaks_c=[c(85)])
 assert r['rows'][0]['yes_probability']==0
 assert r['probability_mass']==pytest.approx(1)
@pytest.mark.parametrize('kw',[{'achieved_max_c':None},{'residual_std_c':0},{'future_peaks_c':[]},{'future_peaks_c':[float('nan')]},{'buckets':B[:-1]}])
def test_invalid_inputs_unavailable(kw):assert run(**kw)['status']=='UNAVAILABLE'
def test_yes_no_complements():
 for r in run()['rows']:assert r['yes_probability']+r['no_probability']==1

from core.remaining_final_distribution_v1 import evaluate_event
from datetime import datetime,timedelta,timezone
from zoneinfo import ZoneInfo

@pytest.mark.parametrize('station,zone', [('KAUS','America/Chicago'),('HKO','Asia/Hong_Kong'),('LTFM','Europe/Istanbul'),('KSEA','America/Los_Angeles'),('LFPB','Europe/Paris'),('CYYZ','America/Toronto'),('MMMX','America/Mexico_City'),('FACT','Africa/Johannesburg'),('ZGSZ','Asia/Shanghai'),('SBGR','America/Sao_Paulo'),('LTAC','Europe/Istanbul')])
def test_common_adapter_all_eleven(station,zone):
 now=datetime(2026,9,12,22,tzinfo=ZoneInfo(zone)).astimezone(timezone.utc)
 observed=now-timedelta(minutes=5);received=now-timedelta(minutes=4)
 e=dict(icao=station,local_date='2026-09-12',event_slug=station+'-day',weather=dict(running_daily_max_c=19,current_observation=dict(station=station,source='fixture',temperature_c=17,observation_utc=observed.isoformat(),received_at_utc=received.isoformat())),final_bucket_probabilities={'rows':B})
 start=now-timedelta(hours=12)
 forecasts=[dict(station=station,local_date=e['local_date'],model=m,cycle_utc=start.isoformat(),received_at_utc=(now-timedelta(hours=1)).isoformat(),curve=[dict(valid_at_utc=(start+timedelta(hours=h)).isoformat(),received_at_utc=(now-timedelta(hours=1)).isoformat(),temperature_c=17) for h in range(37)]) for m in ('gfs','icon')]
 ctx=dict(status='EVIDENCE_LOADED',station=station,local_date=e['local_date'],event_slug=e['event_slug'],source_report_generated_at=(now-timedelta(minutes=1)).isoformat(),forecasts=forecasts)
 r=evaluate_event(e,ctx,as_of=now.isoformat(),residual_std_c=1)
 assert r['status']=='SHADOW_SENSITIVITY_ONLY'
 assert r['rows'][1]['yes_probability']>.99
 assert not r['decision_influence']
 ctx['source_report_generated_at']=(now+timedelta(seconds=1)).isoformat()
 assert evaluate_event(e,ctx,as_of=now.isoformat(),residual_std_c=1)['reason']=='CONTEXT_CLOCK_INVALID'
 ctx['source_report_generated_at']=received.isoformat();ctx['local_date']='2026-09-11'
 assert evaluate_event(e,ctx,as_of=now.isoformat(),residual_std_c=1)['reason']=='CONTEXT_IDENTITY_MISMATCH'
