from copy import deepcopy
from datetime import datetime,timezone
import gzip
import hashlib
import http.client
import json
from pathlib import Path
import sqlite3
import threading

import pytest

from core.bounded_public_metar_reads_v1 import MetarReads
from core.free_forecast_pair_v1 import pack,unpack
from core.free_market_model_v2 import fingerprint
from core.free_metar_observations_v1 import query_url
from work.collect_free_metar_intraday_v1 import (run,phase_key,expanded,initialize,read_input,save,import_rules,rule_fresh)
from test_free_metar_intraday_v1 import prepared,metar,AT,STATION,P
from test_native_intraday_inputs_v1 import exact_bundle

ROOT=Path(__file__).resolve().parents[1]
CP=json.loads((ROOT/'config/free_metar_collection_v1.json').read_bytes())


def fixture(tmp_path):
    root=tmp_path/'root';(root/'config').mkdir(parents=True);inputs=tmp_path/'inputs';inputs.mkdir()
    for name in ['free_metar_intraday_v1.json','free_metar_collection_v1.json']:
        (root/'config'/name).write_bytes((ROOT/'config'/name).read_bytes())
    ready,event,rule=prepared();plan={'stations':[STATION]};scope=fingerprint(plan['stations'])
    base,_=unpack(exact_bundle()[2],AT);direct=json.loads(base['direct']);aligned=json.loads(base['aligned'])
    direct['rows']=ready['products']['direct']['rows'];direct['scope_sha256']=scope
    aligned['scope_sha256']=scope
    for row in aligned['rows']:row['station']='LTAC'
    dr=json.dumps(direct,sort_keys=True).encode();aligned['base_payload_sha256']=hashlib.sha256(dr).hexdigest()
    pair=json.dumps(pack(dr,json.dumps(aligned,sort_keys=True).encode(),'2026-09-08T13:30:00Z'),sort_keys=True).encode()
    passport=dict(events=list(ready['passport_events'].values()),capture_generation_id='g1',generated_at_utc=AT)
    raw={'passport':json.dumps(passport).encode(),'plan':json.dumps(plan).encode(),'pair':pair}
    native=dict(ready['native'],model_identity=P['source_model_identity'],evaluation_mode='prospective_shadow',shadow_only=True,
        decision_influence=False,live_trading_allowed=False,input_sha256={('forecast_pair' if k=='pair' else k):hashlib.sha256(v).hexdigest() for k,v in raw.items()})
    raw['native']=json.dumps(native).encode()
    for name,body in raw.items():(inputs/(name+'.json')).write_bytes(body)
    (inputs/'rules.json').write_text(json.dumps({event['event_slug']:rule}))
    body=json.dumps([metar(h,22 if h==13 else 16) for h in range(15)]).encode()
    receipt=dict(url=query_url(['LTAC'],26),request_started_at_utc=AT,received_at_utc=AT,http_status=200,sha256=hashlib.sha256(body).hexdigest())
    (inputs/'metar_000.json').write_bytes(body)
    (inputs/'metar_entries.json').write_text(json.dumps([dict(file='metar_000.json',station_ids=['LTAC'],hours=26,receipt=receipt)]))
    return root,inputs,tmp_path/'out',event


def test_first_hour_prediction_and_raw_inputs_are_immutable(tmp_path):
    root,inputs,out,event=fixture(tmp_path);first=run(root,out,inputs,AT)
    assert first['status']=='OK' and first['new_cases']==1 and first['new_cases_without_full_day']==1
    assert first['metar_http_requests']==first['gamma_http_requests']==0
    with sqlite3.connect(out/'evidence.sqlite') as db:
        original=db.execute('SELECT body FROM cases').fetchone()[0];row=json.loads(gzip.decompress(original))
        for digest in list(row['input_ids'].values())+list(row['code_ids'].values()):read_input(db,digest,16000000)
        assert len(row['prediction']['contracts'])==4
        assert row['evaluation_mode']=='offline_replay' and row['prediction']['outcome'] is None
        old_inputs=db.execute('SELECT COUNT(*) FROM inputs').fetchone()[0]
    second=run(root,out,inputs,'2026-09-08T14:07:00+00:00')
    assert second['new_cases']==0 and second['stored_cases']==1
    with sqlite3.connect(out/'evidence.sqlite') as db:
        assert db.execute('SELECT body FROM cases').fetchone()[0]==original
        assert db.execute('SELECT COUNT(*) FROM inputs').fetchone()[0]==old_inputs
    assert phase_key('x',event,AT)==phase_key('x',event,'2026-09-08T14:59:00Z')
    assert phase_key('x',event,AT)!=phase_key('x',event,'2026-09-08T15:00:00Z')
    from work.replay_free_metar_intraday_v1 import replay
    result=replay(out/'evidence.sqlite')
    assert result['cases']==1 and result['contract_probabilities']==16 and result['network_requests']==0


def test_replay_rejects_changed_prediction_and_future_receipt(tmp_path):
    from work.replay_free_metar_intraday_v1 import replay
    root,inputs,out,_=fixture(tmp_path);run(root,out,inputs,AT)
    with sqlite3.connect(out/'evidence.sqlite') as db:
        key,blob=db.execute('SELECT id,body FROM cases').fetchone();row=json.loads(gzip.decompress(blob))
        row['prediction']['contracts'][0]['probabilities']['decayed_current_bias']=.9
        db.execute('UPDATE cases SET body=? WHERE id=?',(gzip.compress(json.dumps(row).encode()),key))
    with pytest.raises(ValueError,match='prediction_changed'):replay(out/'evidence.sqlite')
    with sqlite3.connect(out/'evidence.sqlite') as db:
        row=json.loads(gzip.decompress(blob));row['metar_entry']['receipt']['received_at_utc']='2026-09-09T00:00:00Z'
        db.execute('UPDATE cases SET body=? WHERE id=?',(gzip.compress(json.dumps(row).encode()),key))
    with pytest.raises(ValueError,match='clock_or_status'):replay(out/'evidence.sqlite')


@pytest.mark.parametrize('failure',['rule','weather','forecast'])
def test_missing_or_corrupt_inputs_never_create_predictions(tmp_path,failure):
    root,inputs,out,_=fixture(tmp_path)
    if failure=='rule':(inputs/'rules.json').write_text('{}')
    if failure=='weather':(inputs/'metar_entries.json').write_text('[]')
    if failure=='forecast':(inputs/'pair.json').write_bytes((inputs/'pair.json').read_bytes()+b' ')
    result=run(root,out,inputs,AT)
    assert result['stored_cases']==result['new_cases']==0
    assert result['status']=='COLLECTION_UNAVAILABLE' if failure=='forecast' else result['rejections']


def test_duplicate_weather_source_does_not_partially_commit_cases(tmp_path):
    root,inputs,out,_=fixture(tmp_path);entries=json.loads((inputs/'metar_entries.json').read_bytes())
    (inputs/'metar_entries.json').write_text(json.dumps(entries+entries))
    result=run(root,out,inputs,AT)
    assert result['status']=='COLLECTION_UNAVAILABLE' and result['stored_cases']==result['input_objects']==0


def test_changed_policy_refuses_original_journal_without_altering_it(tmp_path):
    root,inputs,out,_=fixture(tmp_path);run(root,out,inputs,AT);before=(out/'evidence.sqlite').read_bytes()
    path=root/'config/free_metar_collection_v1.json';p=json.loads(path.read_bytes());p['max_cases_per_run']=59;path.write_text(json.dumps(p))
    with pytest.raises(ValueError,match='use_new_journal'):run(root,out,inputs,AT)
    assert (out/'evidence.sqlite').read_bytes()==before


def test_foreign_database_and_expansion_are_refused(tmp_path):
    path=tmp_path/'foreign.sqlite'
    with sqlite3.connect(path) as db:db.execute('CREATE TABLE other(x TEXT)')
    before=path.read_bytes()
    with sqlite3.connect(path) as db:
        with pytest.raises(ValueError,match='foreign_database'):initialize(db,'i','m',CP,{},'offline_replay')
    assert path.read_bytes()==before
    with pytest.raises(ValueError,match='expansion_limit'):expanded(gzip.compress(b'x'*100),99)


def test_case_limit_and_storage_tampering_are_explicit(tmp_path):
    root,inputs,out,_=fixture(tmp_path)
    p=dict(CP,max_stored_cases=1);(root/'config/free_metar_collection_v1.json').write_text(json.dumps(p))
    assert run(root,out,inputs,AT)['stored_cases']==1
    result=run(root,out,inputs,AT)
    assert result['status']=='COLLECTION_UNAVAILABLE' and 'case_limit' in result['error']
    with sqlite3.connect(out/'evidence.sqlite') as db:
        digest=save(db,b'expected','test');db.execute('UPDATE inputs SET body=? WHERE sha=?',(gzip.compress(b'wrong'),digest))
        with pytest.raises(ValueError,match='input_changed'):read_input(db,digest,100)


def test_live_collector_cannot_be_given_a_historical_clock(tmp_path):
    with pytest.raises(ValueError,match='input_and_clock'):run(tmp_path,tmp_path/'out',None,AT)


def test_shared_metadata_import_is_read_only_and_binds_url_and_receipt(tmp_path):
    _,event,rule=prepared();source=tmp_path/'source.sqlite'
    with sqlite3.connect(source) as db:
        db.executescript('CREATE TABLE inputs(sha TEXT,body BLOB); CREATE TABLE metadata(slug TEXT,sha TEXT,receipt TEXT);')
        digest=rule['receipt']['sha256'];db.execute('INSERT INTO inputs VALUES(?,?)',(digest,gzip.compress(rule['body_utf8'].encode())))
        db.execute('INSERT INTO metadata VALUES(?,?,?)',(event['event_slug'],digest,json.dumps(rule['receipt'])))
    before=source.read_bytes()
    with sqlite3.connect(tmp_path/'dest.sqlite') as db:
        initialize(db,'i','m',CP,{},'offline_replay')
        assert import_rules(source,db,[event['event_slug']],AT,CP,P)['imported']==1
    assert source.read_bytes()==before
    wrong=deepcopy(rule);wrong['receipt']['url']='https://example.com'
    assert not rule_fresh(event['event_slug'],wrong,AT,CP,P)
    wrong=deepcopy(rule);wrong['receipt']['received_at_utc']='2026-09-08T15:00:00Z'
    assert not rule_fresh(event['event_slug'],wrong,AT,CP,P)


class Response:
    def __init__(self,url,raw=b'[]',status=200,encoding='identity',error=None):
        self.url=url;self.raw=raw;self.status=status;self.headers={'Content-Encoding':encoding};self.error=error
    def __enter__(self):return self
    def __exit__(self,*args):return False
    def geturl(self):return self.url
    def read(self,n):
        if self.error:raise self.error
        value=self.raw[:n];self.raw=self.raw[n:];return value


def test_metar_public_get_success_records_actual_receipt(monkeypatch):
    reader=MetarReads(CP);requests=[]
    def open_(request,timeout):
        requests.append(request);return Response(request.full_url)
    monkeypatch.setattr(reader,'_open',open_)
    result=reader.fetch(['LTAC'])
    assert result['status']=='OK' and result['raw']==b'[]'
    assert reader.requests==1 and reader.bytes==reader.observed_bytes==2 and reader.reserved_bytes==0
    assert requests[0].get_method()=='GET' and 'Authorization' not in requests[0].headers
    assert result['receipt']['sha256']==hashlib.sha256(b'[]').hexdigest()


@pytest.mark.parametrize('failure',['partial','oversize','redirect','encoding','status'])
def test_metar_failed_read_reserves_and_charges_body_without_fake_success(monkeypatch,failure):
    reader=MetarReads(dict(CP,max_metar_response_bytes=20))
    def open_(request,timeout):
        return Response('https://example.invalid' if failure=='redirect' else request.full_url,
            raw=b'x'*100 if failure=='oversize' else b'[]',status=503 if failure=='status' else 200,
            encoding='gzip' if failure=='encoding' else 'identity',
            error=http.client.IncompleteRead(b'123',8) if failure=='partial' else None)
    monkeypatch.setattr(reader,'_open',open_);result=reader.fetch(['LTAC'])
    assert result['status']=='ERROR' and 'raw' not in result
    assert reader.bytes==21 and reader.reserved_bytes==0
    assert result['receipt']['response_body_charge_is_upper_bound']==(failure!='oversize')


def test_parallel_requests_cannot_overspend_shared_reservations(monkeypatch):
    reader=MetarReads(dict(CP,max_metar_requests=4,max_metar_response_bytes=20,max_metar_total_bytes=42))
    barrier=threading.Barrier(2)
    def open_(request,timeout):barrier.wait(timeout=2);return Response(request.full_url,error=OSError('interrupted'))
    monkeypatch.setattr(reader,'_open',open_)
    results=reader.batch([['LTAC'],['LTFM'],['EGLC'],['EHAM']])
    assert len(results)==4 and all(r['status']=='ERROR' for r in results.values())
    assert reader.requests==2 and reader.bytes==42 and reader.reserved_bytes==0
