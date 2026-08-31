from __future__ import annotations

import gzip
import json
from pathlib import Path

from tests.test_transition_dataset_adapters_v2 import busan_bundle
from work.build_transition_feature_coverage_v2 import build_report, render_markdown


def _write(root: Path, name: str, value: dict) -> Path:
    path = root / name / "evidence_bundle.json.gz"
    path.parent.mkdir(parents=True)
    with gzip.open(path, "wt", encoding="utf-8") as stream:
        json.dump(value, stream)
    return path


def test_archive_report_keeps_success_and_rejection_visible(tmp_path: Path) -> None:
    good = busan_bundle()
    stale = busan_bundle()
    stale["request"]["request_id"] = "later-busan"
    stale["atomic_probability_passport"]["events"][0]["weather"][
        "running_daily_max_c"
    ] = 34.0
    paths = [_write(tmp_path, "good", good), _write(tmp_path, "stale", stale)]
    report = build_report(paths)
    assert report["bundle_count"] == 2
    assert report["frozen_count"] == 1
    assert report["rejected_count"] == 1
    assert report["rejection_reasons"]["REACHED_SUPERSEDED_BEFORE_ATOMIC_BOOK"] == 1
    assert report["decision"] == "NOT_READY_FOR_MODEL"
    assert report["safety"]["economic_entries_created"] == 0
    assert "RKPK" in render_markdown(report)


def test_source_validation_reasons_are_not_collapsed(tmp_path: Path) -> None:
    value = busan_bundle()
    value["validation"] = {
        "status": "NO_EVIDENCE",
        "reasons": ["exact_station_date_event_missing_or_duplicate"],
    }
    report = build_report([_write(tmp_path, "bad", value)])
    assert report["source_validation_reasons"] == {
        "exact_station_date_event_missing_or_duplicate": 1
    }
