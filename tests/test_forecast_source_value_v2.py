from scripts.research.measure_forecast_source_value_v2 import causal_bias_adjusted, normalized, paired


def rows():
    return [dict(station='EGLC',day=f'2026-08-{d:02d}',baseline=22.,candidate=21.,actual=20.,
                 truth_available=f'2026-08-{d+1:02d}T12:00:00Z',cutoff_utc=f'2026-08-{d:02d}T06:00:00Z')
            for d in range(1,9)]


def test_bias_fit_waits_for_published_truth_and_never_uses_same_day():
    result=causal_bias_adjusted(rows())
    assert [r['day'] for r in result]==['2026-08-07','2026-08-08']
    assert all(r['baseline']==20 and r['candidate']==20 for r in result)
    changed=rows(); changed[-1]['actual']=99
    assert causal_bias_adjusted(changed)[-1]['candidate']==20


def test_unknown_label_availability_cannot_train_bias():
    sample=rows()
    for r in sample:r['truth_available']=None
    assert causal_bias_adjusted(sample)==[]


def test_partial_hrrr_is_not_a_complete_daily_forecast():
    assert normalized(dict(model='hrrr',coverage_start_local='00:00',coverage_end_local='18:00',full_day_coverage=True))['full'] is False


def test_ensemble_requires_first_delivery_and_complete_day():
    r=normalized(dict(model_id='ensemble',ensemble_mean_tmax_c=20,generated_at_utc='2026-08-01T00:00:00Z'))
    assert r['available'] is None and r['full'] is False


def test_many_cities_on_one_day_do_not_make_confidence_interval():
    sample=[dict(station=str(i),day='2026-08-01',baseline=22,candidate=21,actual=20) for i in range(100)]
    r=paired(sample,'baseline','candidate')
    assert r['delta_mae_c_candidate_minus_baseline']==-1
    assert r['date_cluster_bootstrap_95pct'] is None
