import datetime as d
import pytest
from work.run_us_guidance_comparison_v1 import remaining,high_water,label
U=d.timezone.utc
now=d.datetime(2026,9,9,8,30,tzinfo=U);end=d.datetime(2026,9,10,4,tzinfo=U)
curve=[((d.datetime(2026,9,9,8,tzinfo=U)+d.timedelta(hours=i)).isoformat(),25+i/10) for i in range(20)]
def test_full_future_and_high_floor():assert remaining(curve,'2026-09-09T06:00:00+00:00',now,end,40,4)==40
def test_gap_blocks():
 with pytest.raises(ValueError):remaining(curve[:5]+curve[6:],'2026-09-09T06:00:00+00:00',now,end,20,4)
def test_early_horizon_blocks():
 with pytest.raises(ValueError):remaining(curve[:-2],'2026-09-09T06:00:00+00:00',now,end,20,4)
def test_stale_blocks():
 with pytest.raises(ValueError):remaining(curve,'2026-09-09T00:00:00+00:00',now,end,20,4)
def test_wrong_date_high_blocks():
 with pytest.raises(ValueError):high_water({'station':'KATL','local_date':'2026-09-08'},'KATL','2026-09-09',now)
def test_unproven_label_never_promoted():assert label({'status':'PROVEN','official_daily_max_c':30},'KATL','2026-09-09',now) is None
def test_previous_local_day_observation_rejected_even_when_received_today():
 r=dict(station='KMIA',local_date='2026-09-09',day_max_first_seen_status='PROVEN',day_max_c=27.2,day_max_observation_utc='2026-09-09T03:53:00+00:00',day_max_first_seen_at_utc='2026-09-09T04:01:55+00:00',captured_at_utc='2026-09-09T08:20:00+00:00')
 with pytest.raises(ValueError):high_water(r,'KMIA','2026-09-09',now)
