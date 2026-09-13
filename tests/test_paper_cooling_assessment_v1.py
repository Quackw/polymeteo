from copy import deepcopy
from datetime import timedelta
import pytest
from tests.test_remaining_heating_state_v1 import inputs,product
from core.paper_cooling_assessment_v1 import assess


def fixture(st='LTAC',values=(32,31.5,31)):
 now,event,history=inputs(st,values);event['event_slug']='event-'+st
 fields=event['weather']['heating_inputs']['fields'];t=fields['temperature_c']
 for name,value in [('cloud_cover_category','BKN'),('wind_speed_knots',10),('wind_direction_deg',270),('dewpoint_c',20)]:
  fields[name]=dict(t,status='FRESH',value=value)
 forecasts=[]
 for model in ('gfs','icon'):
  p=product(now,st);p['model']=model
  for i,row in enumerate(p['curve']):row['temperature_c']=35-i*.1
  forecasts.append(p)
 context=dict(status='EVIDENCE_LOADED',station=st,local_date=event['local_date'],event_slug=event['event_slug'],history=history,forecasts=forecasts,source_report_generated_at=(now-timedelta(seconds=10)).isoformat())
 return now,event,context


@pytest.mark.parametrize('station',['KAUS','HKO','LTFM','KSEA','LFPB','CYYZ','MMMX','FACT','ZGSZ','SBGR','LTAC'])
def test_research_condition_does_not_claim_final_peak_or_calibration(station):
 now,event,context=fixture(station);result=assess(event,context,as_of=now.isoformat())
 assert result['paper_post_peak_condition_met'] is True,result
 assert result['daily_peak_final'] is False and result['calibration_validated'] is False and result['orders_sent'] is False


@pytest.mark.parametrize('values',[(32,31,32),(30,31,32),(31,31,31)])
def test_reheating_warming_or_plateau_cannot_pass(values):
 now,event,context=fixture(values=values)
 assert assess(event,context,as_of=now.isoformat())['paper_post_peak_condition_met'] is False


def test_repeated_poll_does_not_create_sustained_cooling():
 now,event,context=fixture();context['history']=[context['history'][0]]*20
 assert assess(event,context,as_of=now.isoformat())['reason']=='SUSTAINED_COOLING_UNPROVEN'


def test_missing_end_of_day_forecast_blocks_even_with_cooling():
 now,event,context=fixture();context['forecasts'][0]['curve']=context['forecasts'][0]['curve'][:12]
 assert assess(event,context,as_of=now.isoformat())['reason']=='REMAINING_DAY_FORECAST_UNPROVEN'


def test_one_model_reheating_is_not_averaged_away():
 now,event,context=fixture()
 for i,row in enumerate(context['forecasts'][1]['curve']):row['temperature_c']=20+i*.5
 assert assess(event,context,as_of=now.isoformat())['reason']=='REHEATING_POSSIBLE'


def test_stale_current_and_future_context_rejected():
 now,event,context=fixture()
 assert assess(event,context,as_of=(now+timedelta(minutes=26)).isoformat())['reason']=='OBSERVATION_STALE'
 context['source_report_generated_at']=(now+timedelta(seconds=1)).isoformat()
 assert assess(event,context,as_of=now.isoformat())['reason']=='PEAK_CONTEXT_CLOCK_UNPROVEN'


def test_unbound_weather_fields_do_not_become_support():
 now,event,context=fixture()
 for name,row in event['weather']['heating_inputs']['fields'].items():
  if name!='temperature_c':row['station']='OTHER'
 result=assess(event,context,as_of=now.isoformat())
 assert result['paper_post_peak_condition_met'] is False
 assert result['weather_inputs_used']=={}


def test_conflicting_revision_and_other_event_fail():
 now,event,context=fixture();other=deepcopy(context['history'][0]);other['temperature_c']=0;context['history'].append(other)
 assert assess(event,context,as_of=now.isoformat())['paper_post_peak_condition_met'] is False
 context['event_slug']='other'
 assert assess(event,context,as_of=now.isoformat())['reason']=='PEAK_CONTEXT_EVENT_MISMATCH'


def test_weather_context_keeps_existing_freshness_contract():
 now,event,context=fixture()
 later=now+timedelta(minutes=16)
 assert assess(event,context,as_of=later.isoformat())['paper_post_peak_condition_met'] is True
 event['weather']['heating_inputs']['max_age_seconds']=600
 assert assess(event,context,as_of=later.isoformat())['reason']=='WEATHER_CONTEXT_UNAVAILABLE'
