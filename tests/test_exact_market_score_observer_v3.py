import json
from work import refresh_exact_market_scores_v3 as observer


def setup(tmp_path,monkeypatch,market_date):
    monkeypatch.setattr(observer,'freeze',lambda root:{'frozen_predictions':0})
    monkeypatch.setattr(observer,'evaluate',lambda *a:{'paired_predictions':0})
    state=dict(dataset_id='test',stop_at_utc='2026-09-14T00:00:00Z')
    (tmp_path/'state.json').write_text(json.dumps(state))
    prediction=dict(station='TEST',market_date=market_date,forecast_source_sha256='f',rules_source_sha256='r',decision_at_utc='2026-09-07T10:00:00Z',decision_local='2026-09-07T10:00:00Z')
    monkeypatch.setattr(observer,'build',lambda root:{'rows':[prediction]})
    def load(root,sha):
        obj={'events':[{'icao':'TEST','local_date':market_date,'event_slug':'event'}]} if sha=='f' else {'rows':[{'icao':'TEST','local_date':market_date,'event_slug':'event','configured_timezone':'UTC'}]}
        return {},json.dumps(obj).encode()
    monkeypatch.setattr(observer,'load_receipt',load)
    return (tmp_path/'state.json').read_bytes()


def test_future_market_day_does_not_trigger_network(tmp_path,monkeypatch):
    before=setup(tmp_path,monkeypatch,'9999-01-01')
    def forbidden(*args,**kwargs):
        raise AssertionError('premature request')
    monkeypatch.setattr(observer,'mirror_gamma_event',forbidden)
    r=observer.refresh(tmp_path)
    assert r['requests']==0 and r['status_counts']=={'MARKET_DAY_NOT_FINISHED':1}
    assert (tmp_path/'state.json').read_bytes()==before


def test_request_failure_cannot_create_score_and_is_throttled(tmp_path,monkeypatch):
    setup(tmp_path,monkeypatch,'2000-01-01')
    def fail(*args,**kwargs):
        raise OSError('network unavailable')
    monkeypatch.setattr(observer,'mirror_gamma_event',fail)
    first=observer.refresh(tmp_path);second=observer.refresh(tmp_path)
    assert first['requests']==1 and first['scored_station_days']==0
    assert second['requests']==0
    assert not first['entry_authorized'] and not first['orders_sent']
