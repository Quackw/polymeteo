import json
from pathlib import Path

from scripts import weather_brain_intraday_replay as replay


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


def build(tmp_path: Path, *, decisions: list[dict], probabilities=None, timing=None, truth=None) -> dict:
    decision_p = tmp_path / "decisions.jsonl"
    probability_p = tmp_path / "probability.jsonl"
    timing_p = tmp_path / "timing.json"
    truth_p = tmp_path / "truth.json"
    write_jsonl(decision_p, decisions)
    write_jsonl(probability_p, probabilities or [])
    write_json(timing_p, {"rows": timing or []})
    write_json(truth_p, {"rows": truth or []})
    return replay.build_payload(
        decision_journal=decision_p,
        probability_journal=probability_p,
        timing_audit_json=timing_p,
        truth_audit_json=truth_p,
        generated_at_utc="2026-06-05T10:00:00+00:00",
    )


def decision_row(**overrides: object) -> dict:
    row = {
        "icao": "RJTT",
        "city": "Tokyo 🇯🇵",
        "local_date": "2026-06-05",
        "market_unit": "C",
        "detected_at_utc": "2026-06-05T01:00:00+00:00",
        "snapshot_hour_utc": "2026-06-05T01:00:00+00:00",
        "snapshot_key": "2026-06-05T01:00:00+00:00|RJTT|2026-06-05|20",
        "brain_verdict": "brain_uncertain",
        "heating_path": "accelerating",
        "source_trust": "weather_variables_complete",
        "bucket_risk": "neighbor_bucket_risk",
        "confidence": 32,
        "primary_bucket": 20,
        "runner_up_buckets": [{"bucket": 21, "probability": 0.24}, {"bucket": 19, "probability": 0.12}],
    }
    row.update(overrides)
    return row


def test_intraday_replay_groups_decision_path_and_focus(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        decisions=[
            decision_row(),
            decision_row(
                detected_at_utc="2026-06-05T02:00:00+00:00",
                snapshot_hour_utc="2026-06-05T02:00:00+00:00",
                brain_verdict="brain_primary_bucket_focus",
                primary_bucket=21,
                runner_up_buckets=[{"bucket": 20, "probability": 0.18}],
                heating_path="peak_locked",
            ),
        ],
        probabilities=[
            {
                "icao": "RJTT",
                "local_date": "2026-06-05",
                "detected_at_utc": "2026-06-05T01:00:00+00:00",
                "bucket": 20,
                "probability_method": "surface",
                "core_confidence": "core_focus_watch",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["replay_status"] == "pending_truth_replay"
    assert row["replay_priority"] == "clean"
    assert row["head_visibility_answer"] == "saw_focus_before_settle"
    assert row["snapshots"] == 2
    assert row["first_primary_bucket"] == 20
    assert row["first_primary_snapshot_index"] == 1
    assert row["latest_primary_bucket"] == 21
    assert row["first_runner_bucket"] == 21
    assert row["first_focus_snapshot_index"] == 2
    assert row["first_focus_verdict"] == "brain_primary_bucket_focus"
    assert row["primary_path"] == [20, 21]
    assert row["heating_path"] == ["accelerating", "peak_locked"]
    assert row["focus_delay_minutes"] == 60.0
    assert payload["summary"]["saw_focus_early_icaos"] == ["RJTT"]
    assert row["probability_snapshots"] == 1


def test_intraday_replay_attaches_timing_after_fact(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        decisions=[decision_row()],
        timing=[
            {
                "icao": "RJTT",
                "local_date": "2026-06-05",
                "detected_at_utc": "2026-06-05T01:30:00+00:00",
                "timing_class": "after_fact",
                "severity": "P1",
                "next_action": "learn earlier trigger",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["replay_status"] == "after_fact_learning"
    assert row["replay_priority"] == "P1"
    assert row["head_visibility_answer"] == "explained_after_move"
    assert row["latest_timing_class"] == "after_fact"
    assert payload["summary"]["explained_after_move_icaos"] == ["RJTT"]
    assert payload["summary"]["after_fact_icaos"] == ["RJTT"]


def test_intraday_replay_keeps_pre_peak_runner_watch_clean(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        decisions=[decision_row(brain_verdict="brain_pre_peak_runner_watch")],
        timing=[
            {
                "icao": "RJTT",
                "local_date": "2026-06-05",
                "detected_at_utc": "2026-06-05T01:30:00+00:00",
                "timing_class": "pre_peak_runner_watch",
                "severity": "clean",
                "next_action": "watch only",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["replay_status"] == "pre_peak_runner_watch_replay"
    assert row["replay_priority"] == "clean"
    assert row["head_visibility_answer"] == "pre_peak_runner_watch"
    assert payload["summary"]["active_p1"] == 0
    assert payload["summary"]["pre_peak_runner_watch_icaos"] == ["RJTT"]


def test_intraday_replay_keeps_bucket_hold_waiting_near_peak_clean(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        decisions=[decision_row(brain_verdict="brain_bucket_hold_market_catchup")],
        timing=[
            {
                "icao": "RJTT",
                "local_date": "2026-06-05",
                "detected_at_utc": "2026-06-05T01:30:00+00:00",
                "timing_class": "bucket_hold_waiting_near_peak",
                "severity": "clean",
                "next_action": "wait for near-peak confirmation",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["replay_status"] == "bucket_hold_waiting_near_peak_replay"
    assert row["replay_priority"] == "clean"
    assert row["head_visibility_answer"] == "waiting_near_peak_confirmation"
    assert payload["summary"]["active_p1"] == 0
    assert payload["summary"]["bucket_hold_waiting_near_peak_icaos"] == ["RJTT"]


def test_intraday_replay_truth_miss_overrides_timing(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        decisions=[decision_row()],
        timing=[{"icao": "RJTT", "local_date": "2026-06-05", "timing_class": "live_window"}],
        truth=[
            {
                "icao": "RJTT",
                "local_date": "2026-06-05",
                "detected_at_utc": "2026-06-05T23:00:00+00:00",
                "audit_verdict": "wrong_bucket",
                "truth_status": "settled",
                "truth_bucket": 22,
                "bucket_error": -2,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["replay_status"] == "truth_repair_needed"
    assert row["head_visibility_answer"] == "saw_bucket_without_focus"
    assert row["truth_bucket"] == 22
    assert row["bucket_error"] == -2
    assert payload["summary"]["active_p1"] == 1


def test_intraday_replay_marks_missing_primary_trace(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        decisions=[
            decision_row(
                icao="ZSQD",
                city="Qingdao 🇨🇳",
                brain_verdict="brain_missing_bucket",
                primary_bucket=None,
                runner_up_buckets=[],
            )
        ],
    )

    row = payload["rows"][0]
    assert row["replay_status"] == "missing_primary_trace"
    assert row["replay_priority"] == "P1"
    assert row["head_visibility_answer"] == "never_saw_primary"
    assert row["first_primary_bucket"] is None
    assert payload["summary"]["missing_primary_icaos"] == ["ZSQD"]


def test_intraday_replay_marks_bucket_without_focus(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        decisions=[
            decision_row(
                icao="WMKK",
                city="Kuala Lumpur 🇲🇾",
                detected_at_utc="2026-06-05T01:00:00+00:00",
                snapshot_hour_utc="2026-06-05T01:00:00+00:00",
                brain_verdict="brain_uncertain",
                primary_bucket=34,
            ),
            decision_row(
                icao="WMKK",
                city="Kuala Lumpur 🇲🇾",
                detected_at_utc="2026-06-05T02:00:00+00:00",
                snapshot_hour_utc="2026-06-05T02:00:00+00:00",
                brain_verdict="brain_uncertain",
                primary_bucket=35,
            ),
        ],
    )

    row = payload["rows"][0]
    assert row["replay_status"] == "observe_only_replay"
    assert row["head_visibility_answer"] == "saw_bucket_without_focus"
    assert payload["summary"]["bucket_without_focus_icaos"] == ["WMKK"]


def test_intraday_replay_dedupes_summary_icaos_across_dates(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        decisions=[
            decision_row(icao="WMKK", city="Kuala Lumpur 🇲🇾", local_date="2026-06-05"),
            decision_row(icao="WMKK", city="Kuala Lumpur 🇲🇾", local_date="2026-06-06"),
        ],
    )

    assert payload["summary"]["bucket_without_focus_icaos"] == ["WMKK"]
