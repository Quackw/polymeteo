from datetime import datetime, timezone
from core.ten_city_paper_admission_v1 import evaluate
from work.run_ten_city_paper_admission_v1 import build

AT=datetime(2026,9,11,12,tzinfo=timezone.utc)
SCOPE={'active_stations':['WSSS'],'live_orders_allowed':False}

def test_empty_input_fails_closed_both_sides():
    for role in ('current_yes','higher_step_1_yes','higher_step_1_no'):
        r=evaluate({},role,SCOPE,None,None,AT)
        assert r['status']=='BLOCKED'
        assert 'CALIBRATION_RELEASE_MISSING_OR_MISMATCH' in r['reasons']
        assert r['orders_sent'] is False

def test_model_boolean_does_not_authorize_paper_money():
    e={'icao':'WSSS','local_date':'2026-09-11','final_bucket_probabilities':{'calibration_validated':True}}
    r=evaluate(e,'current_yes',SCOPE,None,None,AT)
    assert 'CALIBRATION_NOT_VALIDATED' not in r['reasons']
    assert 'CALIBRATION_RELEASE_MISSING_OR_MISMATCH' in r['reasons']
    assert r['status']=='BLOCKED'

def test_current_no_prohibited():
    assert 'UNSUPPORTED_LANE' in evaluate({},'current_no',SCOPE,None,None,AT)['reasons']

def test_old_day_and_other_cohorts_do_not_open():
    snapshot={'events':[{'icao':'WSSS','local_date':'2026-09-10'},{'icao':'KBKF'}]}
    r=build(snapshot,SCOPE,None,AT)
    assert len(r['rows'])==3 and r['admitted']==0 and r['positions_created']==0
    assert all('NOT_CURRENT_LOCAL_DAY' in x['reasons'] for x in r['rows'])


def valid_fixture():
    stamp=AT.isoformat()
    source=dict(icao='WSSS',local_date='2026-09-11',polymarket_resolution_family='WU',market_unit='C',
        contract_hash='hash',event_slug='event',declared_station_code='WSSS',polymarket_station_hint='WSSS',
        event_found=True,settlement_identity_ready=True,settlement_identity_status='MATCH',source_match_status='match',
        contract_fetched_at_utc=stamp)
    book=dict(side='YES',token_id='yes',condition_id='c',event_slug='event',capture_generation_id='g',
        fetch_status='ok',received_at_utc=stamp,order_min_size=5,bucket_label='32',bucket_interval_c={'low':31.5,'high':32.5},
        asks_top=[{'price':.4,'size':5}],bids_top=[{'price':.39,'size':5}])
    event=dict(icao='WSSS',local_date='2026-09-11',captured_at_utc=stamp,event_slug='event',market_unit='C',
        capture_generation_id='g',probability_formula_version='v',weather=dict(
            settlement_source_authority=dict(contract_hash='hash',status='PROVEN'),
            heating_inputs={'fields':{'temperature_c':dict(status='FRESH',station='WSSS',value=32,
                observed_at_utc=stamp,received_at_utc=stamp)}}),
        final_bucket_probabilities=dict(calibration_validated=True,probability_target='FINAL_BUCKET',
            timing_conditioning=dict(status='VALIDATED',station='WSSS',local_date='2026-09-11'),
            rows=[dict(bucket_label='32',interval_c={'low':31.5,'high':32.5},yes_probability=1.)]),
        ladder_roles={'current_yes':book})
    release=dict(status='VALIDATED',artifact_sha256='fixture',formula_version='v',stations=['WSSS'],validated_at_utc=stamp)
    return event,dict(schema_version=1,publication_status='PUBLISHED',rows=[source]),release


def test_positive_fixture_and_exact_unit_guard():
    e,a,r=valid_fixture()
    assert evaluate(e,'current_yes',SCOPE,a,r,AT)['status']=='ADMITTED'
    e['market_unit']='F'
    assert 'SOURCE_AUTHORITY_UNPROVEN' in evaluate(e,'current_yes',SCOPE,a,r,AT)['reasons']


def test_full_entry_does_not_replace_exit_depth():
    e,a,r=valid_fixture();e['ladder_roles']['current_yes']['bids_top'][0]['size']=1
    assert 'EXIT_DEPTH_MISSING' in evaluate(e,'current_yes',SCOPE,a,r,AT)['reasons']


def test_upper_no_is_selected_by_exact_condition_not_label():
    e,a,r=valid_fixture();yes=e['ladder_roles']['current_yes']
    e['ladder_roles']['higher_step_1_yes']=yes
    e['market_ladder']=[dict(yes,side='NO',token_id='no')]
    result=build({'events':[e]},SCOPE,a,AT)
    no=next(x for x in result['rows'] if x['side']=='NO')
    assert no['token_id']=='no'
    assert no['status']=='BLOCKED'  # Still requires validated peak, source max and release.
    e['market_ladder'][0]['condition_id']='other'
    assert next(x for x in build({'events':[e]},SCOPE,a,AT)['rows'] if x['side']=='NO')['token_id'] is None
