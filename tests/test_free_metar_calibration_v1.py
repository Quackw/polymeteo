"""Synthetic training checks are not weather accuracy or profit evidence."""
from copy import deepcopy
from datetime import date, timedelta
import json
from pathlib import Path

import pytest

from core.free_market_model_v2 import fingerprint
from core.free_metar_calibration_v1 import apply, fit, prepare_example, probabilities, score, summary
from test_free_metar_outcome_score_v1 import example, POLICY as SP
from test_free_metar_intraday_v1 import P as MP

ROOT = Path(__file__).resolve().parents[1]
P = json.loads((ROOT / 'config/free_metar_calibration_v1.json').read_bytes())
FIT = '2026-09-11T00:00:00+00:00'


def original():
    row, final, _ = example(); r = row['prediction']
    row.update(identity=P['source_collection_identity'], model_identity=P['source_model_identity'],
        evaluation_mode='prospective_hourly_shadow', cutoff_utc=r['decision_at_utc'])
    r.update(model_identity=P['source_model_identity'], id='synthetic_prediction')
    for variant, distribution in r['distributions'].items():
        values = probabilities([c['interval_c'] for c in r['contracts']], distribution['components'])
        for c, value in zip(r['contracts'], values): c['probabilities'][variant] = value
    return row, final


def refresh(row):
    row['example_sha256'] = fingerprint({k: v for k, v in row.items() if k != 'example_sha256'})
    return row


def population(days=18, stations=3, hours=(14,)):
    row, final = original(); first, reason = prepare_example(row, final, FIT, P, MP, SP)
    assert reason is None
    rows = []
    for day_index in range(days):
        day = (date(2026, 8, 20) + timedelta(days=day_index)).isoformat()
        known = (date.fromisoformat(day) + timedelta(days=1)).isoformat() + 'T00:30:00+00:00'
        for station_index in range(stations):
            for hour in hours:
                r = deepcopy(first); key = f'{day}/{station_index}/{hour}'
                r.update(case_id=key, prediction_id='prediction/' + key, station=f'TST{station_index}', local_date=day,
                    local_hour=hour, event_slug=f'{day}/{station_index}', decision_at_utc=f'{day}T{hour:02d}:00:00+00:00',
                    label_known_by_utc=known)
                rows.append(refresh(r))
    return rows


def artifact(rows=None):
    value = dict(fit=fit(rows if rows is not None else population(), FIT, P), policy=P,
        created_at_utc=FIT)
    value['artifact_sha256'] = fingerprint(value)
    return value


def future_prediction():
    row, _ = original(); r = row['prediction']; r['id'] = 'future'
    r['local_date'] = '2026-09-12'; r['decision_at_utc'] = '2026-09-12T14:00:00+00:00'
    return r


def test_exact_interval_target_and_component_replay():
    row, final = original(); out, reason = prepare_example(row, final, FIT, P, MP, SP)
    assert reason is None and out['winner'] == 2
    assert score(out['original_probabilities'], out['winner'])['multiclass_brier'] == pytest.approx(out['original_multiclass_brier'])
    assert out['intervals'][0]['low'] is None and out['intervals'][-1]['high'] is None
    assert 'temperature_label' not in out
    row['prediction']['distributions'][P['base_variant']]['components'][0]['mean_c'] += .2
    with pytest.raises(ValueError, match='components_changed'):
        prepare_example(row, final, FIT, P, MP, SP)


def test_late_label_embargo_and_old_rows_never_train():
    row, final = original()
    assert prepare_example(row, final, '2026-09-09T23:00:00Z', P, MP, SP)[1] == 'local_date_embargo'
    final['label_known_by_utc'] = '2026-09-12T00:00:00Z'
    assert prepare_example(row, final, FIT, P, MP, SP)[1] == 'outcome_received_after_fit'
    assert prepare_example(row, None, FIT, P, MP, SP)[1] == 'confirmed_outcome_missing'
    assert prepare_example(row, None, '2027-09-11T00:00:00Z', P, MP, SP)[1] == 'outside_training_window'
    assert prepare_example(row, None, '2026-09-01T00:00:00Z', P, MP, SP)[1] == 'forecast_after_fit'


@pytest.mark.parametrize('field', ['token', 'condition', 'probability', 'family', 'mode'])
def test_misbound_or_modified_examples_are_rejected(field):
    row, final = original(); r = row['prediction']
    if field == 'token': r['contracts'][0]['token_id'] = 'different'
    if field == 'condition': r['contracts'][0]['condition_id'] = 'different'
    if field == 'probability': r['contracts'][0]['probabilities'][P['base_variant']] += .001
    if field == 'family': r['source_role']['primary_source_family'] = 'unknown'
    if field == 'mode': row['evaluation_mode'] = 'offline_replay'
    with pytest.raises((ValueError, KeyError)):
        prepare_example(row, final, FIT, P, MP, SP)


def test_empty_or_one_day_support_cannot_fit_despite_many_hours():
    result = fit([], FIT, P)
    assert result['status'] == 'INSUFFICIENT_TRAINING_SUPPORT' and len(result['groups']) == 8
    result = fit(population(days=1, stations=20, hours=tuple(range(12, 18))), FIT, P)
    assert result['training_cases'] == 120
    assert result['status'] == 'INSUFFICIENT_TRAINING_SUPPORT'
    group = next(g for g in result['groups'] if g['support']['cases'])
    assert group['support']['station_days'] == 20 and group['support']['dates'] == 1


def test_eligible_grid_fits_without_promoting_or_changing_other_groups():
    rows = population(); before = deepcopy(rows); result = fit(rows, FIT, P)
    assert rows == before
    fitted = [g for g in result['groups'] if g['status'] == 'TRAINING_FIT_UNVALIDATED']
    assert len(fitted) == 1 and len(fitted[0]['grid_training_metrics']) == 25
    assert fitted[0]['selected_training_metrics']['multiclass_brier'] <= fitted[0]['identity_training_metrics']['multiclass_brier']
    assert all(g['sigma_scale'] == 1 and g['mean_bias_c'] == 0 for g in result['groups'] if g not in fitted)
    assert result['validation_results'] is None and not result['promotion_allowed'] and not result['profit_verified']
    assert result == fit(list(reversed(rows)), FIT, P)


def test_station_day_weights_do_not_multiply_frequently_sampled_days():
    rows = population(days=2, stations=1)
    rows[0]['winner'] = 0; refresh(rows[0])
    one = summary(rows[:1], 0, 1); two = summary(rows[1:], 0, 1)
    many = [dict(rows[0], local_hour=h) for h in range(12, 18)] + rows[1:]
    result = summary(many, 0, 1)
    for metric in result:
        assert result[metric] == pytest.approx((one[metric] + two[metric]) / 2)


def test_overlapping_intervals_cannot_be_hidden_by_probability_mass():
    intervals = [dict(low=None, high=0), dict(low=-.5, high=.5), dict(low=1, high=None)]
    with pytest.raises(ValueError, match='gap_or_overlap'):
        probabilities(intervals, [dict(mean_c=0, sigma_c=1, weight=1)])


def test_primary_family_and_phase_are_not_interchangeable():
    rows = population()
    r = deepcopy(rows[0]); r.update(case_id='different-hour', local_hour=15,
        decision_at_utc=r['local_date']+'T15:00:00+00:00', primary_family='wu_history_primary', group='wu_history_primary/2')
    assert rows[0]['primary_family'] != r['primary_family']
    with pytest.raises(ValueError, match='primary_changed_within_day'):
        fit(rows+[refresh(r)], FIT, P)
    rows[0]['group'] = rows[0]['primary_family']+'/0'; refresh(rows[0])
    with pytest.raises(ValueError, match='training_group'):
        fit(rows, FIT, P)


@pytest.mark.parametrize('failure', ['duplicate', 'late_label', 'date', 'hash', 'station', 'event'])
def test_fit_revalidates_training_admission(failure):
    rows = population()
    if failure == 'duplicate': rows.append(deepcopy(rows[0]))
    if failure == 'late_label': rows[0]['label_known_by_utc'] = '2026-09-12T00:00:00Z'; refresh(rows[0])
    if failure == 'date': rows[0]['local_date'] = '2026-09-10'; refresh(rows[0])
    if failure == 'hash': rows[0]['winner'] = 0
    if failure == 'station': rows[0]['station'] = 'ZSJN'; refresh(rows[0])
    if failure == 'event':
        second = deepcopy(rows[0]); second.update(case_id='new', local_hour=15, event_slug='other'); refresh(second); rows.append(second)
    with pytest.raises(ValueError): fit(rows, FIT, P)


def test_application_is_a_new_future_shadow_prediction():
    a = artifact(); r = future_prediction(); before = deepcopy(r)
    out = apply(r, a, FIT)
    assert r == before and out['original_prediction_id'] == r['id']
    assert sum(c['probability'] for c in out['contracts']) == pytest.approx(1)
    assert out['outcome'] is None and not out['decision_influence'] and not out['actual_orders_sent']
    with pytest.raises(ValueError, match='unavailable_at_decision'):
        apply(r, a, '2026-09-13T00:00:00Z')
    a['fit']['groups'][0]['mean_bias_c'] = 999
    with pytest.raises(ValueError, match='artifact_changed'): apply(r, a, FIT)


def test_untrained_group_and_training_prediction_reuse_are_refused():
    r = future_prediction()
    with pytest.raises(ValueError, match='no_trained_group'): apply(r, artifact([]), FIT)
    a = artifact(); r['id'] = a['fit']['training_references'][0]['prediction_id']
    with pytest.raises(ValueError, match='training_case_reuse'): apply(r, a, FIT)


def test_deadline_and_invalid_policy_stop_fitting():
    def stop(): raise ValueError('deadline')
    with pytest.raises(ValueError, match='deadline'): fit(population(), FIT, P, stop)
    p = dict(P, paid_api_allowed=True)
    with pytest.raises(ValueError, match='not_shadow'): fit([], FIT, p)


def test_controlled_interval_outcomes_recover_known_bias_and_scale():
    rows = population()
    winners = [0]*5 + [1]*22 + [2]*22 + [3]*5
    for r, winner in zip(rows, winners):
        r.update(components=[dict(mean_c=20., sigma_c=1.5, weight=1.)], winner=winner,
            intervals=[dict(low=None, high=19.5), dict(low=19.5, high=20.5),
                dict(low=20.5, high=21.5), dict(low=21.5, high=None)])
        refresh(r)
    result = fit(rows, FIT, P)
    selected = next(g for g in result['groups'] if g['status'] == 'TRAINING_FIT_UNVALIDATED')
    assert selected['mean_bias_c'] == .5 and selected['sigma_scale'] == .5
    assert selected['selected_training_metrics']['multiclass_brier'] < selected['identity_training_metrics']['multiclass_brier']


def empty_source(tmp_path):
    """Synthetic empty journal with the actual frozen scorer recipe, no forecasts."""
    import sqlite3
    from core.free_metar_outcome_score_v1 import scoreboard
    from work.run_free_metar_outcome_score_v1 import CODE, initialize_hourly
    from work.run_native_outcome_score_v1 import encoded, save_input, sha
    path = tmp_path/'source.sqlite'; latest = tmp_path/'latest.json'
    policy_raw = (ROOT/'config/free_metar_outcome_score_v1.json').read_bytes()
    code = {n: sha((ROOT/n).read_bytes()) for n in CODE}
    with sqlite3.connect(path) as db:
        initialize_hourly(db, P['source_score_identity'], SP, 'prospective_hourly_score_collection', code)
        db.execute("INSERT INTO meta VALUES('policy_sha256',?)", (sha(policy_raw),))
        save_input(db, policy_raw)
        for name in code: save_input(db, (ROOT/name).read_bytes())
    report = dict(status='OK', identity=P['source_score_identity'], code_identity=code,
        policy_sha256=sha(policy_raw), evaluation_mode='prospective_hourly_score_collection', generated_at_utc=FIT,
        scoreboard=scoreboard([], FIT))
    latest.write_bytes(encoded(report))
    return path, latest


def test_offline_adapter_replays_source_and_deterministically_builds_empty_artifact(tmp_path):
    from work.fit_free_metar_calibration_v1 import build
    source, latest = empty_source(tmp_path); before = source.read_bytes()
    a, examples = build(source, latest, ROOT/'config/free_metar_calibration_v1.json', FIT, FIT)
    b, _ = build(source, latest, ROOT/'config/free_metar_calibration_v1.json', FIT, FIT)
    assert a == b and source.read_bytes() == before and examples == []
    assert a['fit']['status'] == 'INSUFFICIENT_TRAINING_SUPPORT'
    assert a['source_verification']['network_requests'] == 0 and not a['weights_deployed']
    report = json.loads(latest.read_bytes()); report['scoreboard']['scored_event_decisions'] = 99
    latest.write_text(json.dumps(report))
    with pytest.raises(ValueError, match='aggregate_changed'):
        build(source, latest, ROOT/'config/free_metar_calibration_v1.json', FIT, FIT)


def test_offline_adapter_refuses_moving_snapshot_and_future_source(tmp_path):
    from work.fit_free_metar_calibration_v1 import build
    source, latest = empty_source(tmp_path)
    with pytest.raises(ValueError, match='snapshot_clock'):
        build(source, latest, ROOT/'config/free_metar_calibration_v1.json', FIT, '2026-09-10T00:00:00Z')
    Path(str(source)+'-wal').write_bytes(b'')
    with pytest.raises(ValueError, match='quiescent_snapshot'):
        build(source, latest, ROOT/'config/free_metar_calibration_v1.json', FIT, FIT)
