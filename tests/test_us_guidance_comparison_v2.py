import datetime as d
import pytest
from work.run_us_guidance_comparison_v2 import hrrr_with_tail
U=d.timezone.utc;now=d.datetime(2026,9,9,8,30,tzinfo=U);end=d.datetime(2026,9,10,4,tzinfo=U)
def curve(n,v):return [((d.datetime(2026,9,9,8,tzinfo=U)+d.timedelta(hours=i)).isoformat(),v) for i in range(n)]
def test_tail_keeps_future_global_peak():
 models={'gfs':{'curve':curve(20,35)},'icon':{'curve':curve(20,33)}}
 value,boundary=hrrr_with_tail(curve(10,30),'2026-09-09T06:00:00+00:00',now,end,25,models)
 assert value==34 and boundary=='2026-09-09T17:00:00+00:00'
def test_missing_tail_blocks():
 with pytest.raises(ValueError):hrrr_with_tail(curve(10,30),'2026-09-09T06:00:00+00:00',now,end,25,{'gfs':{'curve':curve(12,35)},'icon':{'curve':curve(12,33)}})
def test_gap_in_hrrr_not_filled_silently():
 h=curve(10,30);h.pop(4)
 with pytest.raises(ValueError):hrrr_with_tail(h,'2026-09-09T06:00:00+00:00',now,end,25,{'gfs':{'curve':curve(20,35)},'icon':{'curve':curve(20,33)}})
