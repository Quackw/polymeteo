"""Synthetic contract tests; fixtures are not evidence of forecast skill."""
from copy import deepcopy
from datetime import datetime,timedelta,timezone
import hashlib
import json
import math
from pathlib import Path

import pytest

from core.free_metar_observations_v1 import decode,observation,query_url,station_day,temperature
from core.free_metar_intraday_v1 import components,predict,prepare
from core.free_market_model_v2 import interval_probability
from test_free_paper_strategies_v2 import sample
from test_native_intraday_inputs_v1 import curve,exact_bundle

ROOT=Path(__file__).resolve().parents[1]
P=json.loads((ROOT/'config/free_metar_intraday_v1.json').read_bytes())
AT='2026-09-08T14:06:00+00:00'
STATION=dict(icao='LTAC',tz='UTC',lat=40.,lon=33.)


def metar(hour=14,temp=16,station='LTAC',minute=0):
    dt=datetime(2026,9,8,hour,minute,tzinfo=timezone.utc)
    return dict(icaoId=station,obsTime=int(dt.timestamp()),receiptTime=(dt+timedelta(minutes=2)).isoformat(),
        reportTime=(dt+timedelta(minutes=30)).isoformat(),temp=temp,lat=40.,lon=33.,qcField=2,
        rawOb=f'METAR {station} {dt:%d%H%M}Z AUTO 10005KT 9999 FEW030 {temp:02d}/10 Q1010')


def product(rows=None,hours=26,at=AT):
    if rows is None:rows=[metar(h,22 if h==13 else 16) for h in range(15)]
    raw=json.dumps(rows).encode();receipt=dict(url=query_url(['LTAC'],hours),request_started_at_utc=at,
        received_at_utc=at,http_status=200,sha256=hashlib.sha256(raw).hexdigest())
    return decode(raw,receipt,{'LTAC':STATION},at,['LTAC'],hours)


def prepared():
    event,gamma,_=sample();event['timezone']='UTC';event['capture_generation_id']='g1';event['status']='unavailable';saved=deepcopy(event['contracts']);event['contracts']=[]
    passport=dict(icao='LTAC',local_date='2026-09-08',event_slug=event['event_slug'],capture_generation_id='g1',market_unit='C',bucket_rule='nearest_integer',market_ladder=[])
    for c in saved:
        quote=dict(c['quote'],side='YES',token_id=c['token_id'],condition_id=c['condition_id'],bucket_label=c['bucket_label'],bucket_interval_c=c['interval_c'])
        passport['market_ladder'].append(quote)
    gfs,forecast=curve();gfs['station']='LTAC';icon=deepcopy(gfs);icon['model']='icon';eu=deepcopy(icon);eu['model']='icon_eu';forecast['rows']=[gfs,icon,eu]
    native=dict(events=[event],capture_generation_id='g1',generated_at_utc=AT)
    ready=dict(native=native,stations={'LTAC':deepcopy(STATION)},passport_events={('LTAC','2026-09-08',event['event_slug']):passport},
        products={'direct':forecast},envelope=dict(pair_id='test-pair',cycle_utc=forecast['cycle_utc']))
    raw=json.dumps(gamma).encode();rule=dict(body_utf8=raw.decode(),receipt=dict(url='https://gamma-api.polymarket.com/events/slug/'+event['event_slug'],
        http_status=200,sha256=hashlib.sha256(raw).hexdigest(),request_started_at_utc=AT,received_at_utc=AT))
    return ready,event,rule


def test_precise_temperature_and_negative_zero_rounding():
    assert temperature('KSEA 080153Z 19/12 RMK AO2 T01940122',19.4)==(19.4,.1,'raw_T_group')
    assert temperature('KSEA 080153Z M00/M02 RMK AO2 T10021021',-.2)[0]==-.2
    assert temperature('KSEA 080153Z 10/ Q1010',10)[0]==10
    with pytest.raises(ValueError,match='raw_decoded'):temperature('KSEA 080153Z 10/05 Q1010',20)


def test_report_time_not_used_as_observation_clock_and_rolling_max_ignored():
    rows=[metar()];rows[0]['maxT24']=45;rows[0]['maxT']=40
    parsed=product(rows);summary=station_day(parsed,STATION,'2026-09-08',AT)
    assert summary['current_c']==16 and summary['sampled_high_water_c']==16
    assert not summary['day_sampling_span_adequate'] and not summary['rolling_maxima_used']
    assert parsed['records'][0]['report_time_is_not_observation_clock']


@pytest.mark.parametrize('field,value,error',[
    ('icaoId','LTFM','station_binding'),('lat',45.,'coordinates_mismatch'),
    ('obsTime',1788866400.2,'epoch_fractional'),('temp',True,'boolean_not_number'),
    ('temp',float('nan'),'nonfinite_number'),('receiptTime','2026-09-09T00:00:00Z','receipt_future'),
    ('rawOb','METAR LTFM 081400Z 10/05 Q1010','raw_station_or_time_missing'),
    ('rawOb','METAR LTAC 081300Z 16/10 Q1010','raw_observation_time_mismatch')])
def test_bad_observation_rejected(field,value,error):
    row=metar();row[field]=value
    with pytest.raises((ValueError,KeyError),match=error):observation(row,STATION,AT)


def test_conflicting_duplicates_only_latest_explicit_correction_is_used():
    a=metar();b=metar(temp=17);b['receiptTime']='2026-09-08T14:03:00+00:00'
    parsed=product([a,b]);assert not parsed['records'] and parsed['rejected']['metar_conflicting_same_time_temperatures']==1
    b['rawOb']=b['rawOb'].replace('AUTO','COR AUTO');parsed=product([a,b])
    assert parsed['records'][0]['temperature_c']==17 and parsed['accepted_correction_groups']==1
    assert len(parsed['records'][0]['version_row_sha256s'])==2


def test_earlier_provider_receipt_does_not_make_an_already_received_report_unusable():
    row=metar();row['receiptTime']='2026-09-08T13:52:00+00:00'
    record=observation(row,STATION,AT)
    assert record['provider_receipt_precedes_observation_tag'] is True
    assert record['provider_minus_observation_seconds']==-480
    assert record['available_at_utc']==AT and record['observed_at_utc']=='2026-09-08T14:00:00+00:00'
    with pytest.raises(ValueError,match='receipt_future'):observation(row,STATION,'2026-09-08T13:59:00+00:00')


def test_response_cap_hash_query_and_future_cutoff():
    rows=[metar()];raw=json.dumps(rows).encode();receipt=dict(url=query_url(['LTAC'],26),request_started_at_utc=AT,received_at_utc=AT,http_status=200,sha256=hashlib.sha256(raw).hexdigest())
    for change,error in [(dict(sha256='bad'),'hash_or_size'),(dict(url=receipt['url']+'&extra=1'),'endpoint_binding'),(dict(http_status=500),'clock_or_status')]:
        with pytest.raises(ValueError,match=error):decode(raw,dict(receipt,**change),{'LTAC':STATION},AT,['LTAC'],26)
    with pytest.raises(ValueError,match='clock_or_status'):decode(raw,receipt,{'LTAC':STATION},'2026-09-08T14:05:00Z',['LTAC'],26)
    with pytest.raises(ValueError,match='truncation'):product([metar()]*400)
    with pytest.raises(ValueError,match='window_limit'):query_url(['LTAC','LTFM','EGLC'],26)


def test_history_filters_local_date_and_exposes_sampling_gaps():
    parsed=product();summary=station_day(parsed,STATION,'2026-09-08',AT)
    assert summary['day_sampling_span_adequate'] and summary['sample_count']==15
    assert summary['sampled_high_water_c']==22 and not summary['official_daily_max_proven']
    parsed['records']=[r for r in parsed['records'] if 'T07:' not in r['observed_at_utc']]
    assert not station_day(parsed,STATION,'2026-09-08',AT)['day_sampling_span_adequate']
    with pytest.raises(ValueError,match='current_local_day'):station_day(product(),STATION,'2026-09-07',AT)
    assert not station_day(product(),STATION,'2026-09-08','2026-09-08T16:00:00Z')['current_fresh']


def test_predict_has_no_wu_dependency_and_preserves_complete_probabilities():
    ready,event,rule=prepared();result=predict(ready,event,product(),rule,P,AT)
    assert set(result['distributions'])==set(P['variants'])
    assert all(abs(v-1)<1e-8 for v in result['probability_mass'].values())
    assert result['native_full_day_status']=='unavailable' and all(c['native_full_probability'] is None for c in result['contracts'])
    assert result['prediction_inputs_include_wu'] is False and result['settlement_floor_applied'] is False
    assert result['actual_orders_sent'] is False and result['economic_eligible'] is False
    parts=result['distributions']['decayed_current_bias']['components']
    assert {c['model']:c['weight'] for c in parts}=={'gfs':.5,'icon':.25,'icon_eu':.25}
    assert parts[0]['applied_bias_c']==pytest.approx(2*math.exp(-9/6))
    assert result['distributions']['observed_max_plus_remaining']['mean_c']==23
    # Different settlement sources can disagree with a METAR sample. A hard
    # zero below the sampled high would be an unsupported certainty claim.
    assert interval_probability({'low':None,'high':22},parts)>0


def test_past_peak_and_unbracketed_observation_do_not_create_forecasts():
    ready,event,rule=prepared();result=predict(ready,event,product(),rule,P,AT);obs=result['observation'];forecasts=result['forecast_inputs']
    bad=deepcopy(forecasts);bad[0]['temperature_at_observation_c']=None
    with pytest.raises(ValueError,match='not_bracketed'):components(bad,obs,P,AT,'decayed_current_bias')
    bad=deepcopy(forecasts);bad[0]['remaining_sampled_peak_at_utc']='2026-09-08T13:00:00Z'
    with pytest.raises(ValueError,match='peak_before'):components(bad,obs,P,AT,'decayed_current_bias')


def test_excluded_family_cannot_influence_ablation():
    ready,event,rule=prepared();result=predict(ready,event,product(),rule,P,AT);obs=result['observation'];forecasts=result['forecast_inputs']
    expected=components(forecasts,obs,P,AT,'noaa_only')
    forecasts[1]['remaining_sampled_max_c']=65;forecasts[1]['temperature_at_observation_c']=-80
    assert components(forecasts,obs,P,AT,'noaa_only')==expected


def test_hko_airport_substitution_and_changed_rules_are_rejected():
    ready,event,rule=prepared();ready['stations']['LTAC']['icao']='HKO'
    with pytest.raises(ValueError,match='hko_requires'):predict(ready,event,product(),rule,P,AT)
    ready,event,rule=prepared();rule['receipt']['sha256']='wrong'
    with pytest.raises(ValueError,match='rule_hash'):predict(ready,event,product(),rule,P,AT)


def test_prepare_binds_exact_pair_and_native_clock():
    args=exact_bundle();values=args[:4]+[P,args[-1]]
    prepare(*values)
    changed=list(values);changed[1]+=b' '
    with pytest.raises(ValueError,match='exact_input'):prepare(*changed)
    changed=list(values);changed[-1]='2026-09-08T15:00:00Z'
    with pytest.raises(ValueError,match='native_age'):prepare(*changed)
