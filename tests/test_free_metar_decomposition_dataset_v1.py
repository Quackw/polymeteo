from datetime import datetime, timedelta, timezone
from copy import deepcopy
import pytest
from work.build_free_metar_decomposition_dataset_v1 import day_target, merge_observations, inspect_portable


def obs(hour, temp=20., **kwargs):
    t=(datetime(2026,9,7,tzinfo=timezone.utc)+timedelta(hours=hour)).isoformat()
    return dict(station='KAAA',observed_at_utc=t,temperature_c=temp,provider_received_at_utc=t,
        available_at_utc=t,correction=False,row_sha256=f'{hour}-{temp}',source_response_sha256='response',**kwargs)


def test_day_needs_post_midnight_receipt():
    rows=[obs(h) for h in range(24)]
    d=day_target(rows,'KAAA','2026-09-07','UTC','2026-09-08T02:00:00Z','2026-09-07T23:50:00Z')
    assert d['status']=='PENDING_OR_INCOMPLETE' and 'post_day_receipt_missing' in d['reasons']


def test_completed_sampled_day_is_not_official_truth():
    rows=[obs(h,25 if h==12 else 20) for h in range(24)]+[obs(24,50)]
    d=day_target(rows,'KAAA','2026-09-07','UTC','2026-09-08T02:00:00Z','2026-09-08T02:00:00Z')
    assert d['status']=='SAMPLED_DAY_READY' and d['sampled_day_high_c']==25
    assert d['sample_count']==24 and not d['official_daily_max_proven']


def test_missing_midday_cannot_be_zero_heating():
    d=day_target([obs(h) for h in range(24) if h not in [12,13]],'KAAA','2026-09-07','UTC','2026-09-08T02:00:00Z','2026-09-08T02:00:00Z')
    assert 'sample_gap_over_90_minutes' in d['reasons']


def test_local_calendar_day_not_utc_day():
    # New York September 7 starts at 04Z and ends September 8 at 04Z.
    d=day_target([obs(h,99 if h==3 else 20) for h in range(3,29)],'KAAA','2026-09-07','America/New_York','2026-09-08T06:00:00Z','2026-09-08T06:00:00Z')
    assert d['sample_count']==24 and d['sampled_day_high_c']==20 and d['status']=='SAMPLED_DAY_READY'


def test_conflicts_block_day_even_with_adequate_sampling():
    d=day_target([obs(h) for h in range(24)],'KAAA','2026-09-07','UTC','2026-09-08T02:00:00Z','2026-09-08T02:00:00Z',[('KAAA','2026-09-07T12:00:00+00:00')])
    assert 'conflicting_observation_versions' in d['reasons']


def test_merge_rejects_unmarked_revision():
    a,b=obs(12,20),obs(12,21);b['provider_received_at_utc']='2026-09-07T12:05:00+00:00'
    rows,conflicts=merge_observations([a,b]);assert not rows and len(conflicts)==1


def test_merge_accepts_correction_preserves_receipt():
    a,b=obs(12,20),obs(12,21);b.update(correction=True,provider_received_at_utc='2026-09-07T12:05:00+00:00',available_at_utc='2026-09-07T12:06:00+00:00')
    c=deepcopy(b);c['available_at_utc']='2026-09-07T13:00:00+00:00'
    rows,conflicts=merge_observations([c,a,b]);assert not conflicts
    assert rows[0]['temperature_c']==21 and rows[0]['available_at_utc']==b['available_at_utc']


def test_merge_tied_conflicting_corrections_rejected():
    a,b=obs(12,20),obs(12,21);a['correction']=b['correction']=True
    assert len(merge_observations([a,b])[1])==1


def test_numeric_tolerance_preserves_frozen_values(monkeypatch):
    import work.build_free_metar_decomposition_dataset_v1 as module
    row={'prediction':{'forecast_inputs':[],'observation':{},'decision_at_utc':'t',
        'distributions':{'v':{'components':[{'mean':1.,'model':'gfs'}]}}}}
    original=deepcopy(row)
    def inspect(r,*_):
        if r['prediction']['distributions']['v']['components'][0]['mean']==1.:
            raise ValueError('calibration_saved_components_changed')
        return {'components':[]}
    monkeypatch.setattr(module,'inspect_prediction',inspect)
    monkeypatch.setattr(module,'components',lambda *_:[{'mean':1.+1e-14,'model':'gfs'}])
    result,delta=inspect_portable(row,{'base_variant':'v'}, {})
    assert row==original and 0<delta<1e-12 and result['components'][0]['mean']==1.


def test_material_numeric_drift_never_accepted(monkeypatch):
    import work.build_free_metar_decomposition_dataset_v1 as module
    def fail(*_):raise ValueError('calibration_saved_components_changed')
    monkeypatch.setattr(module,'inspect_prediction',fail)
    monkeypatch.setattr(module,'components',lambda *_:[{'mean':1.01}])
    row={'prediction':{'forecast_inputs':[],'observation':{},'decision_at_utc':'t','distributions':{'v':{'components':[{'mean':1.}]}}}}
    with pytest.raises(ValueError,match='dataset_component_numeric_drift'):
        inspect_portable(row,{'base_variant':'v'}, {})
