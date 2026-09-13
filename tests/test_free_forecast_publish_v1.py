import json
import pytest
from deploy.bin.publish_compute_worker_manifest import validate_task,TASK_FILES
from deploy.bin.pull_compute_worker_outputs import safe_relative,MANIFEST_MAX_AGE_HOURS


def test_free_generation_requires_full_shadow_and_excludes_paused(tmp_path):
    p=tmp_path/TASK_FILES['free_forecast'][0];p.parent.mkdir(parents=True)
    base=dict(status='ok',shadow_only=True,decision_influence=False,live_trading_allowed=False,models=['gfs','icon','icon_eu'],rows=[{'station':'EGLC'}],max_lead_hours=48,field_count=147)
    p.write_text(json.dumps(base));validate_task(tmp_path,'free_forecast')
    for update in [dict(decision_influence=True),dict(status='partial'),dict(rows=[{'station':'ZHCC'}]),dict(field_count=3)]:
        p.write_text(json.dumps({**base,**update}))
        with pytest.raises(ValueError):validate_task(tmp_path,'free_forecast')
    assert safe_relative(TASK_FILES['free_forecast'][0])==TASK_FILES['free_forecast'][0]
    with pytest.raises(ValueError):safe_relative('outputs/free_forecast_shadow_v1/../../risk.json')
    assert MANIFEST_MAX_AGE_HOURS['free_forecast']==9
