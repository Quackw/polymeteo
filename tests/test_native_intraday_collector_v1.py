from copy import deepcopy
import gzip
import hashlib
import json
from pathlib import Path
import sqlite3

import pytest

from core.causal_weather_cases_v1 import fingerprint
from core.native_intraday_inputs_v1 import make_case
from work.collect_native_intraday_inputs_v1 import decompress,initialize,run
from test_native_intraday_inputs_v1 import exact_bundle,policy,prepared_fixture
from test_intraday_source_analog_snapshot_v1 import bundle


def fixture(tmp_path):
    root=tmp_path/'root';config=root/'config';config.mkdir(parents=True)
    inputs=tmp_path/'inputs';inputs.mkdir();output=tmp_path/'output'
    args=exact_bundle();_,_,_,rules,_,_,_=bundle()
    for name,raw in zip(['native','passport','pair','plan'],args[:4]):(inputs/(name+'.json')).write_bytes(raw)
    (inputs/'rules.json').write_text(json.dumps(rules))
    (config/'native_intraday_collection_v1.json').write_text(json.dumps(args[5]))
    (config/'causal_weather_dataset_v1.json').write_text(json.dumps(args[4]))
    return root,inputs,output,args[-1]


def test_offline_collection_is_immutable_on_same_phase_and_replays_inputs(tmp_path):
    root,inputs,output,at=fixture(tmp_path)
    first=run(root,output,inputs,at)
    assert first['status']=='OK' and first['new_cases']==1 and first['http_requests']==0
    with sqlite3.connect(output/'evidence.sqlite') as db:
        original=db.execute('SELECT body FROM cases').fetchone()[0];row=json.loads(gzip.decompress(original))
        for kind,digest in row['input_ids'].items():
            raw=gzip.decompress(db.execute('SELECT body FROM inputs WHERE sha=?',(digest,)).fetchone()[0])
            assert hashlib.sha256(raw).hexdigest()==digest
        assert row['evaluation_mode']=='offline_replay' and row['predictions']=={} and row['outcome'] is None
    second=run(root,output,inputs,at)
    assert second['new_cases']==0 and second['stored_cases']==1 and second['http_requests']==0
    with sqlite3.connect(output/'evidence.sqlite') as db:assert db.execute('SELECT body FROM cases').fetchone()[0]==original


def test_missing_rule_records_retry_without_fake_source_or_case(tmp_path):
    root,inputs,output,at=fixture(tmp_path);(inputs/'rules.json').write_text('{}')
    result=run(root,output,inputs,at)
    assert result['stored_cases']==0 and result['attempt_status_counts']=={'RETRY_METADATA':1}
    assert result['rejections']=={'primary_rule_pending':1}


def test_bad_source_is_recorded_once_per_phase_and_not_retried_as_new_case(tmp_path):
    root,inputs,output,at=fixture(tmp_path);rules=json.loads((inputs/'rules.json').read_text())
    gamma=json.loads(rules['test']['body_utf8']);gamma['resolutionSource']='https://example.invalid/unmapped'
    raw=json.dumps(gamma);rules['test']['body_utf8']=raw;rules['test']['receipt']['sha256']=hashlib.sha256(raw.encode()).hexdigest()
    (inputs/'rules.json').write_text(json.dumps(rules))
    result=run(root,output,inputs,at)
    assert result['stored_cases']==0 and result['attempt_status_counts']=={'REJECTED_CASE':1}
    again=run(root,output,inputs,at)
    assert again['pending_events']==0
    with sqlite3.connect(output/'evidence.sqlite') as db:assert db.execute('SELECT count FROM attempts').fetchone()[0]==1


def test_policy_change_refuses_to_reuse_or_mutate_existing_journal(tmp_path):
    root,inputs,output,at=fixture(tmp_path);run(root,output,inputs,at)
    database=output/'evidence.sqlite';before=database.read_bytes()
    path=root/'config/native_intraday_collection_v1.json';p=json.loads(path.read_bytes());p['max_rule_age_seconds']=1800;path.write_text(json.dumps(p))
    with pytest.raises(ValueError,match='use_new_journal'):run(root,output,inputs,at)
    assert database.read_bytes()==before


def test_unrelated_database_is_not_given_collector_tables(tmp_path):
    path=tmp_path/'foreign.sqlite'
    with sqlite3.connect(path) as db:db.execute('CREATE TABLE existing(value TEXT)')
    before=path.read_bytes()
    with sqlite3.connect(path) as db:
        with pytest.raises(ValueError,match='noncollector'):initialize(db,'i',policy(),{},'offline_replay')
    assert path.read_bytes()==before


def test_bad_exact_input_never_gets_a_case(tmp_path):
    root,inputs,output,at=fixture(tmp_path);(inputs/'passport.json').write_bytes((inputs/'passport.json').read_bytes()+b' ')
    result=run(root,output,inputs,at)
    assert result['status']=='COLLECTION_UNAVAILABLE' and result['stored_cases']==0 and result['input_objects']==0


def test_expansion_is_bounded_and_no_lone_historical_time_is_accepted(tmp_path):
    with pytest.raises(ValueError,match='expanded_input_size'):decompress(gzip.compress(b'x'*100),99)
    root,inputs,output,at=fixture(tmp_path)
    with pytest.raises(ValueError,match='offline_directory'):run(root,output,None,at)


def test_old_probability_is_preserved_when_native_full_day_is_unavailable():
    prepared,event,rule=prepared_fixture();source=next(iter(prepared['passport_events'].values()))
    source['probability_surface']={'rows':[dict(bucket_label=q['bucket_label'],interval_c=q['bucket_interval_c'],probability=.125) for q in source['market_ladder']]}
    event.update(status='unavailable',reason='hourly_anchor_missing',contracts=[])
    row=make_case(prepared,event,rule,policy(),'i','2026-09-08T14:06:00Z')
    assert all(c['native_probabilities'] is None and c['saved_current_probability']==.125 for c in row['contracts'])
