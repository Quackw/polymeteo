import pytest
from core.remaining_day_coverage_v1 import evaluate

def check(hours,cutoff='2026-09-09T08:30:00+00:00',available='2026-09-09T04:00:00+00:00'):
 return evaluate([dict(valid_at_utc=f'2026-09-09T{h:02}:00:00+00:00',temperature_c=25) for h in hours],'2026-09-09','Asia/Singapore',cutoff,available,'2026-09-09T00:00:00+00:00')
def test_missing_night_not_missing_future():
 r=check(range(16));assert not r['full_day_covered'];assert r['usable_for_remaining_day']
def test_missing_future_hour_rejected():
 assert not check([h for h in range(16) if h!=12])['usable_for_remaining_day']
def test_early_ending_rejected():assert not check(range(14))['usable_for_remaining_day']
def test_future_receipt_rejected():assert not check(range(16),available='2026-09-09T09:00:00+00:00')['usable_for_remaining_day']
def test_closed_day_rejected():assert not check(range(16),cutoff='2026-09-09T16:00:00+00:00')['usable_for_remaining_day']
def test_naive_clock_rejected():
 with pytest.raises(ValueError):check(range(16),cutoff='2026-09-09T08:30:00')
