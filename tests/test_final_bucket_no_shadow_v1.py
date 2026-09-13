from copy import deepcopy
from datetime import datetime,timezone
import pytest
from core.final_bucket_no_shadow_v1 import evaluate_event,fill
NOW=datetime(2026,9,9,6,0,tzinfo=timezone.utc)

def event():
    return dict(icao='WSSS',local_date='2026-09-09',event_slug='e',capture_generation_id='g',captured_at_utc=NOW.isoformat(),market_unit='C',source_missing=[],
        weather={'heating_inputs':{'fields':{'temperature_c':dict(status='FRESH',station='WSSS',value=32.,observed_at_utc=NOW.isoformat(),received_at_utc=NOW.isoformat())}}},
        final_bucket_probabilities=dict(status='AVAILABLE_RESEARCH',probability_target='FINAL_BUCKET',rows=[dict(bucket_label='32',interval_c={'low':31.5,'high':32.5},yes_probability=.4,no_probability=.6),dict(bucket_label='other',yes_probability=.6,no_probability=.4)]),
        ladder_roles={'current_no':dict(side='NO',event_slug='e',capture_generation_id='g',token_id='n',condition_id='c',fetch_status='ok',received_at_utc=NOW.isoformat(),bucket_label='32',bucket_interval_c={'low':31.5,'high':32.5},order_min_size=5.,asks_top=[{'price':.36,'size':5.}],bids_top=[{'price':.30,'size':5.}])})

def run(e):return evaluate_event(e,NOW,['WSSS','KAUS'])

def test_singapore_min_size_fee_and_no_25_percent_exit():
    r=run(event());assert r['status']=='SHADOW_CANDIDATE'
    assert r['entry']['net_usd']==pytest.approx(1.8576)
    assert r['model_no_probability']==.6
    assert r['financial_position_created'] is False
    assert r['if_already_held']=='HOLD_REVIEW'
    assert r['take_profit_25_percent_rule'] is False


def test_next_reached_rejected():
    e=event();e['final_bucket_probabilities']['probability_target']='NEXT_REACHED'
    assert run(e)['reason']=='NEXT_REACHED_IS_NOT_FINAL_BUCKET'


def test_exact_no_book_identity_required():
    e=event();e['ladder_roles']['current_no']['side']='YES'
    assert run(e)['status']=='BLOCKED'


def test_minimum_size_depth_not_one_dollar_fill():
    e=event();e['ladder_roles']['current_no']['asks_top'][0]['size']=4.99
    assert run(e)['reason']=='INSUFFICIENT_ASK_DEPTH'


def test_stale_temperature_even_if_snapshot_fresh():
    e=event();e['weather']['heating_inputs']['fields']['temperature_c']['observed_at_utc']='2026-09-09T05:00:00Z'
    assert run(e)['reason']=='TEMPERATURE_NOT_FRESH_SAME_STATION'


def test_native_f_interval_never_rounded_to_whole_c():
    e=event();e['market_unit']='F';q=e['final_bucket_probabilities']['rows'][0]
    q['interval_c']={'low':31.3888888889,'high':32.5}
    assert run(e)['reason']=='NATIVE_BUCKET_INTERVAL_MISMATCH'
    e['ladder_roles']['current_no']['bucket_interval_c']=q['interval_c']
    assert run(e)['status']=='SHADOW_CANDIDATE'


def test_exit_requires_real_depth_and_remaining_value():
    e=event();e['ladder_roles']['current_no']['bids_top']=[{'price':.7,'size':5}]
    assert run(e)['if_already_held']=='EXIT_REVIEW'
    e['ladder_roles']['current_no']['bids_top']=[]
    assert run(e)['if_already_held']=='EXIT_BOOK_UNAVAILABLE'


def test_unknown_fee_not_claimed_as_actual():
    assert run(event())['fee_status']=='SCENARIO_NOT_VERIFIED_MARKET_FEE'


def test_probability_mass_and_complement_checked():
    e=event();e['final_bucket_probabilities']['rows'][0]['no_probability']=.8
    assert run(e)['reason']=='NO_NOT_COMPLEMENT_OF_FINAL_YES'
    e=event();e['final_bucket_probabilities']['rows'][0]['yes_probability']=float('nan')
    assert run(e)['reason']=='INVALID_PROBABILITY'


def test_level_fee_is_not_fee_of_average_price():
    r=fill([{'price':.2,'size':2},{'price':.8,'size':3}],5,True)
    assert r['scenario_fee_usd']==pytest.approx(.04)


def test_runner_deduplicates_same_snapshot(tmp_path,monkeypatch):
    import json,sqlite3
    from work import run_final_bucket_no_shadow_v1 as runner
    snapshot=tmp_path/'snapshot.json';snapshot.write_text('{}')
    scope=tmp_path/'scope.json';scope.write_text('{}')
    monkeypatch.setattr(runner,'evaluate',lambda *_:dict(generated_at_utc=NOW.isoformat(),rows=[dict(event_slug='e',status='BLOCKED')]))
    out=tmp_path/'out';runner.run(snapshot,scope,out);runner.run(snapshot,scope,out)
    report=json.loads((out/'latest.json').read_text())
    assert report['total_observations']==1 and report['new_observations']==0
    with sqlite3.connect(out/'journal.sqlite') as db:
        db.execute("UPDATE meta SET v='changed' WHERE k='code'")
    with pytest.raises(ValueError,match='NEW_EXPERIMENT_EPOCH_REQUIRED'):
        runner.run(snapshot,scope,out)
