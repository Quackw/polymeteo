import json
from datetime import datetime, timezone
from unittest.mock import patch
from core.research_airport_scope_v1 import CANDIDATE_ZONES, CONTEXT_ZONES, ACTIVE_ZONES
from core.heating_observation_overlay_v1 import apply
from work import capture_us_official_sources as collector


def test_one_awc_request_candidates_never_enter_us_maximum_or_nws():
    calls=[]
    def request(url,timeout):
        calls.append(url)
        if 'aviationweather' in url:
            assert all(s in url for s in CONTEXT_ZONES)
            return [dict(icaoId=s,obsTime=1789225200,temp=26,rawOb=f'{s} 121500Z 22009KT 9999 BKN035 26/12 Q1015') for s in CONTEXT_ZONES]
        assert '/KATL/' in url
        return {'properties':{}}
    with patch.object(collector,'request_json',request):raw,errors=collector.fetch_sources(['KATL'],1)
    assert set(raw)=={'KATL','_airport_context'}
    assert set(raw['_airport_context'])==set(CONTEXT_ZONES)
    assert len(calls)==2 and errors=={'synoptic':'missing_token'}
    assert len(ACTIVE_ZONES)==10 and not set(CANDIDATE_ZONES)&set(ACTIVE_ZONES)


def test_all_candidate_bound_reports_reach_overlay_without_rewriting_maxima():
    sources={'context_rows':[]};p={'events':[]}
    for s in CANDIDATE_ZONES:
        row=dict(station=s,local_date='2026-09-12',airport_context=dict(station=s,source='aviationweather_metar',temperature_c=26,observation_utc='2026-09-12T15:00:00+00:00',received_at_utc='2026-09-12T15:01:00+00:00',raw_observation=f'{s} 121500Z 22009KT 9999 BKN035 26/12 Q1015'))
        sources['context_rows'].append(row)
        p['events'].append(dict(icao=s,local_date='2026-09-12',weather={'running_daily_max_c':30,'official_final_c':29},market_ladder=[{'price':.2}]))
    result,ev=apply(p,sources,'2026-09-12T15:02:00+00:00')
    assert len(ev)==7
    for e in result['events']:
        assert e['weather']['current_observation']['temperature_c']==26
        assert not e['weather']['current_observation']['settlement_authorized']
        assert e['weather']['running_daily_max_c']==30 and e['weather']['official_final_c']==29
        assert e['market_ladder']==[{'price':.2}]
    stale,ev=apply(p,sources,'2026-09-12T15:31:00+00:00')
    assert not ev and stale==p


def test_collector_receipt_is_stable_and_raw_revision_gets_new_receipt(tmp_path):
    raw=dict(source='aviationweather_metar',temp_c=26,observation_utc='2026-09-12T15:00:00+00:00',raw_observation='LFPB 121500Z 22009KT 9999 BKN035 26/12 Q1015',received_at_utc='2026-09-12T15:01:00+00:00')
    def fetch(*args):return {'_airport_context':{'LFPB':dict(raw)}},{}
    def run():
        with patch('sys.argv',['collector','--outputs',str(tmp_path),'--station','KATL']),patch.object(collector,'fetch_sources',fetch):collector.main()
        return json.loads((tmp_path/'us_official_source_snapshot.json').read_text())['context_rows'][0]['airport_context']
    a=run()
    with patch('sys.argv',['collector','--outputs',str(tmp_path),'--station','KATL']),patch.object(collector,'fetch_sources',return_value=({'_airport_context':{}},{'aviationweather':'temporary'})),patch.object(collector,'now_utc',return_value='2026-09-12T15:02:00+00:00'):
        collector.main()
    retained=json.loads((tmp_path/'us_official_source_snapshot.json').read_text())['context_rows'][0]
    assert retained['fetch_status']=='retained_after_missing_response'
    assert retained['airport_context']['received_at_utc']=='2026-09-12T15:01:00+00:00'
    raw['received_at_utc']='2026-09-12T15:03:00+00:00';b=run()
    assert a['received_at_utc']==b['received_at_utc']=='2026-09-12T15:01:00+00:00'
    raw.update(temp_c=25,raw_observation='LFPB 121500Z 22009KT 9999 BKN035 25/12 Q1015 COR')
    assert run()['received_at_utc']=='2026-09-12T15:03:00+00:00'
