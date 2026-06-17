from __future__ import annotations

import json
from pathlib import Path

from scripts import weather_brain_strict_window_observer as observer


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_strict_window_observer_reports_waiting_window(tmp_path, monkeypatch) -> None:
    strict = tmp_path / "strict.json"
    parallel = tmp_path / "parallel.json"
    go = tmp_path / "go.json"
    out_json = tmp_path / "observer.json"
    out_md = tmp_path / "observer.md"

    write_json(
        strict,
        {
            "summary": {"next_action": "wait for the next entry window"},
            "rows": [
                {
                    "icao": "EGLC",
                    "strategy": "pre_peak_stall_upper_NO",
                    "effective_flow_blocker_class": "timing",
                    "timing_masked_repair_class": "timing_masked_watch:quote_missing_after_window",
                    "strict_paper_signal_candidate": False,
                }
            ],
        },
    )
    write_json(parallel, {"summary": {"operational_phase": "wait_strict_effective_flow_window"}, "rows": []})
    write_json(go, {"summary": {"go_no_go_verdict": "wait_supported_rows"}, "rows": []})
    monkeypatch.setattr(observer, "STRICT_JSON", strict)
    monkeypatch.setattr(observer, "PARALLEL_JSON", parallel)
    monkeypatch.setattr(observer, "GO_NO_GO_JSON", go)
    monkeypatch.setattr(observer, "OUTPUT_JSON", out_json)
    monkeypatch.setattr(observer, "OUTPUT_MD", out_md)

    payload = observer.build_payload()
    observer.write_outputs(payload)

    assert payload["read_only"] is True
    assert payload["paper_only"] is True
    assert payload["orders_sent"] == 0
    assert payload["telegram_sent"] == 0
    assert payload["live_flags_changed"] is False
    assert payload["risk_limits_changed"] is False
    assert payload["status"] == "waiting_for_entry_window"
    assert payload["timing_masked_icaos"] == ["EGLC"]
    assert out_json.exists()
    assert out_md.exists()


def test_strict_window_observer_reports_candidate_without_side_effects(tmp_path, monkeypatch) -> None:
    strict = tmp_path / "strict.json"
    parallel = tmp_path / "parallel.json"
    go = tmp_path / "go.json"

    write_json(
        strict,
        {
            "summary": {},
            "rows": [
                {
                    "icao": "KLGA",
                    "strategy": "pre_peak_stall_upper_NO",
                    "entry_window_open_now": True,
                    "strict_paper_signal_candidate": True,
                }
            ],
        },
    )
    write_json(parallel, {"summary": {}, "rows": []})
    write_json(go, {"summary": {}, "rows": []})
    monkeypatch.setattr(observer, "STRICT_JSON", strict)
    monkeypatch.setattr(observer, "PARALLEL_JSON", parallel)
    monkeypatch.setattr(observer, "GO_NO_GO_JSON", go)

    payload = observer.build_payload()

    assert payload["status"] == "strict_candidate_seen"
    assert payload["strict_paper_signal_candidates"] == 1
    assert payload["candidate_icaos"] == ["KLGA"]
    assert payload["orders_sent"] == 0
    assert payload["telegram_sent"] == 0
