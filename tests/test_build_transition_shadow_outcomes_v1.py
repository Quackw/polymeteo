import gzip
import json
from pathlib import Path

from tests.test_transition_shadow_observer_v1 import complete_bundle
from tests.test_transition_outcome_labels_v2 import passport
from work.build_transition_shadow_outcomes_v1 import build
from core.transition_dataset_adapters_v2 import adapt_station_max_jump_bundle


def setup(tmp_path: Path, proven: bool):
    bundle = complete_bundle(); request_id = bundle["request"]["request_id"]
    capture = tmp_path / "captures" / request_id; capture.mkdir(parents=True)
    with gzip.open(capture / "evidence_bundle.json.gz", "wt") as stream: json.dump(bundle, stream)
    row = adapt_station_max_jump_bundle(bundle).row
    receipt = {"status":"SCORED","shadow_observation_id":"obs","source_request_id":request_id,"dataset_row_id":row["dataset_row_id"],"probability_output_count":2,"probability_outputs":[{"model_role":"FULL_CONTROL","model_version":"f","calibration_version":"fc","calibrated_p_next":0.8},{"model_role":"SIMPLIFIED_SHADOW","model_version":"s","calibration_version":"sc","calibrated_p_next":0.6}]}
    observations=tmp_path/"observations.jsonl"; observations.write_text(json.dumps(receipt)+"\n")
    proof = passport(39); proof.update({"station":"RKPK","market_date":"2026-08-21","collected_at_utc":"2026-08-22T03:00:00Z"})
    if not proven: proof["status"]="NO_EVIDENCE"
    closeouts=tmp_path/"closeouts.json"; closeouts.write_text(json.dumps({"passports":{"RKPK|2026-08-21":proof}}))
    return observations, tmp_path/"captures", closeouts


def test_waiting_is_visible_and_not_appended(tmp_path: Path):
    observations,captures,closeouts=setup(tmp_path,False)
    result=build(observations=observations,captures=captures,closeouts=closeouts,journal=tmp_path/"journal.jsonl",report=tmp_path/"report.json")
    assert result["waiting_official_outcome_count"]==1
    assert result["comparison_verdict"]=="NO_EVIDENCE_LT_20_INDEPENDENT_CLOSES"
    assert not (tmp_path/"journal.jsonl").exists()


def test_proven_result_appends_once_and_remains_non_promotable(tmp_path: Path):
    observations,captures,closeouts=setup(tmp_path,True); journal=tmp_path/"journal.jsonl"; report=tmp_path/"report.json"
    first=build(observations=observations,captures=captures,closeouts=closeouts,journal=journal,report=report)
    second=build(observations=observations,captures=captures,closeouts=closeouts,journal=journal,report=report)
    assert first["new_labelled_count"]==1 and second["new_labelled_count"]==0
    assert len(journal.read_text().splitlines())==1
    assert second["promotion_allowed"] is False
    assert set(second["model_metrics"])=={"FULL_CONTROL","SIMPLIFIED_SHADOW"}
