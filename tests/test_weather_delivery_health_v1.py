from datetime import datetime, timezone
from work.build_weather_delivery_health_v1 import city_health


def test_new_file_does_not_hide_old_observation_or_consumer():
    now=datetime(2026,9,9,6,tzinfo=timezone.utc)
    row=dict(station='EFHK',local_date='2026-09-09',current=dict(observed_at_utc='2026-09-09T03:00:00Z',received_at_utc='2026-09-09T05:59:00Z',fresh=False),observation={})
    v1=dict(run_id='new',generated_at_utc=now.isoformat(),timing=dict(calculation_completed_at_utc=now.isoformat()))
    result=city_health(row,v1,dict(source_run_id='old'),now)
    assert 'OBSERVATION_STALE' in result['issues'] and 'V2_CONSUMER_BEHIND' in result['issues']
    assert result['clocks']['ready'] is None


def test_linked_calculation_clocks_do_not_grant_orders():
    now=datetime(2026,9,9,6,tzinfo=timezone.utc)
    row=dict(station='EFHK',local_date='2026-09-09',current=dict(observed_at_utc='2026-09-09T05:50:00Z',received_at_utc='2026-09-09T05:51:00Z'),observation={})
    v1=dict(run_id='x',generated_at_utc=now.isoformat(),timing=dict(calculation_completed_at_utc='2026-09-09T05:51:03Z'))
    v2=dict(source_run_id='x',v2_ready_utc='2026-09-09T05:51:05Z',rows=[dict(station='EFHK',status='AVAILABLE')])
    r=city_health(row,v1,v2,now)
    assert r['status']=='OK' and r['latency']['receipt_to_v2_ready_seconds']==5
    assert r['ready_means_shadow_calculation_not_order_permission']
