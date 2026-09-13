import pytest
from core.free_station_model_v1 import fit,predict,celsius_bins


def history():
    return [dict(station=s,local_hour=6,truth_family='WU',day=f'2026-08-{d:02d}',truth_available=f'2026-08-{d+1:02d}T00:00:00Z',cutoff_utc=f'2026-08-{d:02d}T06:00:00Z',baseline=20.,actual=22.) for d in range(1,11) for s in ['A','B','C']]


def test_causal_fit_ignores_late_labels_and_other_truth():
    rows=history()
    c=fit(rows,'A',6,'WU','2026-09-01T00:00:00Z','2026-09-01')
    assert c['bias_c']==2 and c['station_days']==10
    poisoned={**rows[0],'day':'2026-08-15','actual':1000,'truth_available':'2026-09-02T00:00:00Z'}
    assert fit(rows+[poisoned],'A',6,'WU','2026-09-01T00:00:00Z','2026-09-01')==c
    assert fit(rows,'A',6,'WRH','2026-09-01T00:00:00Z','2026-09-01')['status']=='insufficient_history'
    assert fit(rows,'A',12,'WU','2026-09-01T00:00:00Z','2026-09-01')['status']=='insufficient_history'


def test_target_day_labels_are_not_used_and_duplicates_fail():
    rows=history();p={**rows[0],'day':'2026-09-01','truth_available':'2026-08-31T00:00:00Z','actual':1000}
    assert fit(rows+[p],'A',6,'WU','2026-09-01T06:00:00Z','2026-09-01')['bias_c']==2
    with pytest.raises(ValueError):fit(rows+[rows[0]],'A',6,'WU','2026-09-01T06:00:00Z','2026-09-01')


def test_distribution_and_required_pair():
    c=fit(history(),'A',6,'WU','2026-09-01T06:00:00Z','2026-09-01')
    p=predict({'ifs':19.,'aifs':21.},c)
    assert p['corrected_mean_c']==22 and p['decision_influence'] is False
    assert sum(celsius_bins(p['corrected_mean_c'],p['sigma_c']).values())==pytest.approx(1)
    with pytest.raises(ValueError):predict({'ifs':19.,'gfs':21.},c)
