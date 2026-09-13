from core.ten_city_heating_targets_v1 import derive

def sample():
 return dict(station='WSSS',day='2026-09-10',cutoff='2026-09-10T05:00:00Z',features={'temperature_c':33},
 target=dict(value_c=32,known_at='2026-09-11T00:00:00Z',archived_received_at_utc='2026-09-11T01:00:00Z',first_max_observed_at='2026-09-10T06:00:00Z'))
def test_source_gap_is_signed_not_physical_heating():
 r=derive(sample());assert r['source_final_minus_current_c']==-1
 assert r['physical_remaining_heating_c'] is None
 assert r['target_available_at_utc']=='2026-09-11T01:00:00+00:00'
 assert r['source_peak_after_cutoff'] is True

def test_wrong_day_peak_not_accepted():
 s=sample();s['target']['first_max_observed_at']='2026-09-09T06:00:00Z'
 assert derive(s)['source_peak_at_utc'] is None

def test_no_archive_clock_no_available_target():
 s=sample();s['target'].pop('archived_received_at_utc');assert derive(s)['target_available_at_utc'] is None
