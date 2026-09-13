import json
from datetime import datetime, timedelta, timezone

from work import capture_exact_calibration_history_v3 as collector
from work.exact_boundary_source_archive_v2 import load_receipt


def test_retains_full_distribution_and_separates_pre_activation(tmp_path,monkeypatch):
    clock=datetime.now(timezone.utc)
    monkeypatch.setattr(collector,'now',lambda:clock)
    payloads={
        'forecast':dict(schema_version='atomic_probability_passport_v1',generated_at_utc=(clock-timedelta(minutes=1)).isoformat(),
                        events=[dict(icao='TEST',probability_surface={'rows':[{'probability':.2},{'probability':.8}]})]),
        'rules':{'rows':[]},'closeouts':{'passports':{}},
    }
    def fetch(kind,path):
        path.write_text(json.dumps(payloads[kind]));return 'fixture:'+kind
    first=collector.collect_once(tmp_path,fetch)
    assert first['status']=='CAPTURED'
    assert not first['forecast_fresh_post_activation']
    state=json.loads((tmp_path/'state.json').read_text())
    receipt=state['cycles'][0]['sources']['forecast']['source_receipt']
    _,raw=load_receipt(tmp_path/'primary_archive',receipt['source_sha256'])
    assert json.loads(raw)==payloads['forecast']
    assert 'positions' not in state
    assert state['entry_authorized'] is False
    assert state['orders_sent'] is False
    clock+=timedelta(minutes=10)
    payloads['forecast']['generated_at_utc']=clock.isoformat()
    second=collector.collect_once(tmp_path,fetch)
    assert second['forecast_fresh_post_activation']
    assert second['cycles']==2


def test_partial_failure_preserves_good_sources_and_original_bytes(tmp_path):
    def fetch(kind,path):
        if kind=='forecast':
            raise OSError('missing snapshot')
        path.write_text(json.dumps({'rows':[]} if kind=='rules' else {'passports':{}}))
        return 'fixture'
    result=collector.collect_once(tmp_path,fetch)
    assert result['status']=='PARTIAL_CAPTURE'
    assert set(result['sources'])=={'rules','closeouts'}
    assert not result['forecast_fresh_post_activation']


def test_stops_at_fixed_collection_deadline(tmp_path,monkeypatch):
    clock=datetime.now(timezone.utc)
    monkeypatch.setattr(collector,'now',lambda:clock)
    def fetch(kind,path):
        path.write_text(json.dumps({'schema_version':'atomic_probability_passport_v1','events':[]} if kind=='forecast' else {'rows':[]} if kind=='rules' else {'passports':{}}))
        return 'fixture'
    collector.collect_once(tmp_path,fetch)
    clock+=timedelta(days=7)
    def forbidden(*args):
        raise AssertionError('fetch after deadline')
    assert collector.collect_once(tmp_path,forbidden)['status']=='COLLECTION_LIMIT_REACHED'
