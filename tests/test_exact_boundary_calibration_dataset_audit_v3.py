from work.audit_exact_boundary_calibration_dataset_v3 import contains, metrics


def test_reaching_next_is_not_exact_when_final_overshoots():
    interval = {'low': 29.5, 'high': 30.5}
    assert contains(interval, 30)
    assert not contains(interval, 31)
    assert not contains(interval, 30.5)
    rows = [dict(local_date='2026-08-01', base_next=.9, calibrated_next=.9,
                 next_or_hotter=1, exact_next=int(contains(interval, final)),
                 overshot_next=int(final >= interval['high'])) for final in (30,31)]
    result = metrics(rows)
    assert result['actual_next_or_hotter'] == 1
    assert result['actual_exact_next'] == .5
    assert result['overshot_next'] == 1
    assert result['dates'] == 1
    assert result['always_next_brier'] == 0
    assert result['calibrated_brier'] > result['always_next_brier']


def test_empty_selection_has_no_implied_accuracy():
    assert metrics([]) == {'n': 0}
