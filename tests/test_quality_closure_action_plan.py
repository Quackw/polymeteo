from __future__ import annotations

import json
from pathlib import Path

from scripts import quality_closure_action_plan as qcap


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_quality_closure_action_plan_prioritizes_source_and_signal(tmp_path: Path, monkeypatch) -> None:
    quality = tmp_path / "quality.json"
    source = tmp_path / "source.json"
    tail = tmp_path / "tail.json"
    reconciliation = tmp_path / "reconciliation.json"
    signal = tmp_path / "signal.json"
    bucket_ladder = tmp_path / "bucket_ladder.json"

    write_json(quality, {"summary": {"quality_close_percent": 60.0, "quality_open_required_gates": 2}})
    write_json(
        source,
        {
            "rows": [
                {
                    "icao": "KMIA",
                    "city": "Miami",
                    "action": "resolve_source_conflict_then_grade",
                    "sample_blockers": ["runtime_grade_not_AB", "stale_or_weak_issue_still_present"],
                    "consecutive_pass": 0,
                    "required_clean_samples": 3,
                },
                {
                    "icao": "OPKC",
                    "city": "Karachi",
                    "action": "monitor_clean_samples",
                    "sample_blockers": [],
                    "consecutive_pass": 4,
                    "required_clean_samples": 6,
                },
            ]
        },
    )
    write_json(
        tail,
        {
            "rows": [
                {
                    "icao": "KMIA",
                    "issues": ["source_conflict", "weak_source_grade_D_live_block"],
                    "source_flags": "nowcast_conflict|stale_metar",
                }
            ]
        },
    )
    write_json(reconciliation, {"rows": []})
    write_json(
        signal,
        {
            "rows": [
                {
                    "icao": "RKSI",
                    "city": "Seoul",
                    "action": "ladder_shape_review",
                    "score": 82,
                    "current_price": 0.006,
                    "blockers": ["ladder_shape_not_local"],
                }
            ]
        },
    )
    write_json(bucket_ladder, {"rows": []})

    monkeypatch.setattr(qcap, "QUALITY_CENTER_JSON", quality)
    monkeypatch.setattr(qcap, "SOURCE_BOARD_JSON", source)
    monkeypatch.setattr(qcap, "SOURCE_TAIL_JSON", tail)
    monkeypatch.setattr(qcap, "SOURCE_RECONCILIATION_JSON", reconciliation)
    monkeypatch.setattr(qcap, "SIGNAL_BOARD_JSON", signal)
    monkeypatch.setattr(qcap, "BUCKET_LADDER_HEALTH_JSON", bucket_ladder)

    payload = qcap.build_payload(generated_at_utc="2026-06-02T00:00:00+00:00")

    assert payload["summary"]["quality_close_percent"] == 60.0
    assert payload["summary"]["p0_rows"] == 1
    assert payload["summary"]["p1_rows"] == 2
    assert payload["rows"][0]["action"] == "repair_source_grade_conflict"
    assert any(row["action"] == "wait_ladder_shape" for row in payload["rows"])


def test_quality_closure_action_plan_prefers_source_reconciliation(tmp_path: Path, monkeypatch) -> None:
    quality = tmp_path / "quality.json"
    source = tmp_path / "source.json"
    tail = tmp_path / "tail.json"
    reconciliation = tmp_path / "reconciliation.json"
    signal = tmp_path / "signal.json"
    bucket_ladder = tmp_path / "bucket_ladder.json"

    write_json(quality, {"summary": {"quality_close_percent": 75.0, "quality_open_required_gates": 1}})
    write_json(source, {"rows": [{"icao": "STALE", "city": "Old", "action": "resolve_source_conflict_then_grade"}]})
    write_json(tail, {"rows": []})
    write_json(signal, {"rows": []})
    write_json(bucket_ladder, {"rows": []})
    write_json(
        reconciliation,
        {
            "rows": [
                {"icao": "KBKF", "city": "Denver", "category": "runtime_repair_active", "repair_lane": "advisory_conflict_validation"},
                {"icao": "KMIA", "city": "Miami", "category": "clean_sample_collection"},
                {"icao": "CYYZ", "city": "Toronto", "category": "source_evidence_watch"},
                {"icao": "OPKC", "city": "Karachi", "category": "cleared_normal_watch"},
            ]
        },
    )

    monkeypatch.setattr(qcap, "QUALITY_CENTER_JSON", quality)
    monkeypatch.setattr(qcap, "SOURCE_BOARD_JSON", source)
    monkeypatch.setattr(qcap, "SOURCE_TAIL_JSON", tail)
    monkeypatch.setattr(qcap, "SOURCE_RECONCILIATION_JSON", reconciliation)
    monkeypatch.setattr(qcap, "SIGNAL_BOARD_JSON", signal)
    monkeypatch.setattr(qcap, "BUCKET_LADDER_HEALTH_JSON", bucket_ladder)

    payload = qcap.build_payload(generated_at_utc="2026-06-02T00:00:00+00:00")

    assert payload["summary"]["source_reconciliation_used"] is True
    assert payload["summary"]["source_runtime_repair_icaos"] == ["KBKF"]
    assert payload["summary"]["source_clean_sample_icaos"] == ["KMIA"]
    assert payload["summary"]["source_evidence_watch_icaos"] == ["CYYZ"]
    assert {row["icao"] for row in payload["rows"]} == {"KBKF", "KMIA", "CYYZ"}


def test_quality_closure_action_plan_adds_bucket_ladder_tasks(tmp_path: Path, monkeypatch) -> None:
    quality = tmp_path / "quality.json"
    source = tmp_path / "source.json"
    tail = tmp_path / "tail.json"
    reconciliation = tmp_path / "reconciliation.json"
    signal = tmp_path / "signal.json"
    bucket_ladder = tmp_path / "bucket_ladder.json"

    write_json(quality, {"summary": {"quality_close_percent": 80.0, "quality_open_required_gates": 1}})
    write_json(source, {"rows": []})
    write_json(tail, {"rows": []})
    write_json(reconciliation, {"rows": []})
    write_json(signal, {"rows": []})
    write_json(
        bucket_ladder,
        {
            "rows": [
                {
                    "priority": "P0",
                    "icao": "ZGSZ",
                    "city": "Shenzhen",
                    "action": "repair_market_bucket_coverage",
                    "detail": "market moved buckets [34]",
                    "market_gap_rows": 1,
                    "surface_status": "surface_ok",
                    "quote_status": "quote_ok",
                    "evidence_status": "market_gap",
                    "source_status": "source_ok",
                },
                {
                    "priority": "P0",
                    "icao": "KORD",
                    "city": "Chicago",
                    "action": "repair_quote_coverage",
                    "detail": "missing market quotes for core buckets [79]",
                    "missing_quote_buckets": [79],
                    "surface_status": "surface_ok",
                    "quote_status": "quote_missing",
                    "evidence_status": "evidence_ok",
                    "source_status": "source_ok",
                },
            ]
        },
    )

    monkeypatch.setattr(qcap, "QUALITY_CENTER_JSON", quality)
    monkeypatch.setattr(qcap, "SOURCE_BOARD_JSON", source)
    monkeypatch.setattr(qcap, "SOURCE_TAIL_JSON", tail)
    monkeypatch.setattr(qcap, "SOURCE_RECONCILIATION_JSON", reconciliation)
    monkeypatch.setattr(qcap, "SIGNAL_BOARD_JSON", signal)
    monkeypatch.setattr(qcap, "BUCKET_LADDER_HEALTH_JSON", bucket_ladder)

    payload = qcap.build_payload(generated_at_utc="2026-06-03T00:00:00+00:00")

    assert payload["summary"]["quote_coverage_repair_icaos"] == ["KORD"]
    assert payload["summary"]["market_gap_repair_icaos"] == ["ZGSZ"]
    assert {row["layer"] for row in payload["rows"]} == {"bucket_ladder"}
    assert {row["action"] for row in payload["rows"]} == {"repair_market_bucket_coverage", "repair_quote_coverage"}
