import json
from datetime import datetime,timezone
from work import freeze_exact_shadow_comparison_v3 as shadow


def test_no_retroactive_candidate_and_new_candidate_frozen_once(tmp_path,monkeypatch):
    (tmp_path/'state.json').write_text(json.dumps({'cycles':[]}))
    first=shadow.freeze(tmp_path)
    assert first['frozen_predictions']==0
    generated=datetime.now(timezone.utc).isoformat()
    payload={'generated_at_utc':generated,'events':[{'icao':'TEST','local_date':'2026-09-07','probability_surface':{'rows':[{'interval_c':{'low':None,'high':None},'probability':1}]}}]}
    monkeypatch.setattr(shadow,'load_receipt',lambda *a:({},json.dumps(payload).encode()))
    candidate=dict(station='TEST',local_date='2026-09-07',application_status='APPLIED',adjustment={'local_hour':14},candidate={'rows':[]})
    monkeypatch.setattr(shadow,'build_report',lambda *a,**kw:{'events':[candidate]})
    (tmp_path/'state.json').write_text(json.dumps({'cycles':[{'sources':{'forecast':{'source_receipt':{'source_sha256':'hash'}}}}]}))
    second=shadow.freeze(tmp_path);original=(tmp_path/'shadow_comparison/state.json').read_bytes()
    assert second['frozen_predictions']==1
    shadow.freeze(tmp_path)
    assert (tmp_path/'shadow_comparison/state.json').read_bytes()==original
    assert second['entry_authorized'] is False
    assert second['confidence']=='UNCALIBRATED'


def test_pre_protocol_forecast_excluded(tmp_path,monkeypatch):
    (tmp_path/'state.json').write_text(json.dumps({'cycles':[]}));shadow.freeze(tmp_path)
    monkeypatch.setattr(shadow,'load_receipt',lambda *a:({},json.dumps({'generated_at_utc':'2000-01-01T00:00:00Z'}).encode()))
    (tmp_path/'state.json').write_text(json.dumps({'cycles':[{'sources':{'forecast':{'source_receipt':{'source_sha256':'old'}}}}]}))
    result=shadow.freeze(tmp_path)
    assert result['frozen_predictions']==0
    assert result['exclusions']['PRE_PROTOCOL_OR_STALE_INPUT']==1
