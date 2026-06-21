from __future__ import annotations

import json
from pathlib import Path

from scripts import source_forward_quality_workbench as sfqw


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_workbench_combines_source_tails_and_forward_targets(tmp_path: Path, monkeypatch) -> None:
    source = tmp_path / "source.json"
    drill = tmp_path / "drill.json"
    pre = tmp_path / "pre.json"
    signal = tmp_path / "signal.json"
    forward = tmp_path / "forward.json"
    p2 = tmp_path / "p2.json"

    write_json(
        source,
        {
            "rows": [
                {
                    "icao": "FACT",
                    "city": "Cape Town",
                    "evidence_lane": "resolve_hard_conflict",
                    "repair_status": "still_blocked",
                    "runtime_source_grade": "B",
                    "sample_blockers": ["hard_conflict_not_advisory"],
                },
                {
                    "icao": "KBKF",
                    "city": "Denver",
                    "evidence_lane": "repair_runtime_grade",
                    "repair_status": "still_blocked",
                    "runtime_source_grade": "D",
                    "sample_blockers": ["runtime_grade_not_AB"],
                },
            ]
        },
    )
    write_json(drill, {"rows": []})
    write_json(pre, {"rows": []})
    write_json(
        signal,
        {
            "rows": [
                {
                    "icao": "RKSI",
                    "city": "Seoul",
                    "strategy": "printed_bucket_market_lag_v2",
                    "side": "YES",
                    "bucket": 28,
                    "action": "ladder_shape_review",
                    "current_price": 0.004,
                    "score": 73,
                    "blockers": ["ladder_shape_not_local:0.99>0.40"],
                }
            ]
        },
    )
    write_json(forward, {"rows": []})
    write_json(p2, {"rows": []})

    monkeypatch.setattr(sfqw, "SOURCE_TAIL_JSON", source)
    monkeypatch.setattr(sfqw, "SOURCE_DRILLDOWN_JSON", drill)
    monkeypatch.setattr(sfqw, "PRE_JSON", pre)
    monkeypatch.setattr(sfqw, "SIGNAL_JSON", signal)
    monkeypatch.setattr(sfqw, "FORWARD_JSON", forward)
    monkeypatch.setattr(sfqw, "P2_REPAIR_JSON", p2)

    payload = sfqw.build_payload(generated_at_utc="2026-06-02T00:00:00+00:00")
    rows = {(row["layer"], row["icao"]): row for row in payload["rows"]}

    assert rows[("source", "FACT")]["work_action"] == "resolve_hard_conflict"
    assert rows[("source", "KBKF")]["work_action"] == "repair_runtime_grade"
    assert rows[("signal", "RKSI")]["work_action"] == "wait_ladder_shape"
    assert rows[("signal", "RCSS")]["work_action"] == "missing_current_pre_signal"
    assert rows[("signal", "RKPK")]["work_action"] == "missing_current_pre_signal"
    assert all(row["money_allowed_by_this_report"] is False for row in payload["rows"])


def test_workbench_marks_forward_clean_without_money_permission(tmp_path: Path, monkeypatch) -> None:
    source = tmp_path / "source.json"
    drill = tmp_path / "drill.json"
    pre = tmp_path / "pre.json"
    signal = tmp_path / "signal.json"
    forward = tmp_path / "forward.json"
    p2 = tmp_path / "p2.json"

    write_json(source, {"rows": []})
    write_json(drill, {"rows": []})
    write_json(pre, {"rows": []})
    write_json(
        signal,
        {
            "rows": [
                {
                    "icao": "RCSS",
                    "city": "Taipei",
                    "strategy": "printed_bucket_market_lag_v2",
                    "side": "YES",
                    "bucket": 36,
                    "action": "forward_clean_candidate",
                    "forward_status": "forward_clean",
                    "current_price": 0.12,
                    "score": 88,
                    "blockers": [],
                }
            ]
        },
    )
    write_json(forward, {"rows": []})
    write_json(p2, {"rows": []})

    monkeypatch.setattr(sfqw, "SOURCE_TAIL_JSON", source)
    monkeypatch.setattr(sfqw, "SOURCE_DRILLDOWN_JSON", drill)
    monkeypatch.setattr(sfqw, "PRE_JSON", pre)
    monkeypatch.setattr(sfqw, "SIGNAL_JSON", signal)
    monkeypatch.setattr(sfqw, "FORWARD_JSON", forward)
    monkeypatch.setattr(sfqw, "P2_REPAIR_JSON", p2)

    payload = sfqw.build_payload(generated_at_utc="2026-06-02T00:00:00+00:00")
    row = next(row for row in payload["rows"] if row["icao"] == "RCSS" and row["layer"] == "signal")

    assert row["work_action"] == "forward_clean"
    assert row["urgency"] == "high"
    assert row["money_allowed_by_this_report"] is False


def test_workbench_keeps_source_c_evidence_upgrade_explicit(tmp_path: Path, monkeypatch) -> None:
    source = tmp_path / "source.json"
    drill = tmp_path / "drill.json"
    pre = tmp_path / "pre.json"
    signal = tmp_path / "signal.json"
    forward = tmp_path / "forward.json"
    p2 = tmp_path / "p2.json"

    write_json(
        source,
        {
            "rows": [
                {
                    "icao": "HKO",
                    "city": "Hong Kong",
                    "evidence_lane": "collect_closeout_evidence",
                    "evidence_needed": "need closeout/source-C proof before money review",
                    "repair_lane": "source_c_evidence_upgrade",
                    "repair_status": "still_blocked",
                    "runtime_source_grade": "C",
                    "sample_blockers": ["runtime_not_fresh_enough"],
                }
            ]
        },
    )
    write_json(
        drill,
        {
            "rows": [
                {
                    "icao": "HKO",
                    "next_action": "use documented support-only TAF bypass while keeping Telegram suppressed until city evidence is strict-clean",
                    "root_cause": "taf_context_bypass_recorded",
                }
            ]
        },
    )
    write_json(pre, {"rows": []})
    write_json(signal, {"rows": []})
    write_json(forward, {"rows": []})
    write_json(p2, {"rows": []})

    monkeypatch.setattr(sfqw, "SOURCE_TAIL_JSON", source)
    monkeypatch.setattr(sfqw, "SOURCE_DRILLDOWN_JSON", drill)
    monkeypatch.setattr(sfqw, "PRE_JSON", pre)
    monkeypatch.setattr(sfqw, "SIGNAL_JSON", signal)
    monkeypatch.setattr(sfqw, "FORWARD_JSON", forward)
    monkeypatch.setattr(sfqw, "P2_REPAIR_JSON", p2)

    payload = sfqw.build_payload(generated_at_utc="2026-06-02T00:00:00+00:00")
    row = next(row for row in payload["rows"] if row["icao"] == "HKO" and row["layer"] == "source")

    assert row["work_action"] == "source_c_evidence_upgrade"
    assert row["urgency"] == "high"
    assert row["detail"] == "use documented support-only TAF bypass while keeping Telegram suppressed until city evidence is strict-clean"


def test_workbench_tracks_p2_source_validation_target(tmp_path: Path, monkeypatch) -> None:
    source = tmp_path / "source.json"
    drill = tmp_path / "drill.json"
    pre = tmp_path / "pre.json"
    signal = tmp_path / "signal.json"
    forward = tmp_path / "forward.json"
    p2 = tmp_path / "p2.json"

    write_json(source, {"rows": []})
    write_json(drill, {"rows": []})
    write_json(pre, {"rows": []})
    write_json(signal, {"rows": []})
    write_json(forward, {"rows": []})
    write_json(
        p2,
        {
            "rows": [
                {
                    "icao": "NZWN",
                    "city": "Wellington",
                    "operator_timing_state": "repair_ready",
                    "current_repair": "validate_source_advisory_against_next_truth",
                    "next_action": (
                        "validate_source_advisory_against_next_truth; then "
                        "tighten_primary_vs_runner_weather_separation"
                    ),
                    "source_quality_grade": "C",
                    "candidate_market_yes_price": 0.545,
                    "repair_rank_score": 72,
                    "candidate_bucket": 13,
                    "gaps": ["runner_up_too_close", "surface_too_broad"],
                    "source_quality_reason": "quality grade degraded",
                    "source_conflict_flags": ["consensus_sparse_support"],
                    "stale_flags": ["nearby_all_stale"],
                }
            ]
        },
    )

    monkeypatch.setattr(sfqw, "SOURCE_TAIL_JSON", source)
    monkeypatch.setattr(sfqw, "SOURCE_DRILLDOWN_JSON", drill)
    monkeypatch.setattr(sfqw, "PRE_JSON", pre)
    monkeypatch.setattr(sfqw, "SIGNAL_JSON", signal)
    monkeypatch.setattr(sfqw, "FORWARD_JSON", forward)
    monkeypatch.setattr(sfqw, "P2_REPAIR_JSON", p2)

    payload = sfqw.build_payload(generated_at_utc="2026-06-02T00:00:00+00:00")
    row = next(row for row in payload["rows"] if row["icao"] == "NZWN")

    assert row["layer"] == "source_validation"
    assert row["urgency"] == "high"
    assert row["work_action"] == "validate_source_advisory_against_next_truth"
    assert row["grade"] == "C"
    assert row["price"] == 0.545
    assert row["bucket"] == 13
    assert row["next_truth_required"] is True
    assert row["money_allowed_by_this_report"] is False
    assert payload["summary"]["p2_source_validation_targets"] == ["NZWN"]
