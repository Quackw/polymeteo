import json
from work.build_free_station_baseline_v1 import build


def test_snapshot_rejects_future_forecast_and_paused_station(tmp_path):
    d=tmp_path/'outputs/models';d.mkdir(parents=True)
    base=dict(icao='EGLC',local_date='2026-09-08',tz='Europe/London',tmax_c=25,cycle_utc='2026-09-07T12:00:00Z',generated_at_utc='2026-09-07T14:00:00Z',full_day_coverage=True,mode='shadow_only',live_trading_allowed=False)
    for m in ['ifs','aifs']:
        rows=[{**base,'model':m},{**base,'model':m,'icao':'ZSJN'},{**base,'model':m,'icao':'EHAM','generated_at_utc':'2026-09-09T00:00:00Z'}]
        (d/f'{m}_tmax_shadow.jsonl').write_text('\n'.join(json.dumps(r) for r in rows))
    c=tmp_path/'calibration.json';c.write_text(json.dumps(dict(shadow_only=True,decision_influence=False,as_of_utc='2026-09-07T15:00:00Z',cells={'EGLC|0|WU':dict(truth_family='WU',bias_c=1,sigma_c=1,status='fitted_shadow',station_days=10)})))
    r=build(tmp_path,c,'2026-09-07T19:00:00Z')
    assert len(r['rows'])==1 and r['rows'][0]['corrected_mean_c']==26
    assert r['rejected_input_rows']==2 and r['decision_influence'] is False
