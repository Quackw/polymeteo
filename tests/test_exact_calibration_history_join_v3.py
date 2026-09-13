import json
from datetime import datetime,timezone,timedelta

from work import score_exact_calibration_history_v3 as join


def setup(tmp_path,monkeypatch,*,rules_delay=0,reference=False):
    start=datetime(2026,9,7,10,tzinfo=timezone.utc)
    stamp=lambda seconds:(start+timedelta(seconds=seconds)).isoformat()
    contract=dict(icao='TEST',local_date='2026-09-07',event_slug='event',configured_timezone='UTC',contract_fetched_at_utc=stamp(0))
    event=dict(icao='TEST',local_date='2026-09-07',event_slug='event')
    payloads={'f':{'generated_at_utc':stamp(0),'events':[event]},'r':{'rows':[contract]},'o':{'passports':{}}}
    times={'f':stamp(1),'r':stamp(rules_delay),'o':stamp(3)}
    def load(archive,sha):
        return {'persisted_at_utc':times[sha]},json.dumps(payloads[sha]).encode()
    monkeypatch.setattr(join,'load_receipt',load)
    sources={kind:{'source_receipt':{'source_sha256':sha},'fresh_post_activation_generation':not reference} for kind,sha in [('forecast','f'),('rules','r'),('closeouts','o')]}
    state=dict(dataset_id='test',activation_boundary_utc=stamp(-1),cycles=[{'sources':sources}])
    (tmp_path/'state.json').write_text(json.dumps(state))


def test_post_activation_prediction_remains_pending_until_later_outcome(tmp_path,monkeypatch):
    setup(tmp_path,monkeypatch)
    report=join.build(tmp_path)
    assert report['status_counts']=={'PENDING_OFFICIAL_WEATHER':1}
    assert report['scored_station_days']==0
    assert not report['profit_proven']


def test_late_rules_do_not_rescue_stale_forecast(tmp_path,monkeypatch):
    setup(tmp_path,monkeypatch,rules_delay=601)
    report=join.build(tmp_path)
    assert report['exclusions']=={'FORECAST_STALE_AT_RULE_JOIN':1}
    assert not report['rows']


def test_initial_reference_snapshot_not_counted_prospective(tmp_path,monkeypatch):
    setup(tmp_path,monkeypatch,reference=True)
    report=join.build(tmp_path)
    assert report['exclusions']=={'REFERENCE_OR_STALE_FORECAST_SNAPSHOT':1}
    assert not report['rows']


def test_fresh_file_for_finished_local_day_is_not_a_forecast(tmp_path,monkeypatch):
    setup(tmp_path,monkeypatch)
    old_loader=join.load_receipt
    def load(root,sha):
        receipt,raw=old_loader(root,sha)
        data=json.loads(raw)
        if sha=='r':
            # At UTC10, this station's local day is already the following day.
            data['rows'][0]['configured_timezone']='Pacific/Kiritimati'
        return receipt,json.dumps(data).encode()
    monkeypatch.setattr(join,'load_receipt',load)
    result=join.build(tmp_path)
    assert result['exclusions']=={'PAST_MARKET_DAY_AT_CAPTURE':1}
    assert not result['rows']
