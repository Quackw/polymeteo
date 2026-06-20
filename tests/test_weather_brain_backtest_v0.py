import json
from pathlib import Path

from scripts import weather_brain_backtest_v0 as backtest


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def build(tmp_path: Path, rows: list[dict], paper_summary: dict | None = None) -> dict:
    truth = tmp_path / "truth.json"
    paper = tmp_path / "paper.json"
    write_json(truth, {"rows": rows})
    write_json(paper, {"summary": paper_summary or {}})
    return backtest.build_payload(
        truth_audit_json=truth,
        paper_sim_json=paper,
        generated_at_utc="2026-06-05T10:00:00+00:00",
    )


def test_backtest_scores_exact_runner_and_miss(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            {
                "icao": "LTFM",
                "local_date": "2026-06-05",
                "brain_verdict": "brain_bucket_hold_market_catchup",
                "core_confidence": "core_bucket_hold_watch",
                "heating_path": "peak_locked",
                "primary_bucket": 24,
                "truth_bucket": 24,
                "audit_verdict": "exact_hit",
                "bucket_error": 0,
            },
            {
                "icao": "KORD",
                "local_date": "2026-06-05",
                "brain_verdict": "brain_primary_with_neighbor_watch",
                "core_confidence": "core_watch_only",
                "heating_path": "accelerating",
                "primary_bucket": 88,
                "runner_up_buckets": [{"bucket": 89}],
                "truth_bucket": 89,
                "audit_verdict": "runner_up_hit",
                "bucket_error": -1,
            },
            {
                "icao": "KMIA",
                "local_date": "2026-06-05",
                "brain_verdict": "brain_primary_bucket_focus",
                "core_confidence": "core_watch_only",
                "heating_path": "building",
                "primary_bucket": 81,
                "truth_bucket": 83,
                "audit_verdict": "wrong_bucket",
                "bucket_error": -2,
            },
        ],
    )

    summary = payload["summary"]
    assert summary["scored_rows"] == 3
    assert summary["exact_rate"] == 0.3333
    assert summary["usable_rate"] == 0.6667
    assert summary["miss_rate"] == 0.3333
    assert summary["mean_abs_bucket_error"] == 1.0
    assert summary["quality_status"] == "repair_needed"
    assert summary["top_miss_icaos"] == ["KMIA"]


def test_backtest_waits_when_only_pending_truth(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            {
                "icao": "UUWW",
                "local_date": "2026-06-05",
                "brain_verdict": "brain_late_context",
                "primary_bucket": 24,
                "audit_verdict": "pending_truth",
            }
        ],
    )

    assert payload["summary"]["scored_rows"] == 0
    assert payload["summary"]["pending_truth_rows"] == 1
    assert payload["summary"]["quality_status"] == "waiting_for_settled_truth"
    assert payload["pending_rows"][0]["icao"] == "UUWW"


def test_backtest_includes_paper_overlay(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [],
        paper_summary={"paper_supported_rows": 9, "paper_closed_rows": 2, "paper_win_rate": 0.5},
    )

    assert payload["summary"]["paper_overlay"]["paper_supported_rows"] == 9
    assert payload["summary"]["paper_overlay"]["paper_closed_rows"] == 2
    assert payload["summary"]["paper_overlay"]["paper_win_rate"] == 0.5


def test_backtest_replays_low_gap_weak_context_guardrail(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            {
                "icao": "KERR",
                "local_date": "2026-06-05",
                "brain_verdict": "brain_uncertain",
                "core_confidence": "core_confidence_low",
                "primary_bucket": 63,
                "truth_bucket": 70,
                "audit_verdict": "wrong_bucket",
                "bucket_error": -7,
                "runner_up_buckets": [{"bucket": 64, "probability": 0.21}],
                "why_this_bucket": (
                    "primary=63; prob=25.0%; role=neighbor_noise; support=surface_shape; "
                    "weather=weather_context_watch; core=core_confidence_low"
                ),
            },
            {
                "icao": "KHIT",
                "local_date": "2026-06-05",
                "brain_verdict": "brain_uncertain",
                "core_confidence": "core_confidence_low",
                "primary_bucket": 72,
                "truth_bucket": 72,
                "audit_verdict": "exact_hit",
                "bucket_error": 0,
                "runner_up_buckets": [{"bucket": 73, "probability": 0.20}],
                "why_this_bucket": "primary=72; prob=25.0%; role=neighbor_noise; support=surface_shape",
            },
            {
                "icao": "KWEA",
                "local_date": "2026-06-05",
                "brain_verdict": "brain_uncertain",
                "core_confidence": "core_confidence_low",
                "primary_bucket": 74,
                "truth_bucket": 74,
                "audit_verdict": "exact_hit",
                "bucket_error": 0,
                "runner_up_buckets": [{"bucket": 75, "probability": 0.20}],
                "why_this_bucket": "primary=74; prob=25.0%; weather=weather_context_watch; core=core_confidence_low",
            },
        ],
    )

    guardrail = payload["summary"]["guardrail_replay"][0]
    assert guardrail["experiment"] == "low_gap_neighbor_shape_and_weak_context"
    assert guardrail["blocked_rows"] == 1
    assert guardrail["blocked_misses"] == 1
    assert guardrail["blocked_usable_hits"] == 0
    assert guardrail["protected_miss_share"] == 1.0
    assert guardrail["hit_cost_share"] == 0.0
    assert guardrail["kept_usable_rate"] == 1.0
    assert guardrail["kept_miss_rate"] == 0.0
    narrow = payload["summary"]["guardrail_replay"][1]
    assert narrow["experiment"] == "narrow_zero_hit_cost_city_or_weather_watch"
    assert narrow["blocked_rows"] == 0


def test_backtest_replays_narrow_zero_hit_cost_city_or_weather_watch_guardrail(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            {
                "icao": "KMIA",
                "local_date": "2026-06-05",
                "brain_verdict": "brain_uncertain",
                "primary_bucket": 84,
                "truth_bucket": 93,
                "audit_verdict": "wrong_bucket",
                "bucket_error": -9,
                "runner_up_buckets": [{"bucket": 85, "probability": 0.21}],
                "why_this_bucket": (
                    "primary=84; prob=25.0%; role=neighbor_noise; support=surface_shape; "
                    "weather=weather_context_watch; core=core_confidence_low"
                ),
            },
            {
                "icao": "KAAA",
                "local_date": "2026-06-05",
                "brain_verdict": "brain_weather_watch",
                "primary_bucket": 70,
                "truth_bucket": 74,
                "audit_verdict": "wrong_bucket",
                "bucket_error": -4,
                "runner_up_buckets": [{"bucket": 71, "probability": 0.21}],
                "why_this_bucket": (
                    "primary=70; prob=25.0%; role=neighbor_noise; support=surface_shape; "
                    "weather=weather_context_watch; core=core_confidence_low"
                ),
            },
            {
                "icao": "LTFM",
                "local_date": "2026-06-05",
                "brain_verdict": "brain_uncertain",
                "primary_bucket": 23,
                "truth_bucket": 23,
                "audit_verdict": "exact_hit",
                "bucket_error": 0,
                "runner_up_buckets": [{"bucket": 24, "probability": 0.21}],
                "why_this_bucket": (
                    "primary=23; prob=25.0%; role=neighbor_noise; support=surface_shape; "
                    "weather=weather_context_watch; core=core_confidence_low"
                ),
            },
        ],
    )

    broad, narrow = payload["summary"]["guardrail_replay"]
    assert broad["blocked_rows"] == 3
    assert broad["blocked_usable_hits"] == 1
    assert broad["blocked_misses"] == 2
    assert narrow["blocked_rows"] == 2
    assert narrow["blocked_usable_hits"] == 0
    assert narrow["blocked_misses"] == 2
    assert narrow["protected_miss_share"] == 1.0
    assert narrow["hit_cost_share"] == 0.0


def test_backtest_replays_guardrail_on_latest_city_date_rows(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            {
                "icao": "KERR",
                "local_date": "2026-06-05",
                "detected_at_utc": "2026-06-05T10:00:00+00:00",
                "brain_verdict": "brain_uncertain",
                "primary_bucket": 63,
                "truth_bucket": 70,
                "audit_verdict": "wrong_bucket",
                "bucket_error": -7,
                "runner_up_buckets": [{"bucket": 64, "probability": 0.21}],
                "why_this_bucket": (
                    "primary=63; prob=25.0%; role=neighbor_noise; support=surface_shape; "
                    "weather=weather_context_watch; core=core_confidence_low"
                ),
            },
            {
                "icao": "KERR",
                "local_date": "2026-06-05",
                "detected_at_utc": "2026-06-05T11:00:00+00:00",
                "brain_verdict": "brain_uncertain",
                "primary_bucket": 70,
                "truth_bucket": 70,
                "audit_verdict": "exact_hit",
                "bucket_error": 0,
                "runner_up_buckets": [{"bucket": 69, "probability": 0.10}],
                "why_this_bucket": "primary=70; prob=45.0%; surface=surface_concentrated",
            },
        ],
    )

    assert payload["summary"]["scored_rows"] == 2
    assert payload["summary"]["latest_city_date_scored_rows"] == 1
    latest_guardrail = payload["summary"]["latest_city_date_guardrail_replay"][0]
    assert latest_guardrail["blocked_rows"] == 0
    assert latest_guardrail["kept_rows"] == 1
    assert latest_guardrail["kept_usable_rate"] == 1.0


def test_backtest_reports_latest_guardrail_segments(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            {
                "icao": "KERR",
                "local_date": "2026-06-05",
                "detected_at_utc": "2026-06-05T10:00:00+00:00",
                "brain_verdict": "brain_uncertain",
                "core_confidence": "core_confidence_low",
                "heating_path": "accelerating",
                "primary_bucket": 63,
                "truth_bucket": 70,
                "audit_verdict": "wrong_bucket",
                "bucket_error": -7,
                "runner_up_buckets": [{"bucket": 64, "probability": 0.21}],
                "why_this_bucket": (
                    "primary=63; prob=25.0%; role=neighbor_noise; support=surface_shape; "
                    "weather=weather_context_watch; core=core_confidence_low"
                ),
            },
            {
                "icao": "KERR",
                "local_date": "2026-06-06",
                "detected_at_utc": "2026-06-06T10:00:00+00:00",
                "brain_verdict": "brain_uncertain",
                "core_confidence": "core_confidence_low",
                "heating_path": "accelerating",
                "primary_bucket": 64,
                "truth_bucket": 64,
                "audit_verdict": "exact_hit",
                "bucket_error": 0,
                "runner_up_buckets": [{"bucket": 65, "probability": 0.20}],
                "why_this_bucket": (
                    "primary=64; prob=25.0%; role=neighbor_noise; support=surface_shape; "
                    "weather=weather_context_watch; core=core_confidence_low"
                ),
            },
            {
                "icao": "KOK",
                "local_date": "2026-06-05",
                "detected_at_utc": "2026-06-05T10:00:00+00:00",
                "brain_verdict": "brain_late_context",
                "core_confidence": "core_confidence_high",
                "heating_path": "peak_locked",
                "primary_bucket": 70,
                "truth_bucket": 70,
                "audit_verdict": "exact_hit",
                "bucket_error": 0,
                "runner_up_buckets": [{"bucket": 71, "probability": 0.10}],
                "why_this_bucket": "primary=70; prob=45.0%; surface=surface_concentrated",
            },
            {
                "icao": "KWEA",
                "local_date": "2026-06-05",
                "detected_at_utc": "2026-06-05T10:00:00+00:00",
                "brain_verdict": "brain_uncertain",
                "core_confidence": "core_confidence_low",
                "heating_path": "accelerating",
                "primary_bucket": 74,
                "truth_bucket": 74,
                "audit_verdict": "exact_hit",
                "bucket_error": 0,
                "runner_up_buckets": [{"bucket": 75, "probability": 0.10}],
                "why_this_bucket": "primary=74; prob=45.0%; surface=surface_concentrated",
            },
        ],
    )

    segments = payload["summary"]["latest_city_date_guardrail_segments"]
    city = segments["by_icao"][0]
    assert city["segment"] == "KERR"
    assert city["rows"] == 2
    assert city["blocked_rows"] == 2
    assert city["blocked_misses"] == 1
    assert city["blocked_usable_hits"] == 1
    assert city["protected_miss_share"] == 1.0
    assert city["hit_cost_share"] == 1.0
    brain = segments["by_brain_verdict"][0]
    assert brain["segment"] == "brain_uncertain"
    assert brain["blocked_rows"] == 2
