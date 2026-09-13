from copy import deepcopy
from datetime import timedelta
import json

import pytest

pytest.importorskip('numpy')
from work.evaluate_causal_intraday_baseline_v1 import eligible,fit,predict,weights,metrics
from core.causal_weather_cases_v1 import stamp


def examples():
    result=[]
    for day in range(1,11):
        for station in ['A','B']:
            for hour in [6,12,18]:
                raw=10+day/2;target=raw+(1 if station=='A' else -1)
                result.append(dict(station=station,target_date=f'2026-08-{day:02d}',phase=str(hour),split='development',weather_fit_eligible=True,
                    feature_cutoff_utc=f'2026-08-{day:02d}T{hour:02d}:00:00+00:00',
                    feature_product_cohort='legacy_ecmwf_operational_exports',
                    features=dict(forecast_mean_c=raw,x=day if hour!=6 else None),
                    outcome=dict(final_tmax_c=target,known_by_utc=f'2026-08-{day+1:02d}T01:00:00+00:00')))
    return result


def test_fit_cutoff_rejects_late_labels_and_evaluation_before_fit():
    rows=examples();cutoff=stamp('2026-08-08T00:00:00Z')
    train=eligible(rows,{'development'},cutoff,True)
    assert all(stamp(r['outcome']['known_by_utc'])<cutoff for r in train)
    evaluation=eligible(rows,{'development'},cutoff,False)
    assert all(stamp(r['feature_cutoff_utc'])>=cutoff for r in evaluation)
    assert not {id(r) for r in train}&{id(r) for r in evaluation}


def test_ridge_json_replay_and_station_day_weights():
    rows=examples();model=fit(rows,['forecast_mean_c','x'],1,'legacy_ecmwf_operational_exports')
    assert weights(rows).sum()==pytest.approx(20)
    restored=json.loads(json.dumps(model));pred=predict(rows,restored)
    assert metrics(rows,pred)['mae_c']<.2
    assert list(pred)==pytest.approx(list(predict(rows,model)))
    # Outcomes and comparison-only predictions cannot change inference.
    changed=deepcopy(rows)
    for r in changed:r['outcome']['final_tmax_c']=999;r['reference_predictions']={'saved_calibrated_mean_c':999}
    assert list(predict(changed,model))==pytest.approx(list(pred))


def test_model_refuses_different_free_v2_product_cohort():
    rows=examples();model=fit(rows,['x'],1,'legacy_ecmwf_operational_exports')
    rows[0]['feature_product_cohort']='native_free_forecast_pair_v1'
    with pytest.raises(ValueError,match='cohort_mismatch'):predict(rows,model)
