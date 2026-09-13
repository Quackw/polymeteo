from datetime import datetime, timezone
from work.record_ten_city_strategy_trace_v1 import build, run
import json
import sqlite3

SCOPE=dict(schema_version='paper_city_scope_v1',live_orders_allowed=False,
           active_stations=['WSSS','EFHK','EHAM','LTFM','HKO','KAUS','KHOU','KORD','KSEA','KATL'])
AT=datetime(2026,9,11,5,tzinfo=timezone.utc)

def test_missing_cities_remain_visible_without_inventing_positions():
    report=build({'events':[]},SCOPE,AT)
    assert len(report['rows'])==10
    assert report['issue_counts']=={'EVENT_MISSING':10}
    assert report['positions_created']==0

def test_uncalibrated_and_future_inputs_cannot_look_ready():
    event=dict(icao='WSSS',captured_at_utc='2026-09-11T06:00:00+00:00',
               final_bucket_probabilities=dict(probability_target='FINAL_BUCKET',rows=[{}],calibration_validated=False))
    row=build({'events':[event]},SCOPE,AT)['rows'][0]
    assert 'CALIBRATION_NOT_VALIDATED' in row['issues']
    assert 'EVENT_CLOCK_STALE_OR_INVALID' in row['issues']
    assert row['snapshot']==event

def test_other_experiments_are_not_imported_into_new_scope():
    report=build({'events':[{'icao':'KMIA'}]},SCOPE,AT)
    assert all(r['station']!='KMIA' for r in report['rows'])

def test_repeated_snapshot_has_one_receipt(tmp_path):
    (tmp_path/'outputs/atomic_probability_passport').mkdir(parents=True)
    (tmp_path/'config').mkdir()
    (tmp_path/'outputs/atomic_probability_passport/latest.json').write_text('{"events":[]}')
    (tmp_path/'config/paper_city_scope_v1.json').write_text(json.dumps(SCOPE))
    (tmp_path/'config/yes_no_strategy_policy_v1.json').write_text('{"paper_only":true,"live_orders_allowed":false}')
    output=tmp_path/'trace'
    run(tmp_path,output)
    run(tmp_path,output)
    with sqlite3.connect(output/'receipts.sqlite') as db:
        assert db.execute('SELECT COUNT(*) FROM receipts').fetchone()[0]==1
    assert json.loads((output/'latest.json').read_text())['new_receipt'] is False
