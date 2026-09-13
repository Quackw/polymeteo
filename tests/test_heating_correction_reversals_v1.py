import pytest

from work.evaluate_heating_correction_reversals_v1 import (
    fit, predict, validate_rows, fill, terminal_comparison, loss, summarize,
)


RECIPE = dict(source_family='wu_web_history_station_observations', hour_bin_width=3,
              cooling_edges_c=[.5,2], hours_since_high_edges=[2,5], shrinkage_station_day_hours=20)


def row(day='2026-08-10', gain=1., case='one'):
    return dict(case_id=case, station='KDAL', target_date=day,
                family=RECIPE['source_family'], target_semantics='remaining_gain_same_WU_source',
                feature_cutoff_utc=day+'T15:00:00+00:00', label_known_by_utc='2026-08-11T12:00:00+00:00',
                target_minus_wu_high_c=gain, target_c=30+gain,
                vector=dict(local_hour=12., wu_cooling_from_high_water_c=1., wu_hours_since_high_water=3., wu_high_water_c=30.))


def test_future_labels_excluded_and_prediction_clock_checked():
    old, late = row(), row(case='late')
    late['label_known_by_utc'] = '2026-08-25T00:00:00+00:00'
    model = fit([old,late], RECIPE, '2026-08-19', '2026-08-22T00:00:00+00:00')
    assert model['training_case_ids'] == ['one']
    with pytest.raises(ValueError, match='future_training_leak'):
        predict(old, model)
    distributions = predict(row(day='2026-08-23'), model)
    assert distributions['city_cooling_elapsed'] == {1.: 1.}


def test_same_day_not_allowed_even_when_clock_after_fit():
    model = fit([row()], RECIPE, '2026-08-10', '2026-08-12T00:00:00+00:00')
    candidate = row()
    candidate['feature_cutoff_utc'] = '2026-08-13T00:00:00+00:00'
    with pytest.raises(ValueError, match='future_training_leak'):
        predict(candidate, model)


@pytest.mark.parametrize('mutation,reason', [
    ({'family':'archived_wrh_timeseries'}, 'incompatible_target'),
    ({'target_minus_wu_high_c':-1}, 'negative_or_invalid_gain'),
    ({'target_c':45}, 'gain_target_mismatch'),
    ({'label_known_by_utc':'2026-08-09T00:00:00+00:00'}, 'label_clock'),
])
def test_reject_incompatible_or_corrupt_rows(mutation, reason):
    r = row(); r.update(mutation)
    with pytest.raises(ValueError, match=reason):
        validate_rows([r], RECIPE)


def test_repeated_snapshots_do_not_gain_day_hour_weight():
    one = row(gain=0)
    two = row(day='2026-08-09', gain=4, case='two')
    repeated = [dict(one, case_id=f'repeat{i}') for i in range(10)]
    a = fit([one,two], RECIPE, '2026-08-19', '2026-08-22T00:00:00+00:00')
    b = fit(repeated+[two], RECIPE, '2026-08-19', '2026-08-22T00:00:00+00:00')
    pa, pb = [predict(row(day='2026-08-23'), m)['hour'] for m in [a,b]]
    assert pa == pytest.approx(pb)
    assert sum(pa.values()) == pytest.approx(1)


def test_unknown_station_backs_off_to_shared_weather_state():
    model = fit([row()], RECIPE, '2026-08-19', '2026-08-22T00:00:00+00:00')
    r = row(day='2026-08-23'); r['station'] = 'OTHER'
    p = predict(r, model)
    assert p['city_cooling_elapsed'] == p['hour_cooling_elapsed']
    r['family'] = 'METAR'
    with pytest.raises(ValueError, match='prediction_source_mismatch'):
        predict(r, model)


def test_depth_and_per_level_fees_not_midpoint_or_double_spread():
    levels = [dict(price=.2,size=2),dict(price=.3,size=3)]
    result = fill(levels, 5, True, .1, 0, .01)
    assert result['gross'] == pytest.approx(1.3)
    assert result['fees'] == pytest.approx(.032+.063)
    assert result['net'] == pytest.approx(1.395)
    with pytest.raises(ValueError, match='insufficient_depth'):
        fill(levels, 6, True, 0, 0, .01)
    with pytest.raises(ValueError, match='stress_price_outside_contract'):
        fill([dict(price=.99,size=5)], 5, True, 0, 1, .01)


def test_reversal_cash_is_not_profit_and_cost_cancels_in_comparison():
    a = terminal_comparison(5, 3.7, 1.3, .6, initial_cost=4.)
    b = terminal_comparison(5, 3.7, 1.3, .6, initial_cost=2.)
    assert a['switch_terminal_pnl_if_old_wins'] == pytest.approx(-1.6)
    assert a['expected_switch_minus_hold'] == pytest.approx(b['expected_switch_minus_hold'])
    assert a['expected_switch_minus_close'] == pytest.approx(1.7)
    assert terminal_comparison(5,3.7,1.3,.6)['switch_terminal_pnl_if_new_wins'] is None


def test_scoring_uses_station_days_not_duplicate_snapshots():
    a = dict(station='A', target_date='2026-08-10', scores={'test':loss({0.:1.},0)})
    b = dict(station='B', target_date='2026-08-10', scores={'test':loss({0.:1.},4)})
    assert summarize([a]*10+[b])['scores']['test']['mean_absolute_error_c'] == 2
